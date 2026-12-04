// Stage-1 OCR settings for the "Add OCR text layer" action: type, defaults,
// validation of loaded plugin data, the engines the settings tab offers, and
// where a copy goes.
// Free of Obsidian imports so it runs under `node --test`.

/** Engines the settings can store. PaddleOCR runs in fast mode and is offered
 *  only where `reprocess-raw --check-engine` finds it usable (issue #73); the
 *  benchmark in #71 retained it (docs/paddle-textlayer.md). */
export const OCR_ENGINES = ["auto", "apple", "tesseract", "paddle"] as const;
export type OcrEngine = (typeof OCR_ENGINES)[number];

/** Where "Add OCR text layer to a copy" saves `<name>-ocr.pdf`: beside the
 *  original or in the copy folder (`reprocess-raw --output`). */
export const COPY_LOCATIONS = ["beside", "folder"] as const;
export type CopyLocation = (typeof COPY_LOCATIONS)[number];

export interface OcrSettings {
	/** Passed to `reprocess-raw --engine`; `auto` prefers PaddleOCR fast when it is ready,
	 *  then Apple Vision, then Tesseract (#198). */
	ocrEngine: OcrEngine;
	copyLocation: CopyLocation;
	/** Vault path of the copy folder, used when `copyLocation` is `folder`. */
	copyFolder: string;
}

export const DEFAULT_COPY_FOLDER = "OCR copies";

export const DEFAULT_OCR_SETTINGS: OcrSettings = {
	ocrEngine: "auto",
	copyLocation: "beside",
	copyFolder: DEFAULT_COPY_FOLDER,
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
		copyLocation: isCopyLocation(data.copyLocation)
			? data.copyLocation
			: DEFAULT_OCR_SETTINGS.copyLocation,
		copyFolder: normalizeCopyFolder(data.copyFolder) ?? DEFAULT_COPY_FOLDER,
	};
}
