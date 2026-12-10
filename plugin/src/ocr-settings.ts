// Stage-1 OCR settings for the "Add OCR text layer" action: type, defaults,
// validation of loaded plugin data, the engines the settings tab offers, and
// where a copy goes.
// Free of Obsidian imports so it runs under `node --test`.

/** Engines the settings can store. PaddleOCR runs in fast mode and is offered
 *  only where `reprocess-raw --check-engine` finds it usable (issue #73); the
 *  benchmark in #71 retained it (docs/paddle-textlayer.md). */
export const OCR_ENGINES = ["auto", "apple", "tesseract", "paddle"] as const;
export type OcrEngine = (typeof OCR_ENGINES)[number];

/** Where a copy run saves `<name>-ocr.pdf`: beside the original or in the
 *  copy folder (`reprocess-raw --output`). */
export const COPY_LOCATIONS = ["beside", "folder"] as const;
export type CopyLocation = (typeof COPY_LOCATIONS)[number];

export interface OcrSettings {
	/** Passed to `reprocess-raw --engine`; `auto` prefers PaddleOCR fast when it is ready,
	 *  then Apple Vision, then Tesseract (#198). */
	ocrEngine: OcrEngine;
	/** True: "Add OCR text layer" writes into the PDF (`--in-place`); false: into a copy. */
	replaceOriginal: boolean;
	copyLocation: CopyLocation;
	/** Vault path of the copy folder, used when `copyLocation` is `folder`. */
	copyFolder: string;
	/** `reprocess-raw --scan-as-pattern`: the scan is repainted as a pattern fill so
	 *  PdfCraft does not select the whole page on a click beside the text (#284). */
	scanAsPattern: boolean;
}

export const DEFAULT_COPY_FOLDER = "OCR copies";

export const DEFAULT_OCR_SETTINGS: OcrSettings = {
	ocrEngine: "auto",
	replaceOriginal: true,
	copyLocation: "beside",
	copyFolder: DEFAULT_COPY_FOLDER,
	scanAsPattern: false,
};

/** Shown instead of the OCR controls where the action cannot run. */
export const DESKTOP_ONLY_MESSAGE =
	"OCR text layers are only available in Obsidian for desktop: " +
	"OCR runs the locally installed reprocess-raw command.";

export function isOcrEngine(value: unknown): value is OcrEngine {
	return typeof value === "string" && (OCR_ENGINES as readonly string[]).includes(value);
}

export function isCopyLocation(value: unknown): value is CopyLocation {
	return typeof value === "string" && (COPY_LOCATIONS as readonly string[]).includes(value);
}

/**
 * A copy folder as a vault path: trimmed, without empty or `.` segments and
 * outer slashes. Null for an empty path, a backslash, a `..` segment (which
 * could leave the vault), or a hidden segment (`.name`), which Obsidian does
 * not show.
 */
export function normalizeCopyFolder(value: unknown): string | null {
	if (typeof value !== "string" || value.includes("\\")) return null;
	const segments = value
		.trim()
		.split("/")
		.map((segment) => segment.trim())
		.filter((segment) => segment.length > 0 && segment !== ".");
	if (segments.length === 0 || segments.some((segment) => segment.startsWith("."))) return null;
	return segments.join("/");
}

/**
 * OCR settings from saved plugin data. Data from before this setting has no
 * engine; an unknown one (for example "easyocr") is invalid. Both fall back to
 * the default, and so does an unusable copy location or copy folder. The column split and maximum DPI settings were removed in #180
 * (in-place OCR keeps the pages); their saved values drop out.
 */
export function parseOcrSettings(saved: unknown): OcrSettings {
	const data =
		typeof saved === "object" && saved !== null ? (saved as Record<string, unknown>) : {};
	return {
		ocrEngine: isOcrEngine(data.ocrEngine) ? data.ocrEngine : DEFAULT_OCR_SETTINGS.ocrEngine,
		replaceOriginal:
			typeof data.replaceOriginal === "boolean"
				? data.replaceOriginal
				: DEFAULT_OCR_SETTINGS.replaceOriginal,
		copyLocation: isCopyLocation(data.copyLocation)
			? data.copyLocation
			: DEFAULT_OCR_SETTINGS.copyLocation,
		copyFolder: normalizeCopyFolder(data.copyFolder) ?? DEFAULT_COPY_FOLDER,
		scanAsPattern: data.scanAsPattern === true,
	};
}

/**
 * Copy-folder suggestions for the settings field: the vault's visible folders
 * whose path contains the typed text (case-insensitive, outer slashes
 * ignored). Folders whose path starts with it come first; each group is sorted.
 */
export function suggestCopyFolders(folders: readonly string[], query: string): string[] {
	const q = query.trim().replace(/^\/+|\/+$/g, "").toLowerCase();
	const visible = folders.filter(
		(path) => path.length > 0 && !path.split("/").some((segment) => segment.startsWith(".")),
	);
	const matches = visible.filter((path) => path.toLowerCase().includes(q));
	const byPath = (a: string, b: string) => a.localeCompare(b);
	const prefix = matches.filter((path) => path.toLowerCase().startsWith(q)).sort(byPath);
	const rest = matches.filter((path) => !path.toLowerCase().startsWith(q)).sort(byPath);
	return [...prefix, ...rest];
}

/** What "Add OCR text layer" writes under these settings. */
export function textLayerTargetOf(settings: OcrSettings): "original" | "copy" {
	return settings.replaceOriginal ? "original" : "copy";
}

/** The toggle button: replace becomes copy and back; the copy location stays. */
export function toggleReplaceOriginal(settings: OcrSettings): OcrSettings {
	return { ...settings, replaceOriginal: !settings.replaceOriginal };
}

/** The settings dropdown "Save result": one choice over replaceOriginal and copyLocation. */
export const SAVE_RESULTS = ["replace", "beside", "folder"] as const;
export type SaveResult = (typeof SAVE_RESULTS)[number];

export function isSaveResult(value: unknown): value is SaveResult {
	return typeof value === "string" && (SAVE_RESULTS as readonly string[]).includes(value);
}

export function saveResultOf(settings: OcrSettings): SaveResult {
	return settings.replaceOriginal ? "replace" : settings.copyLocation;
}

/** Replace keeps the copy location, so the toggle returns to the last copy choice. */
export function withSaveResult(settings: OcrSettings, result: SaveResult): OcrSettings {
	return result === "replace"
		? { ...settings, replaceOriginal: true }
		: { ...settings, replaceOriginal: false, copyLocation: result };
}
