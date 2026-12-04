// Version check between the plugin and the installed CLIs (#225): the plugin
// reads `reprocess-raw --version` once per session and names the fix
// (`./setup.sh`) when the CLIs belong to another version.

import assert from "node:assert/strict";
import { test } from "node:test";
import { EventEmitter } from "node:events";
import { readFileSync } from "node:fs";

import { CONTRACT_VERSION, VERSION_LINE, cliVersion, versionProblem, type SpawnFunction } from "../src/cli.ts";

const contract = JSON.parse(
	readFileSync(new URL("../../contracts/cli-contract.json", import.meta.url), "utf8"),
) as { contractVersion: number; stage1: { version: { args: string[]; pattern: string } } };

function fakeSpawn(stdout: string, code: number | null, error?: Error): { spawn: SpawnFunction; calls: string[][] } {
	const calls: string[][] = [];
	const spawnFn = ((command: string, args: string[]) => {
		calls.push([command, ...args]);
		const child = Object.assign(new EventEmitter(), {
			stdout: Object.assign(new EventEmitter(), { setEncoding: () => {} }),
			stderr: Object.assign(new EventEmitter(), { setEncoding: () => {} }),
			kill: () => true,
		});
		setImmediate(() => {
			if (error) {
				child.emit("error", error);
				return;
			}
			child.stdout.emit("data", stdout);
			child.emit("close", code, null);
		});
		return child;
	}) as unknown as SpawnFunction;
	return { spawn: spawnFn, calls };
}

test("the plugin's contract version is the one in contracts/cli-contract.json", () => {
	assert.equal(CONTRACT_VERSION, contract.contractVersion);
});

test("the plugin parses the version line with the contract's pattern", () => {
	assert.equal(VERSION_LINE.source, contract.stage1.version.pattern);
});

test("cliVersion runs the contract's args and reads version, contract and commit", async () => {
	const { spawn, calls } = fakeSpawn("reprocess-raw 0.5.0 (contract 1, commit 1bdec14)\n", 0);
	const found = await cliVersion("/bin/reprocess-raw", "/vault", spawn);
	assert.deepEqual(calls, [["/bin/reprocess-raw", ...contract.stage1.version.args]]);
	assert.deepEqual(found, { kind: "version", version: "0.5.0", contract: 1, commit: "1bdec14" });
});

test("a CLI without --version is reported as older, a missing CLI as missing", async () => {
	const old = fakeSpawn("Usage: reprocess-raw …\n", 1);
	assert.deepEqual(await cliVersion("/bin/reprocess-raw", "/vault", old.spawn), { kind: "unknown" });
	const missing = fakeSpawn("", null, Object.assign(new Error("spawn reprocess-raw ENOENT"), { code: "ENOENT" }));
	assert.deepEqual(await cliVersion("reprocess-raw", "/vault", missing.spawn), { kind: "missing" });
	// No exit code (a killed or unstartable CLI) says nothing about its version.
	const killed = fakeSpawn("", null);
	assert.deepEqual(await cliVersion("reprocess-raw", "/vault", killed.spawn), { kind: "unchecked" });
	assert.equal(versionProblem("0.5.0", { kind: "unchecked" }), null);
});

test("versionProblem is silent when versions match or the CLI is missing", () => {
	assert.equal(versionProblem("0.5.0", { kind: "version", version: "0.5.0", contract: CONTRACT_VERSION, commit: "abc1234" }), null);
	// The installation check and the run itself report a missing CLI.
	assert.equal(versionProblem("0.5.0", { kind: "missing" }), null);
});

test("versionProblem names both versions and ./setup.sh", () => {
	const other = versionProblem("0.5.0", { kind: "version", version: "0.4.0", contract: CONTRACT_VERSION, commit: "abc1234" });
	assert.match(other ?? "", /^OCR Text Layer: .*0\.4\.0.*0\.5\.0.*\.\/setup\.sh/);
	const older = versionProblem("0.5.0", { kind: "unknown" });
	assert.match(older ?? "", /^OCR Text Layer: .*older.*0\.5\.0.*\.\/setup\.sh/);
	const contractOnly = versionProblem("0.5.0", { kind: "version", version: "0.5.0", contract: CONTRACT_VERSION + 1, commit: "abc1234" });
	assert.match(contractOnly ?? "", /contract/);
});
