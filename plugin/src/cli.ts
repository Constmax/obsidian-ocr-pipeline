// Child processes of the plugin: `reprocess-raw --in-place` (or `--output` for
// a copy) runs in its own
// process group, so cancellation reaches OCRmyPDF and every other descendant;
// `reprocess-raw --check-engine` checks an engine.

import { spawn, type ChildProcess } from "child_process";
import { homedir } from "os";
import { join } from "path";

export interface CliResult {
	/** Exit code of child process; `null` means not terminated via code (start error, signal, timeout). */
	code: number | null;
	/** Signal if process ended due to signal. */
	signal: NodeJS.Signals | null;
	/** true if the process was stopped after `idleTimeoutMs` without output. */
	timeout: boolean;
	/** Last non-empty stdout lines (at most 5). */
	stdoutLast: string[];
	/** Last non-empty stderr lines (at most 5). */
	stderrLast: string[];
}

// One definition of the offered engines, shared with the settings.
import type { OcrEngine } from "./ocr-settings.ts";
export type { OcrEngine };

export interface TextLayerOptions {
	/** Omitted: the CLI default (`auto`). */
	engine?: OcrEngine;
	/** `--keep-original`: the replaced PDF stays at this path. */
	keepOriginal?: string;
	/** `--output <path> --text-only`: the result goes to this new file and the
	 *  source is never written; `keepOriginal` does not apply. */
	output?: string;
	/** Pages exempt from the B5 gate, e.g. "1,5-7". */
	allowPages?: string;
	/** `--scan-as-pattern`: repaint the scan so PdfCraft does not select the whole page (#284). */
	scanAsPattern?: boolean;
	onChild?: (child: ChildProcess) => void;
}

const LAST_LINES = 5;
/** Time the process group gets after SIGTERM before SIGKILL. */
export const GROUP_GRACE_PERIOD_MS = 5000;
/** How often terminateProcessGroup checks whether the group is gone. */
export const GROUP_POLL_MS = 100;

function safeSetTimeout(fn: () => void, ms?: number): number | ReturnType<typeof setTimeout> {
	if (typeof window !== "undefined") {
		return window.setTimeout(fn, ms);
	}
	return setTimeout(fn, ms);
}

function safeClearTimeout(timer: number | ReturnType<typeof setTimeout> | null): void {
	if (timer === null) return;
	if (typeof window !== "undefined") {
		window.clearTimeout(timer as number);
	} else {
		clearTimeout(timer as ReturnType<typeof setTimeout>);
	}
}

export type SignalFunction = (pid: number, signal: NodeJS.Signals | 0) => void;

/**
 * Stops a child spawned with `detached: true` together with every process in
 * its group. Sends SIGTERM to the group, then SIGKILL once `gracePeriodMs` has
 * passed and a member remains. Resolves when the group is gone or SIGKILL was
 * sent. A group that is already gone counts as cleaned up, not as an error.
 *
 * The leader exiting says nothing about its descendants, so the group is
 * probed with signal 0 instead of watching the child's exit event. Any error
 * (ESRCH: gone; EPERM: the id now belongs to someone else) ends the cleanup.
 */
export function terminateProcessGroup(
	child: ChildProcess,
	gracePeriodMs: number = GROUP_GRACE_PERIOD_MS,
	signal: SignalFunction = (pid, sig) => process.kill(pid, sig),
): Promise<void> {
	return new Promise((done) => {
		const pgid = child.pid;
		if (pgid === undefined) {
			done();
			return;
		}
		const send = (sig: NodeJS.Signals | 0): boolean => {
			try {
				signal(-pgid, sig);
				return true;
			} catch {
				return false;
			}
		};
		if (!send("SIGTERM")) {
			done();
			return;
		}
		const deadline = Date.now() + gracePeriodMs;
		const poll = () => {
			if (!send(0)) {
				done();
				return;
			}
			const remaining = deadline - Date.now();
			if (remaining <= 0) {
				send("SIGKILL");
				done();
				return;
			}
			safeSetTimeout(poll, Math.min(GROUP_POLL_MS, remaining));
		};
		safeSetTimeout(poll, Math.min(GROUP_POLL_MS, gracePeriodMs));
	});
}

export type SpawnFunction = (
	command: string,
	args: readonly string[],
	options?: object,
) => ChildProcess;

function collect(last: string[], line: string): void {
	const cleaned = line.trim();
	if (cleaned.length === 0) return;
	last.push(cleaned);
	if (last.length > LAST_LINES) last.shift();
}

function lineBuffer(last: string[], onLine?: (line: string) => boolean): { write: (chunk: string) => void; flush: () => void } {
	let rest = "";
	return {
		write(chunk: string): void {
			const parts = (rest + chunk).split("\n");
			rest = parts.pop() ?? "";
			for (const line of parts) {
				if (!onLine || onLine(line)) collect(last, line);
			}
		},
		flush(): void {
			if (rest.length > 0) {
				if (!onLine || onLine(rest)) collect(last, rest);
			}
			rest = "";
		},
	};
}

interface RunOptions {
	/** Restarted by every chunk of output, so only a silent child times out. */
	idleTimeoutMs?: number;
	/** Stops the child when `idleTimeoutMs` has passed without output. */
	onTimeout?: (child: ChildProcess) => void;
	onChild?: (child: ChildProcess) => void;
	/** Sees every stderr line; returning false keeps it out of `stderrLast`. */
	onStderrLine?: (line: string) => boolean;
}

/** Spawns one CLI call and collects its result. */
function runProcess(
	command: string,
	args: string[],
	spawnOptions: object,
	spawnFn: SpawnFunction,
	options: RunOptions,
): Promise<CliResult> {
	return new Promise((resolve) => {
		let child: ChildProcess;
		try {
			child = spawnFn(command, args, spawnOptions);
		} catch (err) {
			resolve({
				code: null,
				signal: null,
				timeout: false,
				stdoutLast: [],
				stderrLast: [String(err)],
			});
			return;
		}
		options.onChild?.(child);
		const stdoutLast: string[] = [];
		const stderrLast: string[] = [];
		const stdoutBuf = lineBuffer(stdoutLast);
		const stderrBuf = lineBuffer(stderrLast, options.onStderrLine);

		// Only silence means the child hangs (Issue #105): every chunk of
		// output counts as a sign of life.
		let isTimeout = false;
		let finished = false;
		let timer: number | ReturnType<typeof setTimeout> | null = null;
		const armIdleTimer = () => {
			if (options.idleTimeoutMs === undefined || isTimeout || finished) return;
			safeClearTimeout(timer);
			timer = safeSetTimeout(() => {
				isTimeout = true;
				options.onTimeout?.(child);
			}, options.idleTimeoutMs);
		};
		armIdleTimer();
		child.stdout?.setEncoding("utf8");
		child.stderr?.setEncoding("utf8");
		child.stdout?.on("data", (chunk) => {
			armIdleTimer();
			stdoutBuf.write(String(chunk));
		});
		child.stderr?.on("data", (chunk) => {
			armIdleTimer();
			stderrBuf.write(String(chunk));
		});
		const done = (result: CliResult) => {
			finished = true;
			safeClearTimeout(timer);
			resolve(result);
		};
		child.on("error", (err) => {
			stdoutBuf.flush();
			stderrBuf.flush();
			collect(stderrLast, String(err));
			done({
				code: null,
				signal: null,
				timeout: isTimeout,
				stdoutLast,
				stderrLast,
			});
		});
		child.on("close", (code, signal) => {
			stdoutBuf.flush();
			stderrBuf.flush();
			done({
				code,
				signal: signal ?? null,
				timeout: isTimeout,
				stdoutLast,
				stderrLast,
			});
		});
	});
}

const TOOL_DIRS = (home: string) => [join(home, "bin"), "/opt/homebrew/bin", "/usr/local/bin"];
const SYSTEM_DIRS = ["/usr/bin", "/bin", "/usr/sbin", "/sbin"];

/**
 * PATH for the Stage-1 CLIs. Obsidian started from the Dock inherits launchd's
 * minimal PATH, but reprocess-raw needs ~/bin (the ocrmypdf symlink from
 * setup.sh) and Homebrew's qpdf, gs, and Poppler. Missing tool folders go
 * first, missing system folders last; existing entries keep their order.
 */
export function stage1Path(path: string, home: string = homedir()): string {
	const parts = path.split(":").filter((part) => part.length > 0);
	const missing = (dirs: string[]) => dirs.filter((dir) => !parts.includes(dir));
	return [...missing(TOOL_DIRS(home)), ...parts, ...missing(SYSTEM_DIRS)].join(":");
}

/**
 * Stage-1 engine options. PaddleOCR runs in fast mode only: Apple Vision's
 * lines, citation lines re-read by PP-OCRv5. Accurate mode glued words in
 * bench/ERGEBNIS.md, Nachtrag 22, and has not been re-measured since.
 */
export function engineArgs(engine: OcrEngine): string[] {
	return engine === "paddle"
		? ["--engine", "paddle", "--paddle-mode", "fast"]
		: ["--engine", engine];
}

/** An engine check that has written nothing for this long is stopped. */
export const ENGINE_CHECK_TIMEOUT_MS = 60_000;

/**
 * `reprocess-raw --check-engine` for `engine` (issue #73). Resolves
 * to null when an OCR text layer would run on that engine here, otherwise to
 * the reason, read from the CLI's stderr. Never throws.
 */
export async function checkEngine(
	engine: OcrEngine,
	cli: string,
	cwd: string,
	spawnFn: SpawnFunction = spawn,
	timeoutMs: number = ENGINE_CHECK_TIMEOUT_MS,
): Promise<string | null> {
	const spawnOptions = {
		cwd,
		stdio: ["ignore", "pipe", "pipe"],
		env: { ...process.env, PATH: stage1Path(process.env.PATH ?? "") },
	};
	const result = await runProcess(cli, ["--check-engine", ...engineArgs(engine)], spawnOptions, spawnFn, {
		idleTimeoutMs: timeoutMs,
		onTimeout: (child) => child.kill("SIGKILL"),
	});
	if (result.code === 0) return null;
	if (result.code === null && result.stderrLast.some((line) => /ENOENT/.test(line))) {
		return `reprocess-raw not found (${cli})`;
	}
	const reason = result.stderrLast
		.map((line) => line.replace(/^❌\s*/, ""))
		.join(" ")
		.trim();
	if (reason.length > 0) return reason;
	return result.timeout
		? "reprocess-raw --check-engine did not answer"
		: `reprocess-raw --check-engine failed (exit code ${result.code ?? result.signal ?? "unknown"})`;
}

/** Version of contracts/cli-contract.json this plugin speaks (#225). */
export const CONTRACT_VERSION = 1;

/** The one stdout line of `reprocess-raw --version` (contract: stage1.version). */
export const VERSION_LINE = /^reprocess-raw (\S+) \(contract (\d+), commit (\S+)\)$/;

export type CliVersion =
	| { kind: "version"; version: string; contract: number; commit: string }
	/** The CLI exited without a version line: older than #225. */
	| { kind: "unknown" }
	/** No answer (timeout, signal, spawn error other than ENOENT): not judged. */
	| { kind: "unchecked" }
	/** The CLI could not be started. */
	| { kind: "missing" };

/** `reprocess-raw --version`, run like the engine check. Never throws. */
export async function cliVersion(
	cli: string,
	cwd: string,
	spawnFn: SpawnFunction = spawn,
	timeoutMs: number = ENGINE_CHECK_TIMEOUT_MS,
): Promise<CliVersion> {
	const spawnOptions = {
		cwd,
		stdio: ["ignore", "pipe", "pipe"],
		env: { ...process.env, PATH: stage1Path(process.env.PATH ?? "") },
	};
	const result = await runProcess(cli, ["--version"], spawnOptions, spawnFn, {
		idleTimeoutMs: timeoutMs,
		onTimeout: (child) => child.kill("SIGKILL"),
	});
	if (result.code === null && result.stderrLast.some((line) => /ENOENT/.test(line))) {
		return { kind: "missing" };
	}
	for (const line of result.stdoutLast) {
		const match = VERSION_LINE.exec(line.trim());
		if (result.code === 0 && match) {
			return { kind: "version", version: match[1] ?? "", contract: Number(match[2]), commit: match[3] ?? "" };
		}
	}
	return result.code === null ? { kind: "unchecked" } : { kind: "unknown" };
}

const SETUP_HINT = "Run ./setup.sh in the obsidian-ocr-pipeline checkout of the same version.";

/**
 * The notice for CLIs that do not match this plugin, or null. A missing CLI
 * stays silent here: the installation check and every run already report it;
 * so does a CLI that did not answer, which says nothing about its version.
 */
export function versionProblem(pluginVersion: string, found: CliVersion): string | null {
	switch (found.kind) {
		case "missing":
		case "unchecked":
			return null;
		case "unknown":
			return `OCR Text Layer: The installed CLIs are older than the plugin (${pluginVersion}). ${SETUP_HINT}`;
		case "version":
			if (found.version !== pluginVersion) {
				return `OCR Text Layer: The installed CLIs are version ${found.version}, the plugin is ${pluginVersion}. ${SETUP_HINT}`;
			}
			if (found.contract !== CONTRACT_VERSION) {
				return `OCR Text Layer: The installed CLIs speak contract ${found.contract}, the plugin contract ${CONTRACT_VERSION}. ${SETUP_HINT}`;
			}
			return null;
	}
}

/**
 * `reprocess-raw <source> --in-place [options]`, or
 * `reprocess-raw <source> --output <copy> --text-only [options]` for a copy, with
 * `cwd` as working directory, in a new process group (`detached: true`) so
 * terminateProcessGroup reaches every descendant. No timeout in the first
 * release: OCR time grows with page count, and the user can cancel.
 */
export function addTextLayer(
	source: string,
	cli: string,
	cwd: string,
	spawnFn: SpawnFunction = spawn,
	options: TextLayerOptions = {},
): Promise<TextLayerResult> {
	const args =
		options.output !== undefined
			? [source, "--output", options.output, "--text-only"]
			: [source, "--in-place"];
	if (options.engine !== undefined) args.push(...engineArgs(options.engine));
	if (options.output === undefined && options.keepOriginal !== undefined) {
		args.push("--keep-original", options.keepOriginal);
	}
	if (options.allowPages && options.allowPages.length > 0) {
		args.push("--allow-pages", options.allowPages);
	}
	if (options.scanAsPattern) args.push("--scan-as-pattern");
	const spawnOptions = {
		cwd,
		stdio: ["ignore", "pipe", "pipe"],
		detached: true,
		env: { ...process.env, PATH: stage1Path(process.env.PATH ?? "") },
	};
	const shortPages = new Set<number>();
	return runProcess(cli, args, spawnOptions, spawnFn, {
		...(options.onChild ? { onChild: options.onChild } : {}),
		// Every B5 line counts, not only the last few kept in stderrLast.
		onStderrLine: (line) => {
			const match = SHORT_PAGE_LINE.exec(line);
			if (match) shortPages.add(Number(match[1]));
			return true;
		},
	}).then((result) => ({ ...result, shortPages: [...shortPages].sort((a, b) => a - b) }));
}

/** A run's result with the pages the B5 gate reported as too short. */
export interface TextLayerResult extends CliResult {
	/** Ascending page numbers; empty unless the B5 gate failed. */
	shortPages: number[];
}

/**
 * verify_pages.py: "🗑️  Page 3: only 5 characters (min: 50)".
 * Stage 1 has no structured channel; the exact line is pinned in
 * contracts/cli-contract.json and checked against the real script (Issue #55).
 */
export const SHORT_PAGE_LINE = /\bPage (\d+): only \d+ characters\b/;
