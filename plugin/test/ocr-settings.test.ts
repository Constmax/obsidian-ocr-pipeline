import assert from "node:assert/strict";
import { test } from "node:test";

import {
	DEFAULT_OCR_SETTINGS,
	OCR_ENGINES,
	COPY_LOCATIONS,
	isOcrEngine,
	parseOcrSettings,
	saveResultOf,
	suggestCopyFolders,
	textLayerTargetOf,
	toggleReplaceOriginal,
	withSaveResult,
} from "../src/ocr-settings.ts";

const OUTPUT_DEFAULTS = {
	replaceOriginal: true,
	copyLocation: "beside",
	copyFolder: "OCR copies",
	scanAsPattern: false,
} as const;

test("defaults: automatic engine, the original is replaced; a copy would go next to it", () => {
	assert.deepEqual(DEFAULT_OCR_SETTINGS, { ocrEngine: "auto", ...OUTPUT_DEFAULTS });
});

test("saved values survive a reload through data.json", () => {
	for (const ocrEngine of OCR_ENGINES) {
		const saved = { ocrEngine };
		const reloaded = JSON.parse(JSON.stringify(saved)) as unknown;
		assert.deepEqual(parseOcrSettings(reloaded), { ocrEngine, ...OUTPUT_DEFAULTS });
	}
	for (const copyLocation of COPY_LOCATIONS) {
		const saved = {
			ocrEngine: "apple",
			replaceOriginal: false,
			copyLocation,
			copyFolder: "Scans/OCR",
			scanAsPattern: true,
		};
		const reloaded = JSON.parse(JSON.stringify(saved)) as unknown;
		assert.deepEqual(parseOcrSettings(reloaded), saved);
	}
});

test("a copy goes beside the original or into the copy folder", () => {
	assert.deepEqual([...COPY_LOCATIONS], ["beside", "folder"]);
});

test("an invalid copy location falls back to next to the original", () => {
	for (const copyLocation of ["replace", "", 1, null, ["folder"]]) {
		assert.equal(parseOcrSettings({ copyLocation }).copyLocation, "beside", JSON.stringify(copyLocation));
	}
});

test("the copy folder is a vault path without outer slashes; an unusable one gets the default", () => {
	const folder = (copyFolder: unknown) => parseOcrSettings({ copyFolder }).copyFolder;
	assert.equal(folder("  /Scans//OCR/ "), "Scans/OCR");
	assert.equal(folder("OCR-Kopien"), "OCR-Kopien");
	assert.equal(folder("./Scans/./OCR"), "Scans/OCR");
	for (const bad of ["", "  ", "/", ".", "../outside", "a/../b", "a/..", ".ocr", "a/.hidden", "a\\b", 3, null]) {
		assert.equal(folder(bad), "OCR copies", JSON.stringify(bad));
	}
});

test("no saved data, or data without an engine, gets the defaults", () => {
	for (const saved of [{ otherKey: true }, {}, null, undefined, "garbage"]) {
		assert.deepEqual(parseOcrSettings(saved), DEFAULT_OCR_SETTINGS, JSON.stringify(saved));
	}
});

test("an invalid engine falls back to the default", () => {
	for (const ocrEngine of ["easyocr", "Paddle", "", 3, null, ["apple"], {}]) {
		assert.equal(parseOcrSettings({ ocrEngine }).ocrEngine, "auto", JSON.stringify(ocrEngine));
	}
});

test("only the OCR fields are returned; settings removed in #180 drop out", () => {
	assert.deepEqual(
		Object.keys(
			parseOcrSettings({ ocrEngine: "apple", splitColumns: true, maxDpi: 300 }),
		),
		["ocrEngine", "replaceOriginal", "copyLocation", "copyFolder", "scanAsPattern"],
	);
});

test("PaddleOCR is a valid stored engine (issue #73)", () => {
	assert.deepEqual([...OCR_ENGINES], ["auto", "apple", "tesseract", "paddle"]);
	assert.equal(isOcrEngine("paddle"), true);
	assert.equal(parseOcrSettings({ ocrEngine: "paddle" }).ocrEngine, "paddle");
});

test("folder suggestions: visible folders matching the typed text, prefix matches first", () => {
	const folders = ["Scans", "Scans/OCR", "Jura/Scans", "Notes", ".trash", "Notes/.hidden", "Archiv/OCR copies"];
	assert.deepEqual(suggestCopyFolders(folders, ""), [
		"Archiv/OCR copies",
		"Jura/Scans",
		"Notes",
		"Scans",
		"Scans/OCR",
	]);
	assert.deepEqual(suggestCopyFolders(folders, "scan"), ["Scans", "Scans/OCR", "Jura/Scans"]);
	assert.deepEqual(suggestCopyFolders(folders, " /ocr"), ["Archiv/OCR copies", "Scans/OCR"]);
	assert.deepEqual(suggestCopyFolders(folders, "xyz"), []);
});

test("a non-boolean replaceOriginal falls back to replacing", () => {
	for (const replaceOriginal of ["false", 0, null, undefined, {}]) {
		assert.equal(parseOcrSettings({ replaceOriginal }).replaceOriginal, true, JSON.stringify(replaceOriginal));
	}
	assert.equal(parseOcrSettings({ replaceOriginal: false }).replaceOriginal, false);
});

test("the action writes the original or a copy, as replaceOriginal says", () => {
	assert.equal(textLayerTargetOf(DEFAULT_OCR_SETTINGS), "original");
	assert.equal(textLayerTargetOf({ ...DEFAULT_OCR_SETTINGS, replaceOriginal: false }), "copy");
});

test("the toggle flips replace and copy and keeps the copy location", () => {
	const folder = { ...DEFAULT_OCR_SETTINGS, copyLocation: "folder" as const, copyFolder: "Scans/OCR" };
	const toggled = toggleReplaceOriginal(folder);
	assert.deepEqual(toggled, { ...folder, replaceOriginal: false });
	assert.deepEqual(toggleReplaceOriginal(toggled), folder);
});

test("Save result maps replace, copy beside and copy folder onto the two fields", () => {
	const base = { ...DEFAULT_OCR_SETTINGS, copyLocation: "folder" as const };
	assert.equal(saveResultOf(base), "replace");
	assert.equal(saveResultOf({ ...base, replaceOriginal: false }), "folder");
	assert.equal(saveResultOf({ ...base, replaceOriginal: false, copyLocation: "beside" }), "beside");
	// Replace keeps the copy location for the next toggle.
	assert.deepEqual(withSaveResult(base, "replace"), base);
	assert.deepEqual(withSaveResult(base, "beside"), { ...base, replaceOriginal: false, copyLocation: "beside" });
	assert.deepEqual(withSaveResult(base, "folder"), { ...base, replaceOriginal: false });
});

test("the PdfCraft repaint is on only for a saved true (#284)", () => {
	assert.equal(parseOcrSettings({ scanAsPattern: true }).scanAsPattern, true);
	for (const scanAsPattern of [false, "true", 1, null, undefined]) {
		assert.equal(parseOcrSettings({ scanAsPattern }).scanAsPattern, false);
	}
});
