import { EventEmitter } from "node:events";
import assert from "node:assert/strict";
import { test } from "node:test";
import { spawn, type ChildProcess } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import {
	checkEngine,
	addTextLayer,
	stage1Path,
	terminateProcessGroup,
	type CliResult,
	type SpawnFunction,
} from "../src/cli.ts";

class FakeChild extends EventEmitter {
	stdout = Object.assign(new EventEmitter(), { setEncoding: () => {} });
	stderr = Object.assign(new EventEmitter(), { setEncoding: () => {} });
	exitCode: number | null = null;
	signalCode: NodeJS.Signals | null = null;
	signals: NodeJS.Signals[] = [];
	exitOnSigterm?: number;
	/** Which SIGTERM makes the child exit with `exitOnSigterm`. */
	sigtermsToExit = 1;
	kill = (signal?: NodeJS.Signals) => {
		this.signals.push(signal ?? "SIGTERM");
		const sigterms = this.signals.filter((sent) => sent === "SIGTERM").length;
		if (signal === "SIGKILL") {
			this.signalCode = "SIGKILL";
			this.emit("exit", null, "SIGKILL");
			this.emit("close", null, "SIGKILL");
		} else if (this.exitOnSigterm !== undefined && sigterms >= this.sigtermsToExit) {
			this.exitCode = this.exitOnSigterm;
			this.emit("exit", this.exitOnSigterm, null);
			this.emit("close", this.exitOnSigterm, null);
		}
		return true;
	};
}

function spawnMock(
	calls: Array<{ command: string; args: string[]; options: unknown }>,
	child: FakeChild,
): SpawnFunction {
	return (command: string, args: readonly string[], options?: object) => {
		calls.push({ command, args: [...args], options });
		return child as unknown as ReturnType<SpawnFunction>;
	};
}

test("line spread across two data events counts as one", async () => {
	const child = new FakeChild();
	const promise = addTextLayer("raw/case-01.pdf", "/Users/test/bin/reprocess-raw", "/vault", spawnMock([], child));

	child.stdout.emit("data", "🔍 Checking depend");
	child.stdout.emit("data", "encies...\n");
	child.stdout.emit("data", "last line without newline");
	child.emit("close", 0);

	const result = await promise;
	assert.deepEqual(result.stdoutLast, ["🔍 Checking dependencies...", "last line without newline"]);
});

test("exit code non-zero: stderr lines returned, only last 5", async () => {
	const child = new FakeChild();
	const promise = addTextLayer("raw/broken.pdf", "/Users/test/bin/reprocess-raw", "/vault", spawnMock([], child));

	child.stdout.emit("data", "something\n");
	for (let i = 1; i <= 7; i++) {
		child.stderr.emit("data", `Line ${i}\n`);
	}
	child.emit("close", 1);

	const result = await promise;
	assert.equal(result.code, 1);
	assert.deepEqual(result.stderrLast, ["Line 3", "Line 4", "Line 5", "Line 6", "Line 7"]);
});

test("error on start (child emits 'error') gives null code", async () => {
	const child = new FakeChild();
	const promise = addTextLayer("raw/x.pdf", "/Users/test/bin/reprocess-raw", "/vault", spawnMock([], child));

	child.emit("error", new Error("ENOENT: reprocess-raw missing"));

	const result = await promise;
	assert.equal(result.code, null);
	assert.equal(result.signal, null);
	assert.equal(result.timeout, false);
	assert.ok(
		result.stderrLast.some((z) => z.includes("ENOENT")),
		`expected ENOENT message, got: ${JSON.stringify(result.stderrLast)}`,
	);
});

test("spawnFn throws synchronously: null code, message in stderrLast", async () => {
	const result: CliResult = await addTextLayer(
		"raw/x.pdf",
		"/Users/test/bin/reprocess-raw",
		"/vault",
		() => {
			throw new Error("spawn not available");
		},
	);
	assert.equal(result.code, null);
	assert.deepEqual(result.stderrLast, ["Error: spawn not available"]);
});

test("onChild reports child process", async () => {
	const child = new FakeChild();
	let reported: unknown = null;
	const promise = addTextLayer(
		"raw/case-01.pdf",
		"/Users/test/bin/reprocess-raw",
		"/vault",
		spawnMock([], child),
		{
			onChild: (k) => {
				reported = k;
			},
		},
	);

	child.emit("close", 0);
	await promise;
	assert.equal(reported, child);
});

test("process terminated by signal: signal reported", async () => {
	const child = new FakeChild();
	const promise = addTextLayer("raw/case-01.pdf", "/Users/test/bin/reprocess-raw", "/vault", spawnMock([], child));

	child.emit("close", null, "SIGTERM");

	const result = await promise;
	assert.equal(result.code, null);
	assert.equal(result.signal, "SIGTERM");
});

// ── Stage 1: addTextLayer ──────────────────────────────────────────

test("text layer: exact arguments, own process group, extended PATH", async () => {
	const calls: Array<{ command: string; args: string[]; options: unknown }> = [];
	const child = new FakeChild();
	let reported: unknown = null;
	// A launchd-like PATH, so the expectation does not depend on the shell running the tests.
	const savedPath = process.env.PATH;
	process.env.PATH = "/usr/bin:/bin";
	const promise = addTextLayer(
		"raw/case-01.pdf",
		"/Users/test/bin/reprocess-raw",
		"/vault",
		spawnMock(calls, child),
		{
			engine: "tesseract",
			keepOriginal: ".ocr-originals/1/case-01.pdf",
			allowPages: "1,5-7",
			onChild: (k) => {
				reported = k;
			},
		},
	);
	process.env.PATH = savedPath;

	child.stdout.emit("data", "✅ Overwritten: /vault/raw/case-01.pdf\n");
	child.emit("close", 0);
	const result = await promise;

	assert.equal(calls.length, 1);
	const { command, args, options } = calls[0]! as {
		command: string;
		args: string[];
		options: { cwd: string; stdio: string[]; detached: boolean; env: NodeJS.ProcessEnv };
	};
	assert.equal(command, "/Users/test/bin/reprocess-raw");
	assert.deepEqual(args, [
		"raw/case-01.pdf",
		"--in-place",
		"--engine",
		"tesseract",
		"--keep-original",
		".ocr-originals/1/case-01.pdf",
		"--allow-pages",
		"1,5-7",
	]);
	// Existing text is preserved: --force-ocr is never passed.
	assert.equal(args.includes("--force-ocr"), false);
	assert.equal(options.cwd, "/vault");
	assert.deepEqual(options.stdio, ["ignore", "pipe", "pipe"]);
	assert.equal(options.detached, true);
	assert.equal(options.env.PATH, stage1Path("/usr/bin:/bin"));
	assert.notEqual(options.env.PATH, "/usr/bin:/bin");
	assert.equal(reported, child);
	assert.equal(result.code, 0);
	assert.deepEqual(result.stdoutLast, ["✅ Overwritten: /vault/raw/case-01.pdf"]);
});

test("text layer: defaults pass only the source and --in-place", async () => {
	const calls: Array<{ command: string; args: string[]; options: unknown }> = [];
	const child = new FakeChild();
	const promise = addTextLayer(
		"raw/case-01.pdf",
		"/Users/test/bin/reprocess-raw",
		"/vault",
		spawnMock(calls, child),
		{ allowPages: "" },
	);

	child.emit("close", 0);
	await promise;
	assert.deepEqual(calls[0]!.args, ["raw/case-01.pdf", "--in-place"]);
});

test("text layer: a copy runs --output with --text-only and no --keep-original", async () => {
	const calls: Array<{ command: string; args: string[]; options: unknown }> = [];
	const child = new FakeChild();
	const promise = addTextLayer(
		"raw/case-01.pdf",
		"/Users/test/bin/reprocess-raw",
		"/vault",
		spawnMock(calls, child),
		{ engine: "apple", output: "OCR copies/case-01-ocr.pdf", allowPages: "2" },
	);

	child.emit("close", 0);
	await promise;
	assert.deepEqual(calls[0]!.args, [
		"raw/case-01.pdf",
		"--output",
		"OCR copies/case-01-ocr.pdf",
		"--text-only",
		"--engine",
		"apple",
		"--allow-pages",
		"2",
	]);
});

test("text layer: PaddleOCR always runs in fast mode (issue #73)", async () => {
	const calls: Array<{ command: string; args: string[]; options: unknown }> = [];
	const child = new FakeChild();
	const promise = addTextLayer(
		"raw/case-01.pdf",
		"/Users/test/bin/reprocess-raw",
		"/vault",
		spawnMock(calls, child),
		{ engine: "paddle" },
	);

	child.emit("close", 0);
	await promise;
	assert.deepEqual(calls[0]!.args, [
		"raw/case-01.pdf",
		"--in-place",
		"--engine",
		"paddle",
		"--paddle-mode",
		"fast",
	]);
});

test("text layer: spawn errors and ordinary failure are results, not exceptions", async () => {
	const thrown = await addTextLayer("a.pdf", "/x/reprocess-raw", "/vault", () => {
		throw new Error("spawn not available");
	});
	assert.equal(thrown.code, null);
	assert.deepEqual(thrown.stderrLast, ["Error: spawn not available"]);

	const missing = new FakeChild();
	const missingRun = addTextLayer("a.pdf", "/x/reprocess-raw", "/vault", spawnMock([], missing));
	missing.emit("error", new Error("spawn /x/reprocess-raw ENOENT"));
	const missingResult = await missingRun;
	assert.equal(missingResult.code, null);
	assert.deepEqual(missingResult.stderrLast, ["Error: spawn /x/reprocess-raw ENOENT"]);

	const failing = new FakeChild();
	const failingRun = addTextLayer("a.pdf", "/x/reprocess-raw", "/vault", spawnMock([], failing));
	failing.stdout.emit("data", "❌ Source changed during processing, not replacing it: /vault/a.pdf\n");
	failing.emit("close", 1);
	const failingResult = await failingRun;
	assert.equal(failingResult.code, 1);
	assert.deepEqual(failingResult.stdoutLast, ["❌ Source changed during processing, not replacing it: /vault/a.pdf"]);
});

test("stage1Path: adds missing tool folders first and system folders last", () => {
	assert.equal(
		stage1Path("/usr/bin:/bin:/usr/sbin:/sbin", "/Users/test"),
		"/Users/test/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
	);
	assert.equal(
		stage1Path("/opt/homebrew/bin:/custom::/usr/bin", "/Users/test"),
		"/Users/test/bin:/usr/local/bin:/opt/homebrew/bin:/custom:/usr/bin:/bin:/usr/sbin:/sbin",
	);
	assert.equal(
		stage1Path("", "/Users/test"),
		"/Users/test/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
	);
});

// ── Stage 1: terminateProcessGroup ─────────────────────────────────────────

/** Records signals; the group answers probes until `aliveProbes` is used up. */
function groupSignals(aliveProbes: number, goneOnTerm = false) {
	const sent: Array<[number, NodeJS.Signals | 0]> = [];
	let probes = aliveProbes;
	const signal = (pid: number, sig: NodeJS.Signals | 0) => {
		sent.push([pid, sig]);
		const gone = (sig === "SIGTERM" && goneOnTerm) || (sig === 0 && probes-- <= 0);
		if (gone) throw Object.assign(new Error("kill ESRCH"), { code: "ESRCH" });
	};
	return { sent, signal };
}

const groupLeader = { pid: 4242 } as unknown as ChildProcess;

test("terminateProcessGroup: group that exits after SIGTERM gets no SIGKILL", async () => {
	const { sent, signal } = groupSignals(1);
	await terminateProcessGroup(groupLeader, 1000, signal);

	assert.deepEqual(sent, [
		[-4242, "SIGTERM"],
		[-4242, 0],
		[-4242, 0],
	]);
});

test("terminateProcessGroup: remaining member is escalated to SIGKILL after the grace period", async () => {
	const { sent, signal } = groupSignals(Number.POSITIVE_INFINITY);
	const started = Date.now();
	await terminateProcessGroup(groupLeader, 60, signal);

	assert.ok(Date.now() - started >= 55, "SIGKILL must wait for the grace period");
	assert.deepEqual(sent[0], [-4242, "SIGTERM"]);
	assert.deepEqual(sent[sent.length - 1], [-4242, "SIGKILL"]);
	assert.ok(sent.slice(1, -1).every(([, sig]) => sig === 0));
});

test("terminateProcessGroup: an already exited group is cleaned up, not an error", async () => {
	const { sent, signal } = groupSignals(0, true);
	await terminateProcessGroup(groupLeader, 1000, signal);
	assert.deepEqual(sent, [[-4242, "SIGTERM"]]);
});

test("terminateProcessGroup: a child that never started sends nothing", async () => {
	const { sent, signal } = groupSignals(0);
	await terminateProcessGroup({ pid: undefined } as unknown as ChildProcess, 1000, signal);
	assert.deepEqual(sent, []);
});

function exists(pid: number): boolean {
	try {
		process.kill(pid, 0);
		return true;
	} catch {
		return false;
	}
}

function readPids(file: string): number[] {
	try {
		return readFileSync(file, "utf8").trim().split("\n").filter(Boolean).map(Number);
	} catch {
		return [];
	}
}

async function until(condition: () => boolean, ms: number): Promise<boolean> {
	const deadline = Date.now() + ms;
	while (!condition()) {
		if (Date.now() > deadline) return false;
		await new Promise((done) => setTimeout(done, 20));
	}
	return true;
}

test(
	"process tree: cancellation leaves no descendant, even one that ignores SIGTERM",
	{ skip: process.platform === "win32" },
	async () => {
		const dir = mkdtempSync(join(tmpdir(), "ocr-process-tree-"));
		const pidFile = join(dir, "pids");
		const fixture = new URL("./fixtures/process-tree.sh", import.meta.url).pathname;
		try {
			let leader: ChildProcess | null = null;
			const running = addTextLayer(pidFile, fixture, dir, spawn, {
				onChild: (child) => {
					leader = child;
				},
			});
			const pids = () => readPids(pidFile);
			assert.ok(await until(() => pids().length === 5, 5000), "fixture did not start its descendants");
			const pgid = (leader as ChildProcess | null)?.pid;
			assert.ok(pgid !== undefined);
			assert.ok(pids().every(exists));

			await terminateProcessGroup(leader!, 300);

			// Check before awaiting the result: a surviving descendant keeps the
			// output pipes open, so the result would only arrive once it exits.
			const groupGone = await until(() => !exists(-pgid), 2000);
			assert.ok(groupGone, "process group still has members");
			assert.deepEqual(pids().filter(exists), [], "descendants survived cancellation");
			await running;
		} finally {
			// A failed assertion must not leave the fixture's sleepers running.
			for (const pid of readPids(pidFile).filter(exists)) {
				try {
					process.kill(pid, "SIGKILL");
				} catch {
					// Exited in the meantime.
				}
			}
			rmSync(dir, { recursive: true, force: true });
		}
	},
);

// ── Stage 1: checkEngine (issue #73) ───────────────────────────────────────

test("engine check: usable engine resolves to null", async () => {
	const calls: Array<{ command: string; args: string[]; options: unknown }> = [];
	const child = new FakeChild();
	const promise = checkEngine("paddle", "/Users/test/bin/reprocess-raw", "/vault", spawnMock(calls, child));

	child.stdout.emit("data", "✅ Engine usable\n   🧠 Engine:    PaddleOCR fast (manual)\n");
	child.emit("close", 0);
	assert.equal(await promise, null);
	assert.equal(calls[0]!.command, "/Users/test/bin/reprocess-raw");
	assert.deepEqual(calls[0]!.args, ["--check-engine", "--engine", "paddle", "--paddle-mode", "fast"]);
	const options = calls[0]!.options as { cwd: string; env: NodeJS.ProcessEnv };
	assert.equal(options.cwd, "/vault");
	assert.equal(options.env.PATH, stage1Path(process.env.PATH ?? ""));
});

test("engine check: a failed check returns the CLI's reason", async () => {
	const child = new FakeChild();
	const promise = checkEngine("paddle", "/x/reprocess-raw", "/vault", spawnMock([], child));

	child.stdout.emit("data", "🔍 Checking dependencies...\n");
	child.stderr.emit("data", "❌ PaddleOCR engine is not ready:\n  model file missing: /m/x.onnx\n");
	child.emit("close", 4);
	assert.equal(await promise, "PaddleOCR engine is not ready: model file missing: /m/x.onnx");
});

test("engine check: a CLI that cannot start is a reason too", async () => {
	const child = new FakeChild();
	const promise = checkEngine("paddle", "/x/reprocess-raw", "/vault", spawnMock([], child));

	child.emit("error", new Error("spawn /x/reprocess-raw ENOENT"));
	assert.equal(await promise, "reprocess-raw not found (/x/reprocess-raw)");
	const silent = new FakeChild();
	const quiet = checkEngine("apple", "/x/reprocess-raw", "/vault", spawnMock([], silent));
	silent.emit("close", 1);
	assert.equal(await quiet, "reprocess-raw --check-engine failed (exit code 1)");
});

test("engine check: a silent check is stopped after the timeout and says so", async () => {
	const child = new FakeChild();
	const promise = checkEngine("apple", "/x/reprocess-raw", "/vault", spawnMock([], child), 20);

	assert.equal(await promise, "reprocess-raw --check-engine did not answer");
	assert.deepEqual(child.signals, ["SIGKILL"]);
});

test("engine check: output restarts the timeout, so a slow check that keeps writing is not stopped", async () => {
	// Issue #105: only silence means the child hangs.
	const child = new FakeChild();
	const promise = checkEngine("paddle", "/x/reprocess-raw", "/vault", spawnMock([], child), 40);

	for (let step = 1; step <= 20; step++) {
		await new Promise((done) => setTimeout(done, 5));
		child.stdout.emit("data", `checking ${step}\n`);
	}
	child.emit("close", 0, null);

	assert.equal(await promise, null);
	assert.deepEqual(child.signals, []);
});

test("text layer: the PdfCraft setting adds --scan-as-pattern (#284)", async () => {
	const calls: Array<{ command: string; args: string[]; options: unknown }> = [];
	const child = new FakeChild();
	const promise = addTextLayer(
		"raw/case-01.pdf",
		"/Users/test/bin/reprocess-raw",
		"/vault",
		spawnMock(calls, child),
		{ scanAsPattern: true },
	);

	child.emit("close", 0);
	await promise;
	assert.deepEqual(calls[0]!.args, ["raw/case-01.pdf", "--in-place", "--scan-as-pattern"]);
});
