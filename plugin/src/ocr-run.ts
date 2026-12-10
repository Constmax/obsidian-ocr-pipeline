// Run lifecycle of "Add OCR text layer" (`reprocess-raw --in-place`, or
// `--output` for a copy): one run
// at a time, child ownership and cancellation, progress messages and result
// classification. Free of Obsidian imports so it runs under `node --test`; the
// plugin supplies a OcrRunHost.

import { existsSync } from "fs";
import { homedir } from "os";
import { join } from "path";
import type { ChildProcess } from "child_process";

import {
	addTextLayer,
	terminateProcessGroup,
	type CliResult,
	type OcrEngine,
	type TextLayerOptions,
	type TextLayerResult,
	type SpawnFunction,
} from "./cli.ts";

export interface PdfSource {
	path: string;
	basename: string;
}

export interface ProgressDisplay {
	/** Updates the notice; the display derives the status-bar text from it. */
	setMessage(message: string): void;
	hide(): void;
}

/** Everything the controller needs from Obsidian. */
export interface OcrRunHost {
	/** Shows a transient message. */
	notify(message: string): void;
	/** Shows a persistent progress message with a cancel control. */
	showProgress(message: string, onCancel: () => void): ProgressDisplay;
	/** Vault root on disk, or null without file-system access. */
	vaultBasePath(): string | null;
}

export type TextLayerFunction = (
	source: string,
	cli: string,
	cwd: string,
	spawnFn?: SpawnFunction,
	options?: TextLayerOptions,
) => Promise<TextLayerResult>;

export interface ControllerDependencies {
	addTextLayer?: TextLayerFunction;
	/** Stops the child together with its process group. */
	abortGroup?: (child: ChildProcess) => void;
	resolveReprocessRaw?: () => string;
}

/** One run; paths are vault-relative. */
export type TextLayerRequest = {
	source: PdfSource;
	engine: OcrEngine;
	/** Pages exempt from the B5 gate, e.g. "1,5-7". */
	allowPages?: string;
	/** `--scan-as-pattern` (#284). */
	scanAsPattern?: boolean;
} & (
	| {
			/** `--keep-original`: where the CLI leaves the replaced PDF for the trash. */
			keepOriginal: string;
			output?: never;
	  }
	| {
			/** `--output`: the new copy; the source is never written. */
			output: string;
			keepOriginal?: never;
	  }
);

export type FailureKind = "killed" | "signal" | "start-error" | "not-found" | "exit-code";

export interface FailureDescription {
	kind: FailureKind;
	message: string;
}

/** Where setup.sh and the installation troubleshooting are documented. */
export const INSTALL_DOCS_URL =
	"https://github.com/Constmax/obsidian-ocr-pipeline/blob/main/docs/installation.md";

/** Failure detail for a CLI that could not be started because it is missing. */
export function missingCliDetail(name: string): string {
	return `${name} not found. Install it with setup.sh: ${INSTALL_DOCS_URL}`;
}

/** Candidate order: ~/bin, /usr/local/bin, then PATH; null when none exists. */
export function findCli(
	name: string,
	searchPath: string = process.env.PATH ?? "",
	home: string = homedir(),
	exists: (candidate: string) => boolean = existsSync,
): string | null {
	const candidates = [join(home, "bin", name), join("/usr/local/bin", name)];
	for (const part of searchPath.split(":")) {
		if (part.length > 0) candidates.push(join(part, name));
	}
	return candidates.find(exists) ?? null;
}

/** Like findCli, but falls back to ~/bin, so a start error names the expected place. */
export function resolveCli(
	name: string,
	searchPath: string = process.env.PATH ?? "",
	home: string = homedir(),
	exists: (candidate: string) => boolean = existsSync,
): string {
	return findCli(name, searchPath, home, exists) ?? join(home, "bin", name);
}

/**
 * Maps a failed reprocess-raw result (not a user cancellation) to the
 * user-facing message. The script reports its reason on a line starting with
 * ❌; that line wins over the last output line ("No file written: …").
 */
export function classifyOcrFailure(result: CliResult): FailureDescription {
	const lines = [...result.stdoutLast, ...result.stderrLast];
	const reason = [...lines].reverse().find((line) => line.startsWith("❌"));
	const last = result.stderrLast[result.stderrLast.length - 1] ?? result.stdoutLast[result.stdoutLast.length - 1];
	let detail = (reason ?? last ?? "").replace(/^❌\s*/, "");

	let kind: FailureKind;
	let codeText: string;
	if (result.signal === "SIGKILL") {
		kind = "killed";
		codeText = "force terminated (SIGKILL)";
	} else if (result.code === null && result.signal !== null) {
		kind = "signal";
		codeText = `terminated (Signal ${result.signal})`;
	} else if (result.code === null) {
		kind = /ENOENT/.test(detail) ? "not-found" : "start-error";
		codeText = "Start error";
		if (kind === "not-found") detail = missingCliDetail("reprocess-raw");
	} else {
		kind = "exit-code";
		codeText = `Code ${result.code}`;
	}

	const extra = detail.length > 0 ? ` — ${detail.replace(/\.$/, "")}` : "";
	return { kind, message: `OCR Text Layer: Failed (${codeText})${extra}.` };
}

export class OcrRunController {
	private readonly host: OcrRunHost;
	private readonly addTextLayer: TextLayerFunction;
	private readonly abortGroup: (child: ChildProcess) => void;
	private readonly resolveReprocessRaw: () => string;

	private running = false;
	private child: ChildProcess | null = null;
	private progress: ProgressDisplay | null = null;
	private cancelRequested = false;
	private currentName = "";

	constructor(host: OcrRunHost, dependencies: ControllerDependencies = {}) {
		this.host = host;
		this.addTextLayer = dependencies.addTextLayer ?? addTextLayer;
		this.abortGroup =
			dependencies.abortGroup ?? ((child) => void terminateProcessGroup(child));
		this.resolveReprocessRaw =
			dependencies.resolveReprocessRaw ?? (() => resolveCli("reprocess-raw"));
	}

	get isRunning(): boolean {
		return this.running;
	}

	/** True if no run is active; otherwise tells the user and returns false. */
	ensureIdle(): boolean {
		if (!this.running) return true;
		this.host.notify("OCR Text Layer: An OCR run is already in progress.");
		return false;
	}

	/**
	 * Adds a text layer to the source PDF itself with
	 * `reprocess-raw --in-place`, or to a new copy with `--output`. Progress is indeterminate. Cancellation and
	 * failures are reported here, except a B5 failure with short pages: that one
	 * and success are left to the caller, which offers page exemptions or
	 * reports success. Resolves with the CLI result, or null if nothing ran.
	 */
	async runOcr(request: TextLayerRequest): Promise<TextLayerResult | null> {
		if (!this.ensureIdle()) return null;
		const name = request.source.basename;
		this.begin(name);
		try {
			const base = this.host.vaultBasePath();
			if (base === null) {
				this.host.notify("OCR Text Layer: OCR requires file system access (Desktop).");
				return null;
			}
			const progress = this.host.showProgress(
				`OCR Text Layer: Adding a text layer to "${name}" …`,
				() => this.cancel(),
			);
			this.progress = progress;
			const result = await this.addTextLayer(
				request.source.path,
				this.resolveReprocessRaw(),
				base,
				undefined,
				{
					engine: request.engine,
					...(request.output !== undefined
						? { output: request.output }
						: { keepOriginal: request.keepOriginal }),
					...(request.allowPages && request.allowPages.length > 0
						? { allowPages: request.allowPages }
						: {}),
					...(request.scanAsPattern ? { scanAsPattern: true } : {}),
					onChild: (child) => {
						this.child = child;
					},
				},
			);
			this.child = null;
			progress.hide();
			this.progress = null;
			if (result.code !== 0) {
				if (this.cancelRequested) {
					this.host.notify(`OCR Text Layer: "${name}" cancelled — the PDF is unchanged.`);
					// A cancelled run never leads to page exemptions.
					return { ...result, shortPages: [] };
				}
				if (result.shortPages.length === 0) {
					this.host.notify(classifyOcrFailure(result).message);
				}
			}
			return result;
		} catch (err) {
			this.host.notify(`OCR Text Layer: Failed — ${String(err)}.`);
			return null;
		} finally {
			this.end();
		}
	}

	/** User cancellation of the running run; repeated calls are ignored. */
	cancel(): void {
		if (this.progress === null || this.cancelRequested) return;
		this.cancelRequested = true;
		this.progress.setMessage(`OCR Text Layer: "${this.currentName}" is being cancelled …`);
		if (this.child !== null) this.abortGroup(this.child);
	}

	/** Plugin unload: stop the child and its whole process group without waiting. */
	dispose(): void {
		if (this.child !== null) this.abortGroup(this.child);
		this.child = null;
	}

	private begin(name: string): void {
		this.running = true;
		this.cancelRequested = false;
		this.currentName = name;
	}

	private end(): void {
		this.progress?.hide();
		this.progress = null;
		this.running = false;
		this.child = null;
		this.cancelRequested = false;
	}
}
