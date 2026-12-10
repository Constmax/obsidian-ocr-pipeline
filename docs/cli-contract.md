# CLI Contract — Stage 1 ↔ Plugin

_Issue #55. The plugin is a thin client: it spawns `reprocess-raw` and reads its output. Everything it relies on is pinned in [`contracts/cli-contract.json`](../contracts/cli-contract.json). Both test suites read this file (`bin/test/test_stage1_contract.py`, `plugin/test/cli-contract.test.ts`), so a change on only one side turns CI red. Stage 2 (`pdf2md`) and its part of the contract (progress events, page cases, preview format) are archived at the git tag `pdf2md-archiv`._

To change the contract, change the JSON file first, then both sides, in one PR.

## 1. Exit Codes

| Code | Contract name | Meaning |
|---|---|---|
| 0 | `success` | Run finished; `--check-engine`: a run would start on that engine |
| 1 | `error` | Failure, with its reason on a `❌` line (section 2); usage errors exit `1` too |
| 4 | `check-failed` | `--check-engine`: the engine is not usable, reason on stderr |

## 2. Messages (`reprocess-raw`, `verify_pages.py`)

Stage 1 has no structured channel. The plugin reads human lines, and the contract pins the exact lines the real scripts print:

- **B5 short pages** (stderr of `verify_pages.py`, passed through by `reprocess-raw`): `   🗑️  Page 3: only 5 characters (min: 50)`. The plugin collects the page numbers with `SHORT_PAGE_LINE` and offers them as exemptions.
- **Failure reason:** the last line starting with `❌` (stdout or stderr), e.g. `❌ File not found: missing.pdf`. The plugin shows it without the marker. It reads the last five lines of each stream, stdout before stderr, so a `❌` line on stderr wins. A failed pipeline prints its cause on such a line, and `reprocess-raw` adds none after it (#217); the contract pins one quality-gate failure (`stage1.qualityGate`): `❌ Quality gate failed: only 0 characters per page (min: 1) — no file written` (the gate's average floor is 1, #218).
- **Run mode** (#180): the plugin runs `reprocess-raw <pdf> --in-place --keep-original <vault path>`, or `reprocess-raw <pdf> --output <vault path> --text-only` when the setting Save result asks for a copy. The setting Scan as pattern for PdfCraft adds `--scan-as-pattern` to either (#284). Every refusal, including `❌ Source changed during processing, not replacing it: …` and `❌ Every page already has a text layer, nothing to add: …`, reaches the user through the failure-reason rule above; none is pinned separately. Once the replacing rename starts, the script ignores `SIGTERM`, so a cancelled run never reports success and a successful one never reports cancellation.
- **Version** (#225, `stage1.version`): `reprocess-raw --version` prints one line, `reprocess-raw <version> (contract <n>, commit <sha>)`, and exits `0`. `<version>` is the checkout's one version (`plugin/manifest.json`), `<n>` is `contractVersion` of `contracts/cli-contract.json` (bump it when the plugin can no longer read the CLIs), `<sha>` is the short commit or `unknown`. Once per session (layout ready, desktop only) the plugin compares both with its own manifest version and `CONTRACT_VERSION` in `src/cli.ts`; on a mismatch, or when the CLI prints no version line (older than #225), a notice names both and `./setup.sh`. A missing CLI, or one that gives no answer (timeout, signal), stays silent there: the installation check and every run report it.
- **Engine check** (#73, `stage1.checkEngine`): `reprocess-raw --check-engine --engine paddle --paddle-mode fast` exits `0` (`success`) when a run would start on that engine and `4` (`check-failed`) otherwise, with the reason on stderr; a missing tool (`tesseract` included) or a missing `pikepdf` fails it too (#217). The plugin joins the last stderr lines, drops the `❌` marker, and shows the result as the reason PaddleOCR is not offered or not used. Stage-1 usage errors still exit `1`.
