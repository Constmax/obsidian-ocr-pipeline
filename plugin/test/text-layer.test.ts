import assert from "node:assert/strict";
import { test } from "node:test";

import { type PdfSource, type TextLayerRequest } from "../src/ocr-run.ts";
import type { TextLayerResult } from "../src/cli.ts";
import { DESKTOP_ONLY_MESSAGE, type OcrEngine, type OcrSettings } from "../src/ocr-settings.ts";
import {
	freeCopyPath,
	mergePageLists,
	normalizePageList,
	runAddTextLayer,
	type ExemptionOffer,
	type TextLayerHost,
} from "../src/text-layer.ts";

const SOURCE: PdfSource = { path: "raw/a/case-01.pdf", basename: "case-01" };
const DONE = "OCR Text Layer: Text layer added — raw/a/case-01.pdf. The original is in the trash.";
const SLOT = ".ocr-originals/1/case-01.pdf";

function result(overrides: Partial<TextLayerResult> = {}): TextLayerResult {
	return {
		code: 0,
		signal: null,
		timeout: false,
		stdoutLast: [],
		stderrLast: [],
		shortPages: [],
		...overrides,
	};
}

class FakeHost implements TextLayerHost {
	isDesktop = true;
	notices: string[] = [];
	ocr: OcrSettings = {
		ocrEngine: "tesseract",
		replaceOriginal: true,
		copyLocation: "beside",
		copyFolder: "OCR copies",
		scanAsPattern: false,
	};
	offers: ExemptionOffer[] = [];
	slots: string[] = [];
	/** null: the slot cannot be created. */
	slotFolder: string | null = ".ocr-originals/1";
	trashed: string[] = [];
	trashWorks = true;
	released: string[] = [];
	/** Answer of the engine check: null = usable, otherwise the reason. */
	engineProblem: string | null = null;
	engineChecks: string[] = [];
	/** Vault paths that already exist. */
	existing = new Set<string>();
	ensuredFolders: string[] = [];
	folderWorks = true;

	notify(message: string): void {
		this.notices.push(message);
	}
	settings(): OcrSettings {
		return this.ocr;
	}
	offerExemptions(offer: ExemptionOffer): void {
		this.offers.push(offer);
	}
	async checkEngine(engine: OcrEngine): Promise<string | null> {
		this.engineChecks.push(engine);
		return this.engineProblem;
	}
	async originalSlot(fileName: string): Promise<string | null> {
		if (this.slotFolder === null) return null;
		const slot = `${this.slotFolder}/${fileName}`;
		this.slots.push(slot);
		return slot;
	}
	async trashOriginal(path: string): Promise<boolean> {
		if (this.trashWorks) this.trashed.push(path);
		return this.trashWorks;
	}
	async releaseOriginalSlot(path: string): Promise<void> {
		this.released.push(path);
	}
	async pathExists(path: string): Promise<boolean> {
		return this.existing.has(path);
	}
	async ensureFolder(folder: string): Promise<boolean> {
		this.ensuredFolders.push(folder);
		return this.folderWorks;
	}
}

class FakeController {
	idle = true;
	requests: TextLayerRequest[] = [];
	/** Answers in order; afterwards `answer` repeats. */
	queue: Array<TextLayerResult | null> = [];
	answer: TextLayerResult | null = result();

	ensureIdle(): boolean {
		return this.idle;
	}
	async runOcr(request: TextLayerRequest): Promise<TextLayerResult | null> {
		this.requests.push(request);
		return this.queue.length > 0 ? (this.queue.shift() ?? null) : this.answer;
	}
}

test("normal run: saved settings, no page exemptions, the PDF itself gets the layer", async () => {
	const host = new FakeHost();
	const controller = new FakeController();
	await runAddTextLayer(SOURCE, controller, host);

	// No destination, no force-OCR field: the source keeps its path and its existing text.
	assert.deepEqual(controller.requests, [{ source: SOURCE, engine: "tesseract", keepOriginal: SLOT }]);
	assert.deepEqual(host.slots, [SLOT]);
	assert.deepEqual(host.trashed, [SLOT]);
	assert.deepEqual(host.released, [SLOT]);
	assert.deepEqual(host.notices, [DONE]);
});

test("an original that cannot go to the trash stays in its slot, and the notice says where", async () => {
	const host = new FakeHost();
	host.trashWorks = false;
	await runAddTextLayer(SOURCE, new FakeController(), host);

	assert.deepEqual(host.released, [SLOT]);
	assert.deepEqual(host.notices, [
		"OCR Text Layer: Text layer added — raw/a/case-01.pdf. The original could not be moved to the trash; it is at .ocr-originals/1/case-01.pdf.",
	]);
});

test("no run without a slot for the original", async () => {
	const host = new FakeHost();
	host.slotFolder = null;
	const controller = new FakeController();
	await runAddTextLayer(SOURCE, controller, host);

	assert.deepEqual(controller.requests, []);
	assert.deepEqual(host.notices, [
		'OCR Text Layer: No text layer added to "case-01" — there is no place to keep the original for the trash. The PDF is unchanged.',
	]);
});

test("settings are read when the action starts", async () => {
	const host = new FakeHost();
	const controller = new FakeController();
	host.ocr = { ...host.ocr, ocrEngine: "auto" };
	await runAddTextLayer(SOURCE, controller, host);
	host.ocr = { ...host.ocr, ocrEngine: "apple" };
	await runAddTextLayer({ path: "raw/other.pdf", basename: "other" }, controller, host);

	assert.deepEqual(
		controller.requests.map((r) => [r.engine, r.keepOriginal]),
		[
			["auto", SLOT],
			["apple", ".ocr-originals/1/other.pdf"],
		],
	);
});

test("PaddleOCR runs when the engine check finds it usable (issue #73)", async () => {
	const host = new FakeHost();
	host.ocr = { ...host.ocr, ocrEngine: "paddle" };
	const controller = new FakeController();
	await runAddTextLayer(SOURCE, controller, host);

	assert.deepEqual(host.engineChecks, ["paddle"]);
	assert.deepEqual(
		controller.requests.map((r) => r.engine),
		["paddle"],
	);
	assert.deepEqual(host.notices, [DONE]);
});

test("a stored PaddleOCR that is not usable falls back to Automatic, visibly", async () => {
	const host = new FakeHost();
	host.ocr = { ...host.ocr, ocrEngine: "paddle" };
	host.engineProblem = "PaddleOCR engine is not ready: model file missing: /m/x.onnx";
	const controller = new FakeController();
	await runAddTextLayer(SOURCE, controller, host);

	assert.deepEqual(
		controller.requests.map((r) => r.engine),
		["auto"],
	);
	assert.deepEqual(host.notices, [
		"OCR Text Layer: This run uses Automatic, because Apple Vision + RapidOCR (Paddle fast) cannot run here — " +
			"PaddleOCR engine is not ready: model file missing: /m/x.onnx. Choose another engine in the settings.",
		DONE,
	]);
});

test("other engines are not checked before a run", async () => {
	const host = new FakeHost();
	const controller = new FakeController();
	for (const ocrEngine of ["auto", "apple", "tesseract"] as const) {
		host.ocr = { ...host.ocr, ocrEngine };
		await runAddTextLayer(SOURCE, controller, host);
	}
	assert.deepEqual(host.engineChecks, []);
});

test("failure without short pages, cancellation, or a refused run offers and reports nothing", async () => {
	for (const answer of [result({ code: 1 }), result({ code: null, signal: "SIGTERM" }), null]) {
		const host = new FakeHost();
		const controller = new FakeController();
		controller.answer = answer;
		await runAddTextLayer(SOURCE, controller, host);

		assert.equal(controller.requests.length, 1);
		assert.deepEqual(host.offers, [], JSON.stringify(answer));
		assert.deepEqual(host.notices, [], JSON.stringify(answer));
		// Nothing was replaced: nothing goes to the trash, the empty slot is removed.
		assert.deepEqual(host.trashed, [], JSON.stringify(answer));
		assert.deepEqual(host.released, [SLOT], JSON.stringify(answer));
	}
});

test("a running OCR run refuses before any engine check", async () => {
	const host = new FakeHost();
	host.ocr = { ...host.ocr, ocrEngine: "paddle" };
	const controller = new FakeController();
	controller.idle = false;
	await runAddTextLayer(SOURCE, controller, host);

	assert.deepEqual(host.engineChecks, []);
	assert.deepEqual(controller.requests, []);
});

test("mobile shows the desktop-only message and starts nothing", async () => {
	const host = new FakeHost();
	host.isDesktop = false;
	const controller = new FakeController();
	await runAddTextLayer(SOURCE, controller, host);

	assert.deepEqual(host.notices, [DESKTOP_ONLY_MESSAGE]);
	assert.deepEqual(controller.requests, []);
});

// ── Add OCR text layer to a copy ──────────────────────────────────────────

const COPY_DONE = (path: string) =>
	`OCR Text Layer: Text layer added to a copy — ${path}. The original is unchanged.`;

test("the plain action replaces the original whatever the copy location says", async () => {
	const host = new FakeHost();
	host.ocr = { ...host.ocr, copyLocation: "folder" };
	const controller = new FakeController();
	await runAddTextLayer(SOURCE, controller, host);

	assert.deepEqual(controller.requests, [{ source: SOURCE, engine: "tesseract", keepOriginal: SLOT }]);
	assert.deepEqual(host.ensuredFolders, []);
});

test("copy beside: the copy goes next to the original, which keeps its bytes", async () => {
	const host = new FakeHost();
	const controller = new FakeController();
	await runAddTextLayer(SOURCE, controller, host, "copy");

	assert.deepEqual(controller.requests, [
		{ source: SOURCE, engine: "tesseract", output: "raw/a/case-01-ocr.pdf" },
	]);
	// Nothing is replaced, so no slot for the original and nothing in the trash.
	assert.deepEqual(host.slots, []);
	assert.deepEqual(host.trashed, []);
	assert.deepEqual(host.ensuredFolders, []);
	assert.deepEqual(host.notices, [COPY_DONE("raw/a/case-01-ocr.pdf")]);
});

test("copy beside: a PDF at the vault root gets its copy at the root", async () => {
	const host = new FakeHost();
	const controller = new FakeController();
	await runAddTextLayer({ path: "scan.pdf", basename: "scan" }, controller, host, "copy");

	assert.equal(controller.requests[0]!.output, "scan-ocr.pdf");
});

test("copy folder: the copy goes into the copy folder, which is created when missing", async () => {
	const host = new FakeHost();
	host.ocr = { ...host.ocr, copyLocation: "folder", copyFolder: "Scans/OCR" };
	const controller = new FakeController();
	await runAddTextLayer(SOURCE, controller, host, "copy");

	assert.deepEqual(host.ensuredFolders, ["Scans/OCR"]);
	assert.deepEqual(controller.requests, [
		{ source: SOURCE, engine: "tesseract", output: "Scans/OCR/case-01-ocr.pdf" },
	]);
	assert.deepEqual(host.notices, [COPY_DONE("Scans/OCR/case-01-ocr.pdf")]);
});

test("an existing copy is never overwritten: the next free name is used", async () => {
	const host = new FakeHost();
	host.existing = new Set(["raw/a/case-01-ocr.pdf", "raw/a/case-01-ocr 2.pdf"]);
	const controller = new FakeController();
	await runAddTextLayer(SOURCE, controller, host, "copy");

	assert.equal(controller.requests[0]!.output, "raw/a/case-01-ocr 3.pdf");
});

test("freeCopyPath gives up after 100 taken names", async () => {
	assert.equal(await freeCopyPath("a", "x", async () => true), null);
	assert.equal(await freeCopyPath("", "x", async (p) => p !== "x-ocr 100.pdf"), "x-ocr 100.pdf");
});

test("no copy run when the copy folder cannot be created", async () => {
	const host = new FakeHost();
	host.ocr = { ...host.ocr, copyLocation: "folder" };
	host.folderWorks = false;
	const controller = new FakeController();
	await runAddTextLayer(SOURCE, controller, host, "copy");

	assert.deepEqual(controller.requests, []);
	assert.deepEqual(host.notices, [
		'OCR Text Layer: No text layer added to "case-01" — the copy folder "OCR copies" is not a folder and could not be created. The PDF is unchanged.',
	]);
});

test("a copy run with short pages reruns as a copy after confirmation", async () => {
	const host = new FakeHost();
	const controller = new FakeController();
	controller.queue = [result({ code: 1, shortPages: [2] }), result()];
	await runAddTextLayer(SOURCE, controller, host, "copy");
	await host.offers[0]!.confirm("2");

	assert.deepEqual(
		controller.requests.map((r) => [r.output, r.allowPages]),
		[
			["raw/a/case-01-ocr.pdf", undefined],
			["raw/a/case-01-ocr.pdf", "2"],
		],
	);
	assert.deepEqual(host.notices, [COPY_DONE("raw/a/case-01-ocr.pdf")]);
	assert.deepEqual(host.slots, []);
});

// ── Page exemptions ────────────────────────────────────────────────────────

test("B5 failure offers the short pages and reruns only after confirmation", async () => {
	const host = new FakeHost();
	const controller = new FakeController();
	controller.queue = [result({ code: 1, shortPages: [1, 5] }), result()];
	await runAddTextLayer(SOURCE, controller, host);

	assert.equal(controller.requests.length, 1);
	assert.deepEqual(host.notices, []);
	assert.equal(host.offers.length, 1);
	const offer = host.offers[0]!;
	assert.deepEqual(offer.source, SOURCE);
	assert.deepEqual(offer.shortPages, [1, 5]);
	assert.equal(offer.prefill, "1,5");
	assert.equal(
		offer.message,
		'OCR Text Layer: No text layer added to "case-01" — pages 1, 5 have fewer than 50 characters of text. The PDF is unchanged.',
	);

	await offer.confirm(" 1 ");

	assert.equal(controller.requests.length, 2);
	assert.equal(controller.requests[1]!.allowPages, "1");
	assert.deepEqual(controller.requests[1]!.source, SOURCE);
	assert.deepEqual(host.notices, [DONE]);
});

test("exemptions do not hide failures on other pages", async () => {
	const host = new FakeHost();
	const controller = new FakeController();
	controller.queue = [
		result({ code: 1, shortPages: [1, 3] }),
		result({ code: 1, shortPages: [3] }),
		result(),
	];
	await runAddTextLayer(SOURCE, controller, host);
	await host.offers[0]!.confirm("1");

	assert.equal(host.offers.length, 2);
	const second = host.offers[1]!;
	assert.deepEqual(second.shortPages, [3]);
	assert.equal(second.prefill, "1,3");
	assert.equal(
		second.message,
		'OCR Text Layer: No text layer added to "case-01" — page 3 has fewer than 50 characters of text. The PDF is unchanged.',
	);
	assert.deepEqual(host.notices, []);

	await second.confirm(second.prefill);
	assert.deepEqual(
		controller.requests.map((r) => r.allowPages),
		[undefined, "1", "1,3"],
	);
	assert.deepEqual(host.notices, [DONE]);
});

test("a malformed confirmation reruns nothing", async () => {
	const host = new FakeHost();
	const controller = new FakeController();
	controller.queue = [result({ code: 1, shortPages: [2] })];
	await runAddTextLayer(SOURCE, controller, host);

	for (const input of ["", "abc", "0", "3-1"]) await host.offers[0]!.confirm(input);
	assert.equal(controller.requests.length, 1);
});

test("normalizePageList accepts explicit pages and ranges only", () => {
	assert.equal(normalizePageList("1"), "1");
	assert.equal(normalizePageList(" 1, 5-7 ,9 "), "1,5-7,9");
	assert.equal(normalizePageList("4-4"), "4-4");
	for (const bad of ["", "   ", "0", "5-3", "1,,2", "a", "1-", "-2", "1;2", "1-2-3"]) {
		assert.equal(normalizePageList(bad), null, JSON.stringify(bad));
	}
});

test("mergePageLists keeps earlier exemptions and adds uncovered short pages", () => {
	assert.equal(mergePageLists(undefined, [5, 1, 5]), "1,5");
	assert.equal(mergePageLists("1,4-6", [5, 7, 1]), "1,4-6,7");
	assert.equal(mergePageLists("2", []), "2");
});

test("with the PdfCraft setting on, both runs ask for the scan as a pattern (#284)", async () => {
	for (const target of ["original", "copy"] as const) {
		const host = new FakeHost();
		host.ocr = { ...host.ocr, scanAsPattern: true };
		const controller = new FakeController();
		await runAddTextLayer(SOURCE, controller, host, target);

		assert.equal(controller.requests.length, 1, target);
		assert.equal(controller.requests[0]!.scanAsPattern, true, target);
	}
});
