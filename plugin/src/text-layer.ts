// "Add OCR text layer": the plugin's one action, behind the PDF file menu and
// the command. Runs `reprocess-raw` through the OcrRunController with the
// saved OCR settings. On the original (Save result = replace) it runs
// `--in-place`, so the PDF keeps its path and every link to it (#180). The CLI replaces the file only
// after all checks passed, in one rename; on failure or cancellation it stays
// as it was. The replaced file is kept (`--keep-original`) and moved to the
// trash, so every run can be undone. A copy run
// `--output <name>-ocr.pdf --text-only` instead, beside the original or in the
// copy folder as the settings say: the original is never written, and an
// existing file is never overwritten.
// When the B5 gate reports pages with too little text, the action offers
// "Run with page exemptions…" and reruns only with the list the user
// confirms. Free of Obsidian imports so it runs under `node --test`; the
// plugin supplies a TextLayerHost.

import { type OcrRunController, type PdfSource } from "./ocr-run.ts";
import type { TextLayerResult } from "./cli.ts";
import {
	DESKTOP_ONLY_MESSAGE,
	type OcrEngine,
	type OcrSettings,
} from "./ocr-settings.ts";

/** What the action writes: the PDF itself, or a new copy of it. */
export type TextLayerTarget = "original" | "copy";

/** A failed B5 gate, offered to the user as "Run with page exemptions…". */
export interface ExemptionOffer {
	source: PdfSource;
	/** Notice text naming the short pages. */
	message: string;
	shortPages: number[];
	/** Suggested list: the exemptions of this run plus the new short pages. */
	prefill: string;
	/** Reruns with exactly this list; call it only after the user confirmed the list. */
	confirm(pages: string): Promise<void>;
}

/** Everything the action needs from Obsidian. */
export interface TextLayerHost {
	/** False on Obsidian mobile, where no CLI can be spawned. */
	isDesktop: boolean;
	notify(message: string): void;
	settings(): OcrSettings;
	/** Shows the short pages with a way to rerun; nothing reruns unless `offer.confirm` is called. */
	offerExemptions(offer: ExemptionOffer): void;
	/** `reprocess-raw --check-engine`: null when the engine is usable here, otherwise the reason. */
	checkEngine(engine: OcrEngine): Promise<string | null>;
	/** A vault path `<new empty hidden folder>/<fileName>` for `--keep-original`; null if none can be made. */
	originalSlot(fileName: string): Promise<string | null>;
	/** Moves the kept original to the trash; false if it is still at `path`. */
	trashOriginal(path: string): Promise<boolean>;
	/** Removes the slot's folder if it is empty. */
	releaseOriginalSlot(path: string): Promise<void>;
	/** True if a file or folder exists at this vault path. */
	pathExists(path: string): Promise<boolean>;
	/** Creates the vault folder (and its parents) unless it exists; false if that fails or a file has its path. */
	ensureFolder(folder: string): Promise<boolean>;
}

/** How many `<name>-ocr N.pdf` names a copy tries before it gives up. */
const COPY_NAME_ATTEMPTS = 100;

/** The vault folder holding `path`; "" at the vault root. */
function parentFolder(path: string): string {
	const slash = path.lastIndexOf("/");
	return slash < 0 ? "" : path.slice(0, slash);
}

/**
 * The first free copy path in `folder`: `<basename>-ocr.pdf`, then
 * `<basename>-ocr 2.pdf` and so on; null if every attempt is taken.
 */
export async function freeCopyPath(
	folder: string,
	basename: string,
	exists: (path: string) => Promise<boolean>,
): Promise<string | null> {
	const prefix = folder.length > 0 ? `${folder}/` : "";
	for (let n = 1; n <= COPY_NAME_ATTEMPTS; n++) {
		const candidate = `${prefix}${basename}-ocr${n === 1 ? "" : ` ${n}`}.pdf`;
		if (!(await exists(candidate))) return candidate;
	}
	return null;
}

const PAGE_LIST = /^\d+(-\d+)?(,\d+(-\d+)?)*$/;

function bounds(part: string): [number, number] {
	const numbers = part.split("-").map(Number);
	const lo = numbers[0] ?? 0;
	return [lo, numbers[1] ?? lo];
}

/**
 * An explicit page list such as "1, 5-7" in the CLI's form ("1,5-7"), or null
 * if it is empty or malformed, names page 0, or has a backwards range.
 */
export function normalizePageList(input: string): string | null {
	const compact = input.replace(/\s+/g, "");
	if (!PAGE_LIST.test(compact)) return null;
	for (const part of compact.split(",")) {
		const [lo, hi] = bounds(part);
		if (lo < 1 || hi < lo) return null;
	}
	return compact;
}

/** The earlier list followed by the short pages it does not already cover. */
export function mergePageLists(existing: string | undefined, pages: number[]): string {
	const parts = existing ? existing.split(",") : [];
	const covered = (page: number) =>
		parts.some((part) => {
			const [lo, hi] = bounds(part);
			return page >= lo && page <= hi;
		});
	const added = [...new Set(pages)]
		.sort((a, b) => a - b)
		.filter((page) => !covered(page))
		.map(String);
	return [...parts, ...added].join(",");
}

function shortPagesMessage(source: PdfSource, pages: number[]): string {
	const list = pages.join(", ");
	const subject = pages.length === 1 ? `page ${list} has` : `pages ${list} have`;
	return `OCR Text Layer: No text layer added to "${source.basename}" — ${subject} fewer than 50 characters of text. The PDF is unchanged.`;
}

/**
 * The engine this run uses. A stored PaddleOCR is checked first, because the
 * setting can outlive its installation (another Mac, a removed venv): if it
 * is not usable, the run takes Automatic and says so. The other engines are
 * reported by the CLI itself.
 */
async function usableEngine(engine: OcrEngine, host: TextLayerHost): Promise<OcrEngine> {
	if (engine !== "paddle") return engine;
	const problem = await host.checkEngine(engine);
	if (problem === null) return engine;
	host.notify(
		`OCR Text Layer: This run uses Automatic, because Apple Vision + RapidOCR (Paddle fast) cannot run here — ${problem.replace(/\.$/, "")}. ` +
			"Choose another engine in the settings.",
	);
	return "auto";
}

/**
 * Runs the action for one PDF, on the PDF itself or on a new copy.
 * `allowPages` is set only by a confirmed exemption rerun; the B5 gate still
 * checks every page not in that list.
 */
export async function runAddTextLayer(
	source: PdfSource,
	controller: Pick<OcrRunController, "ensureIdle" | "runOcr">,
	host: TextLayerHost,
	target: TextLayerTarget = "original",
	allowPages?: string,
): Promise<void> {
	if (!host.isDesktop) {
		host.notify(DESKTOP_ONLY_MESSAGE);
		return;
	}
	if (!controller.ensureIdle()) return;

	const settings = host.settings();
	const engine = await usableEngine(settings.ocrEngine, host);
	if (target === "copy") {
		await runCopy(source, controller, host, engine, settings, allowPages);
		return;
	}
	const keepOriginal = await host.originalSlot(source.path.split("/").pop() ?? source.path);
	if (keepOriginal === null) {
		host.notify(
			`OCR Text Layer: No text layer added to "${source.basename}" — there is no place to keep the original for the trash. The PDF is unchanged.`,
		);
		return;
	}
	try {
		await run(source, controller, host, engine, settings, keepOriginal, allowPages);
	} finally {
		await host.releaseOriginalSlot(keepOriginal);
	}
}

/** A copy run: the result goes to a new file beside the source or in the copy folder. */
async function runCopy(
	source: PdfSource,
	controller: Pick<OcrRunController, "ensureIdle" | "runOcr">,
	host: TextLayerHost,
	engine: OcrEngine,
	settings: OcrSettings,
	allowPages: string | undefined,
): Promise<void> {
	const refuse = (reason: string) =>
		host.notify(
			`OCR Text Layer: No text layer added to "${source.basename}" — ${reason}. The PDF is unchanged.`,
		);
	let folder = parentFolder(source.path);
	if (settings.copyLocation === "folder") {
		folder = settings.copyFolder;
		if (!(await host.ensureFolder(folder))) {
			refuse(`the copy folder "${folder}" is not a folder and could not be created`);
			return;
		}
	}
	const output = await freeCopyPath(folder, source.basename, (path) => host.pathExists(path));
	if (output === null) {
		refuse(`there is no free name for the copy in "${folder || "/"}"`);
		return;
	}
	const result = await controller.runOcr({
		source,
		engine,
		output,
		...(allowPages ? { allowPages } : {}),
		...(settings.scanAsPattern ? { scanAsPattern: true } : {}),
	});
	if (succeeded(result, source, controller, host, allowPages, "copy")) {
		host.notify(
			`OCR Text Layer: Text layer added to a copy — ${output}. The original is unchanged.`,
		);
	}
}

/**
 * True for a successful run. A B5 failure with short pages offers the
 * exemption rerun; other failures and cancellation were already reported by
 * the controller.
 */
function succeeded(
	result: TextLayerResult | null,
	source: PdfSource,
	controller: Pick<OcrRunController, "ensureIdle" | "runOcr">,
	host: TextLayerHost,
	allowPages: string | undefined,
	target: TextLayerTarget,
): boolean {
	if (result === null) return false;
	if (result.code === 0) return true;
	if (result.shortPages.length > 0) {
		host.offerExemptions({
			source,
			message: shortPagesMessage(source, result.shortPages),
			shortPages: result.shortPages,
			prefill: mergePageLists(allowPages, result.shortPages),
			confirm: async (pages) => {
				const list = normalizePageList(pages);
				if (list !== null) {
					await runAddTextLayer(source, controller, host, target, list);
				}
			},
		});
	}
	return false;
}

async function run(
	source: PdfSource,
	controller: Pick<OcrRunController, "ensureIdle" | "runOcr">,
	host: TextLayerHost,
	engine: OcrEngine,
	settings: OcrSettings,
	keepOriginal: string,
	allowPages: string | undefined,
): Promise<void> {
	const result = await controller.runOcr({
		source,
		engine,
		keepOriginal,
		...(allowPages ? { allowPages } : {}),
		...(settings.scanAsPattern ? { scanAsPattern: true } : {}),
	});
	if (!succeeded(result, source, controller, host, allowPages, "original")) return;
	host.notify(
		(await host.trashOriginal(keepOriginal))
			? `OCR Text Layer: Text layer added — ${source.path}. The original is in the trash.`
			: `OCR Text Layer: Text layer added — ${source.path}. The original could not be moved to the trash; it is at ${keepOriginal}.`,
	);
}
