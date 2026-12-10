import assert from "node:assert/strict";
import { test } from "node:test";
import type { ChildProcess } from "node:child_process";

import {
	OcrRunController,
	classifyOcrFailure,
	resolveCli,
	findCli,
	INSTALL_DOCS_URL,
	type OcrRunHost,
	type PdfSource,
	type ProgressDisplay,
	type TextLayerFunction,
	type TextLayerRequest,
} from "../src/ocr-run.ts";
import type { CliResult, TextLayerOptions } from "../src/cli.ts";

const PDF: PdfSource = { path: "raw/case-01.pdf", basename: "case-01" };

class FakeHost implements OcrRunHost {
	notices: string[] = [];
	progress: string[] = [];
	hidden = 0;
	cancelControl: (() => void) | null = null;
	basePath: string | null = "/vault";

	notify(message: string): void {
		this.notices.push(message);
	}
	showProgress(message: string, onCancel: () => void): ProgressDisplay {
		this.progress.push(message);
		this.cancelControl = onCancel;
		return {
			setMessage: (text) => {
				this.progress.push(text);
			},
			hide: () => {
				this.hidden++;
			},
		};
	}
	vaultBasePath(): string | null {
		return this.basePath;
	}
}

function result(overrides: Partial<CliResult> = {}): CliResult {
	return { code: 0, signal: null, timeout: false, stdoutLast: [], stderrLast: [], ...overrides };
}

interface OcrCall {
	args: [string, string, string];
	spawnFn: unknown;
	options: TextLayerOptions;
	/** Missing shortPages default to none. */
	finish: (result: CliResult & { shortPages?: number[] }) => void;
}

function setup(host = new FakeHost()) {
	const ocrCalls: OcrCall[] = [];
	const groupAborted: ChildProcess[] = [];
	const addTextLayer: TextLayerFunction = (source, cli, cwd, spawnFn, options = {}) =>
		new Promise((resolve) => {
			ocrCalls.push({
				args: [source, cli, cwd],
				spawnFn,
				options,
				finish: (r) => resolve({ shortPages: [], ...r }),
			});
		});
	const controller = new OcrRunController(host, {
		addTextLayer,
		abortGroup: (child) => {
			groupAborted.push(child);
		},
		resolveReprocessRaw: () => "/home/test/bin/reprocess-raw",
	});
	return { host, ocrCalls, groupAborted, controller };
}

const OCR_REQUEST: TextLayerRequest = {
	source: PDF,
	engine: "apple",
	keepOriginal: ".ocr-originals/1/case-01.pdf",
	allowPages: "1",
};

const child = { pid: 42 } as unknown as ChildProcess;

test("runOcr: a copy request passes its output path and no keepOriginal", async () => {
	const { ocrCalls, controller } = setup();
	const running = controller.runOcr({ source: PDF, engine: "apple", output: "raw/case-01-ocr.pdf" });

	const call = ocrCalls[0]!;
	assert.equal(call.options.output, "raw/case-01-ocr.pdf");
	assert.equal("keepOriginal" in call.options, false);
	call.finish(result());
	await running;
});

test("cancel and dispose without a running OCR run do nothing", () => {
	const { host, groupAborted, controller } = setup();
	controller.cancel();
	controller.dispose();
	assert.deepEqual(groupAborted, []);
	assert.deepEqual(host.progress, []);
});

test("resolveCli: prefers ~/bin, then /usr/local/bin, then PATH; falls back to ~/bin", () => {
	const onlyExisting = (...paths: string[]) => (candidate: string) => paths.includes(candidate);
	const cli = "reprocess-raw";

	assert.equal(
		resolveCli(cli, "/opt/bin", "/home/test", onlyExisting("/opt/bin/reprocess-raw", "/home/test/bin/reprocess-raw")),
		"/home/test/bin/reprocess-raw",
	);
	assert.equal(
		resolveCli(cli, "/opt/bin", "/home/test", onlyExisting("/opt/bin/reprocess-raw", "/usr/local/bin/reprocess-raw")),
		"/usr/local/bin/reprocess-raw",
	);
	assert.equal(
		resolveCli(cli, "::/opt/bin:", "/home/test", onlyExisting("/opt/bin/reprocess-raw")),
		"/opt/bin/reprocess-raw",
	);
	assert.equal(resolveCli(cli, "/opt/bin", "/home/test", onlyExisting()), "/home/test/bin/reprocess-raw");
});

test("runOcr: passes paths and options, indeterminate progress, leaves success to the caller", async () => {
	const { host, ocrCalls, controller } = setup();
	const running = controller.runOcr(OCR_REQUEST);

	assert.equal(controller.isRunning, true);
	assert.equal(ocrCalls.length, 1);
	const call = ocrCalls[0]!;
	assert.deepEqual(call.args, [
		"raw/case-01.pdf",
		"/home/test/bin/reprocess-raw",
		"/vault",
	]);
	assert.equal(call.spawnFn, undefined);
	assert.equal(call.options.engine, "apple");
	assert.equal(call.options.keepOriginal, ".ocr-originals/1/case-01.pdf");
	assert.equal(call.options.allowPages, "1");

	call.options.onChild!(child);
	const done = result({ stdoutLast: ["✅ Overwritten: /vault/raw/case-01.pdf"] });
	call.finish(done);

	assert.deepEqual(await running, { ...done, shortPages: [] });
	assert.deepEqual(host.progress, ['OCR Text Layer: Adding a text layer to "case-01" …']);
	assert.equal(host.hidden, 1);
	assert.deepEqual(host.notices, []);
	assert.equal(controller.isRunning, false);
});

test("runOcr: empty allowed pages are not passed", async () => {
	const { ocrCalls, controller } = setup();
	const running = controller.runOcr({ ...OCR_REQUEST, allowPages: "" });
	assert.equal("allowPages" in ocrCalls[0]!.options, false);
	ocrCalls[0]!.finish(result());
	await running;
});

test("runOcr: failure is reported with the script's ❌ reason", async () => {
	const { host, ocrCalls, controller } = setup();
	const running = controller.runOcr(OCR_REQUEST);
	ocrCalls[0]!.finish(
		result({
			code: 1,
			stdoutLast: [
				"📋 B5 Gate: checking chars/page (min: 50)...",
				"❌ B5 gate failed (see pages above) — /vault/raw/case-01.pdf remains unchanged",
				"No file written: /vault/raw/case-01.pdf remains unchanged",
			],
			stderrLast: ["🗑️  Page 3: only 5 characters (min: 50)"],
		}),
	);

	assert.equal((await running)?.code, 1);
	assert.deepEqual(host.notices, [
		"OCR Text Layer: Failed (Code 1) — B5 gate failed (see pages above) — /vault/raw/case-01.pdf remains unchanged.",
	]);
});

test("runOcr: cancel stops the process group, not the single child", async () => {
	const { host, ocrCalls, groupAborted, controller } = setup();
	const running = controller.runOcr(OCR_REQUEST);
	ocrCalls[0]!.options.onChild!(child);

	host.cancelControl!();
	controller.cancel();
	ocrCalls[0]!.finish(result({ code: null, signal: "SIGTERM" }));
	await running;

	assert.deepEqual(groupAborted, [child]);
	assert.deepEqual(host.progress, [
		'OCR Text Layer: Adding a text layer to "case-01" …',
		'OCR Text Layer: "case-01" is being cancelled …',
	]);
	assert.deepEqual(host.notices, ['OCR Text Layer: "case-01" cancelled — the PDF is unchanged.']);
	assert.equal(controller.isRunning, false);
});

test("runOcr: dispose (plugin unload) stops the process group", async () => {
	const { ocrCalls, groupAborted, controller } = setup();
	const running = controller.runOcr(OCR_REQUEST);
	ocrCalls[0]!.options.onChild!(child);

	controller.dispose();
	assert.deepEqual(groupAborted, [child]);

	ocrCalls[0]!.finish(result({ code: null, signal: "SIGTERM" }));
	await running;
});

test("runOcr: refused while another run is active, and without file-system access", async () => {
	const { host, ocrCalls, controller } = setup();
	const ocr = controller.runOcr(OCR_REQUEST);

	assert.equal(await controller.runOcr(OCR_REQUEST), null);
	assert.equal(ocrCalls.length, 1);
	ocrCalls[0]!.finish(result());
	await ocr;
	assert.deepEqual(
		host.notices.filter((n) => n === "OCR Text Layer: An OCR run is already in progress."),
		["OCR Text Layer: An OCR run is already in progress."],
	);

	const noAccess = new FakeHost();
	noAccess.basePath = null;
	const offline = setup(noAccess);
	assert.equal(await offline.controller.runOcr(OCR_REQUEST), null);
	assert.equal(offline.ocrCalls.length, 0);
	assert.deepEqual(noAccess.notices, ["OCR Text Layer: OCR requires file system access (Desktop)."]);
	assert.equal(offline.controller.isRunning, false);
});

test("runOcr: a rejected call is reported and the controller is idle again", async () => {
	const host = new FakeHost();
	const controller = new OcrRunController(host, {
		addTextLayer: () => Promise.reject(new Error("boom")),
		resolveReprocessRaw: () => "/home/test/bin/reprocess-raw",
	});

	assert.equal(await controller.runOcr(OCR_REQUEST), null);
	assert.deepEqual(host.notices, ["OCR Text Layer: Failed — Error: boom."]);
	assert.equal(host.hidden, 1);
	assert.equal(controller.isRunning, false);
});

test("classifyOcrFailure maps signals, start errors, ENOENT, and exit codes", () => {
	const cases: Array<[Partial<CliResult>, string, string]> = [
		[{ code: null, signal: "SIGKILL" }, "killed", "OCR Text Layer: Failed (force terminated (SIGKILL))."],
		[{ code: null, signal: "SIGTERM" }, "signal", "OCR Text Layer: Failed (terminated (Signal SIGTERM))."],
		[{ code: null, stderrLast: ["Error: spawn EACCES"] }, "start-error", "OCR Text Layer: Failed (Start error) — Error: spawn EACCES."],
		[
			{ code: null, stderrLast: ["Error: spawn /home/test/bin/reprocess-raw ENOENT"] },
			"not-found",
			`OCR Text Layer: Failed (Start error) — reprocess-raw not found. Install it with setup.sh: ${INSTALL_DOCS_URL}.`,
		],
		[{ code: 1, stderrLast: ["Traceback", "ValueError: bad page."] }, "exit-code", "OCR Text Layer: Failed (Code 1) — ValueError: bad page."],
		[{ code: 2 }, "exit-code", "OCR Text Layer: Failed (Code 2)."],
	];
	for (const [overrides, kind, message] of cases) {
		const failure = classifyOcrFailure(result(overrides));
		assert.equal(failure.kind, kind, JSON.stringify(overrides));
		assert.equal(failure.message, message);
	}
});

test("runOcr: a B5 failure with short pages is left to the caller", async () => {
	const { host, ocrCalls, controller } = setup();
	const running = controller.runOcr(OCR_REQUEST);
	ocrCalls[0]!.finish({ ...result({ code: 1 }), shortPages: [1, 5] });

	const failed = await running;
	assert.deepEqual(failed?.shortPages, [1, 5]);
	assert.deepEqual(host.notices, []);
	assert.equal(controller.isRunning, false);
});

test("runOcr: a cancelled run reports cancellation and drops short pages", async () => {
	const { host, ocrCalls, controller } = setup();
	const running = controller.runOcr(OCR_REQUEST);
	ocrCalls[0]!.options.onChild!(child);
	controller.cancel();
	ocrCalls[0]!.finish({ ...result({ code: 1 }), shortPages: [2] });

	assert.deepEqual((await running)?.shortPages, []);
	assert.deepEqual(host.notices, ['OCR Text Layer: "case-01" cancelled — the PDF is unchanged.']);
});

test("findCli: null when no candidate exists; resolveCli then falls back to ~/bin", () => {
	const none = () => false;
	assert.equal(findCli("reprocess-raw", "/opt/a", "/home/test", none), null);
	assert.equal(resolveCli("reprocess-raw", "/opt/a", "/home/test", none), "/home/test/bin/reprocess-raw");
	assert.equal(
		findCli("reprocess-raw", "/opt/a", "/home/test", (c) => c === "/opt/a/reprocess-raw"),
		"/opt/a/reprocess-raw",
	);
});

test("runOcr: the pattern repaint reaches the CLI options only when asked for (#284)", async () => {
	for (const scanAsPattern of [true, undefined]) {
		const { ocrCalls, controller } = setup();
		const running = controller.runOcr({ ...OCR_REQUEST, ...(scanAsPattern ? { scanAsPattern } : {}) });

		const call = ocrCalls[0]!;
		assert.equal(call.options.scanAsPattern, scanAsPattern);
		call.finish(result());
		await running;
	}
});
