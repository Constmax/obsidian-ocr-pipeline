// One version everywhere (#225): manifest.json is what Obsidian reads and
// what `reprocess-raw --version` prints,
// package.json is what npm reads, versions.json maps each release to the
// lowest Obsidian version it supports. release.yml checks the tag against
// manifest.json, so a release cannot ship a plugin that reports another
// version.

import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";

function readJson(path: string): Record<string, unknown> {
	return JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8")) as Record<string, unknown>;
}

const manifest = readJson("../manifest.json");
const pkg = readJson("../package.json");
const lock = readJson("../package-lock.json");
const versions = readJson("../versions.json") as Record<string, string>;

test("manifest.json carries a plain semantic version (no v prefix)", () => {
	assert.match(String(manifest.version), /^\d+\.\d+\.\d+$/);
});

test("package.json and package-lock.json match manifest.json", () => {
	assert.equal(pkg.version, manifest.version);
	assert.equal(lock.version, manifest.version);
});

test("ocrmypdf_paddle carries the same version", () => {
	const init = readFileSync(new URL("../../ocrmypdf_paddle/src/ocrmypdf_paddle/__init__.py", import.meta.url), "utf8");
	assert.match(init, new RegExp(`^__version__ = "${String(manifest.version).replace(/\./g, "\\.")}"$`, "m"));
});

test("versions.json lists the current version with the manifest's minAppVersion", () => {
	assert.equal(versions[String(manifest.version)], manifest.minAppVersion);
});
