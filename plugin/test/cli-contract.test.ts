// Consumer side of the CLI contract with the Stage-1 scripts (Issue #55).
// contracts/cli-contract.json is read here and by
// bin/test/test_stage1_contract.py: an exit code or a message changed on only
// one side turns one of the suites red. The plugin reads `exitCodes` and
// `stage1`.

import assert from "node:assert/strict";
import { test } from "node:test";
import { EventEmitter } from "node:events";
import { readFileSync } from "node:fs";

import {
	SHORT_PAGE_LINE,
	checkEngine,
	type ConversionResult,
	type SpawnFunction,
} from "../src/conversion.ts";
import { classifyOcrFailure } from "../src/conversion-controller.ts";

interface Contract {
	exitCodes: Record<string, number>;
	stage1: {
		shortPages: { stderr: string[]; shortPageNumbers: number[] };
		failure: { stdout: string[]; reason: string };
		qualityGate: { line: string; reason: string };
		checkEngine: {
			args: string[];
			notUsable: { exitCode: string; stderr: string[]; reason: string };
		};
	};
}

const contract = JSON.parse(
	readFileSync(new URL("../../contracts/cli-contract.json", import.meta.url), "utf8"),
) as Contract;

function result(overrides: Partial<ConversionResult>): ConversionResult {
	return { code: 0, signal: null, timeout: false, stdoutLast: [], stderrLast: [], ...overrides };
}

test("contract: Stage-1 B5 lines yield the short pages", () => {
	const pages = contract.stage1.shortPages.stderr
		.map((line) => SHORT_PAGE_LINE.exec(line))
		.map((match) => (match === null ? null : Number(match[1])));
	assert.deepEqual(pages, contract.stage1.shortPages.shortPageNumbers);
});

test("contract: the Stage-1 failure line gives the failure reason", () => {
	const failure = classifyOcrFailure(
		result({ code: contract.exitCodes["error"], stdoutLast: contract.stage1.failure.stdout }),
	);
	assert.equal(
		failure.message,
		`OCR Text Layer: Failed (Code ${contract.exitCodes["error"]}) — ${contract.stage1.failure.reason}.`,
	);
});

test("contract: a quality-gate failure gives its cause, not the unchanged source", () => {
	const spec = contract.stage1.qualityGate;
	const failure = classifyOcrFailure(
		result({
			code: contract.exitCodes["error"],
			stdoutLast: [spec.line, "/vault/scan.pdf remains unchanged"],
			stderrLast: ["🔄 Fallback: Apple Vision → Tesseract (quality gate failed)"],
		}),
	);
	assert.equal(
		failure.message,
		`OCR Text Layer: Failed (Code ${contract.exitCodes["error"]}) — ${spec.reason}.`,
	);
});

test("contract: --check-engine arguments and the reason of an unusable engine", async () => {
	const spec = contract.stage1.checkEngine;
	const calls: string[][] = [];
	const child = new EventEmitter() as EventEmitter & {
		stdout: EventEmitter & { setEncoding(): void };
		stderr: EventEmitter & { setEncoding(): void };
	};
	child.stdout = Object.assign(new EventEmitter(), { setEncoding: () => {} });
	child.stderr = Object.assign(new EventEmitter(), { setEncoding: () => {} });
	const spawnFn = ((_command: string, args: readonly string[]) => {
		calls.push([...args]);
		return child;
	}) as unknown as SpawnFunction;

	const pending = checkEngine("paddle", "/x/reprocess-raw", "/vault", spawnFn);
	child.stderr.emit("data", spec.notUsable.stderr.join("\n") + "\n");
	child.emit("close", contract.exitCodes[spec.notUsable.exitCode]);
	assert.equal(await pending, spec.notUsable.reason);
	assert.deepEqual(calls, [spec.args]);
});
