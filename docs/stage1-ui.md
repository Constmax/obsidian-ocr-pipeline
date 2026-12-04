# Safe Stage-1 OCR from the Obsidian review view

_Since #260 the plugin ("OCR Text Layer") offers only the OCR text layer action; the review view and every pdf2md path were removed with pdf2md._

**Status:** Implemented (#63 `reprocess-raw --output`, #64 process module, #65
settings, #66 action and entry points, #67 page exemptions); since #180 the
action writes into the source with `reprocess-raw --in-place`. Kept as the design
record: the steps below describe the intent, and the *Implemented in* notes
say where the code landed. Current behavior is documented in
[`review-view.md`](review-view.md) and [`scripts-detail.md`](scripts-detail.md).
PaddleOCR in the engine setting (#73): implemented, fast mode only, offered
where `reprocess-raw --check-engine` passes; #71 decides whether it stays.

**Superseded in part by #180:** the user decided that the action writes the
text layer into the source PDF instead of a sibling copy. The action is now
**Add OCR text layer** and runs `reprocess-raw --in-place`, with the safety
invariants below (updated for #180). The 1.0 review (#234) added three
safeguards: the replaced file goes to the trash, in-place adds only a text
layer, and a PDF whose pages all have text is refused. Sections 1 and 3 below
describe the original copy design.

## Goal

Let a user create a searchable PDF from Obsidian without risking the source
file. The normal result is a new sibling PDF such as `casebook-ocr.pdf`.

PaddleOCR is optional and specified separately in
[`paddle-textlayer.md`](paddle-textlayer.md). The UI must not wait for that
engine.

## Safety invariants

- The plugin remains a thin desktop client around installed Stage-1 CLIs.
- The source PDF changes only after processing and all quality gates
  succeed, in one atomic rename of a hidden same-folder copy over it; it is
  never a partial file. (Before #180: the source was untouched and a sibling
  destination appeared only after the gates passed.)
- Failure or cancellation leaves the source byte-identical and no partial
  PDF, hidden temporary copy or `_FAILED_` artifact in the vault.
- A source that changed during OCR, or is read-only or locked, or sits in a
  folder that is not writable, is not replaced.
- In-place adds only a text layer (`pdf-combine --text-only`): no
  Ghostscript step (MediaBox fix, downscaling, column split), no rotation or deskew,
  `--optimize 0`. The page images and annotations stay byte for byte. A PDF
  whose pages all have text is refused, because OCRmyPDF would add nothing.
- Every run can be undone: the replaced file is kept by `--keep-original`
  and the plugin moves it to the trash.
- Once the rename starts, cancellation is ignored, so the reported outcome is
  the real one.
- Existing text is preserved by default. Destructive force-OCR behavior is a
  separate, exceptional workflow.
- Cancellation terminates the whole process group, including OCRmyPDF and its
  child processes.
- The plugin runs at most one Stage-1 or Stage-2 conversion at a time.

These are release gates, not later polish.

## 1. Add a source-preserving CLI interface

Extend `bin/reprocess-raw.sh` with an explicit output mode:

```bash
reprocess-raw source.pdf --output destination.pdf [pdf-combine options]
```

Keep the current no-`--output` behavior backward-compatible for existing shell
users. The new mode has these semantics:

1. Canonicalize source and destination before starting. Reject the same file,
   an existing destination, or a destination that resolves to the source.
2. Process in a private temporary directory outside the vault.
3. Preserve existing PDF text by default; do not pass `--force-ocr`.
4. Run the existing page-count, file-size, and B5 text-coverage checks. B5
   means at least 50 extracted characters per non-exempt page, not merely a
   non-empty text layer.
5. On success, copy to a hidden temporary file with a non-PDF suffix in the
   destination directory, then publish it with an atomic no-clobber operation.
   A plain `cp` or `mv` is insufficient because a destination created during
   OCR must not be overwritten. Use a same-filesystem exclusive primitive and
   fail cleanly if the final name appeared after the initial check.
   In Bash that primitive is effectively `ln` (fails if the target exists)
   followed by removing the temporary name.
   *Resolved in #63:* `ln` works and refuses existing targets inside both
   iCloud Drive vault locations (`~/Documents` and the Obsidian iCloud
   container), so there is no `mv` fallback. BSD `ln` links *into* a folder
   that appears under the destination name, so the script confirms the new
   link is the destination itself. Details in
   [`scripts-detail.md`](scripts-detail.md#source-preserving-mode---output-file).
6. On failure or cancellation, clean up all temporary output. `_FAILED_`
   artifacts remain available only to the legacy in-place shell workflow.

`--allow-pages` continues to exempt exact pages from B5 without weakening the
gate for other pages. It must not change page numbering or output order.

An in-place Obsidian action is outside the first release. If added later, it
must still build and validate a complete temporary result before an atomic
final replacement.

**Complete when:** shell tests in `bin/test/` (stubbing OCR like the existing
tests) prove byte-for-byte source immutability,
same-file and collision rejection (including a destination-created-during-run
race), atomic publication, cleanup on failure and signal, correct 50-character
B5 behavior, and stable `--allow-pages` semantics.

## 2. Deepen the plugin process module

Prerequisite: #53 extracts the conversion lifecycle (running state, child
ownership, cancellation, timeout, result mapping) from `main.ts` into a
`ConversionController`. Add the Stage-1 call there; without #53 this step
would duplicate that lifecycle inside `main.ts`.

Keep process management in `plugin/src/conversion.ts` and extend its interface
instead of adding a second spawn path. The Stage-1 call accepts:

- source and destination paths;
- CLI path and working directory;
- engine, split-column, and allowed-page options;
- injected spawn and termination functions for tests; and
- the existing progress, completion, and error callbacks.

Spawn the CLI in a new process group on macOS. Cancellation first sends
`SIGTERM` to the group, waits a bounded interval, then sends `SIGKILL` if any
member remains. Treat an already-exited group as successful cancellation
cleanup, not a secondary error. Plugin unload uses the same group termination;
a detached group otherwise keeps running after Obsidian closes.

Use indeterminate progress for the first release. A future CLI can emit JSON
progress without changing the UI-facing conversion interface.

*Implemented in #64* as `createSearchableCopy` and `terminateProcessGroup` in
`conversion.ts` and `ConversionController.runOcr`. Two additions: the spawn
prepends `~/bin`, `/opt/homebrew/bin` and `/usr/local/bin` to `PATH`, because
Obsidian started from the Dock lacks them and `reprocess-raw` needs OCRmyPDF,
qpdf, Ghostscript and Poppler; and Stage 1 has no timeout, since OCR time grows
with page count and the user can cancel. On quit, the `SIGKILL` escalation
only happens if Obsidian is still running when the grace period ends.

**Complete when:** unit tests cover exact arguments, spawn errors, ordinary
failure, cancellation escalation, and callback behavior; a local process-tree
test proves that no descendant remains after cancellation; and all existing
Stage-2 conversion tests stay green.

## 3. Implement the default user workflow

The primary action is **Create searchable copy (OCR)**. It:

- uses saved engine and column settings;
- omits `--force-ocr`;
- proposes `<stem>-ocr.pdf` beside the source;
- stops before spawning when that destination exists; and
- opens the new PDF after success without replacing the source.

Expose the action from:

- the PDF file menu; and
- a command that asks the user to select a PDF.

Pure OCR stays out of the comparison view: creating a searchable copy never
opens or requires it, so the view exposes no entry point for this action.

On success, show a notice with an action to open the sibling PDF. Do not run the
Markdown cache inventory or Stage-2 reconciliation for a Stage-1-only result.

*Implemented in #66* as `runSearchableCopy` in `src/searchable-copy.ts`, reached
from the PDF file menu and the command **Create searchable copy (OCR)**. #66
also added a comparison-view More-menu entry through `currentPdf()`; #96
removed it. The destination check asks the vault adapter, so a file Obsidian
has not indexed also counts. Instead of a notice button, the action waits up
to two seconds for the vault index and opens the new PDF in a new tab. On mobile it shows only the desktop-only message.

If B5 fails, show the exact short pages. Offer **Run with page exemptions…**,
which opens a modal prefilled with those page numbers and reruns only after the
user confirms the explicit list. Do not add a global “ignore B5” setting.

*Implemented in #67.* `createSearchableCopy` collects every page from the
B5 report, not just the last output lines. For such a failure the controller
stays silent, and the action shows a persistent notice naming the pages with
a **Run with page exemptions…** button. The modal (`src/exemption-modal.ts`)
is prefilled and accepts only explicit pages or ranges. If a rerun fails on
further pages, the new prefill keeps the confirmed exemptions and adds the new
pages. A cancelled run never offers exemptions. Exemptions only affect B5;
`pdf-combine`'s document-wide average no longer stands in their way:
`reprocess-raw` lowers it to 1 character per page, so slide decks and mostly
blank documents rely on B5 plus the garbage check, and only a result with
less than one character per page on average (in practice: no text) moves to
the next engine (#218).

An exceptional **Rebuild OCR text layer…** action may be designed after the
safe workflow ships. It must warn that force OCR rasterizes born-digital text
and must still produce a sibling file by default.

**Complete when:** a normal scan, a mixed searchable/scanned PDF, a destination
collision, and an exempt cover page each have one clear path with no source
mutation.

## 4. Add minimal persisted settings

Persist:

```typescript
interface OcrSettings {
  ocrEngine: "auto" | "apple" | "tesseract";
  splitColumns: boolean;
}
```

Defaults are `auto` and `false`. Validate loaded values and explicitly migrate
missing or invalid historical data. Add `paddle` only after the engine plan's
retention and installation gates pass.

*Implemented in #73, ahead of those gates:* the plugin default (unsplit Apple)
interleaves 27 of 55 hand-checked two-column pages (`bench/ERGEBNIS.md`,
Nachtrag 19–25), so `paddle` (fast mode) is offered now, but only where
`reprocess-raw --check-engine` finds it usable. A stored `paddle` that is not
usable falls back to `auto` with a notice. If #71 discards the engine, the
option goes again.

The action is desktop-only because it needs filesystem paths and child
processes. Resolve paths only through Obsidian's filesystem adapter and show a
precise unsupported-platform message elsewhere.

**Complete when:** settings survive reload, missing and invalid values fall back
predictably, the settings UI passes the sentence-case lint rule, and Paddle is
not offered when it is unavailable.

## Verification matrix

Headless plugin tests:

- exact CLI arguments and absence of `--force-ocr`;
- collision detection before spawn;
- spawn and non-zero-exit errors;
- process-group cancellation and escalation;
- settings defaults, validation, and migration;
- B5 exemption rerun arguments; and
- no regression in the existing Stage-2 workflow.

Shell integration tests:

- source hash is unchanged after success, failure, and cancellation;
- destination appears only after success;
- a pre-existing destination is unchanged;
- a destination created while OCR is running is not overwritten;
- short pages fail at 50 characters unless explicitly exempted;
- page exemptions do not hide failures on other pages; and
- no partial or `_FAILED_` vault artifact remains.

Obsidian smoke tests:

- both entry points (command and file menu) target the correct PDF;
- cancellation leaves no OCRmyPDF descendants;
- success opens the sibling and keeps the source available;
- duplicate basenames in different folders resolve correctly;
- settings persist across restart; and
- no partial file appears in the vault during processing.

Before delivery, run from `plugin/`:

```bash
npm run lint
npm run check
npm test
npm run build
```

Commit the regenerated `plugin/main.js` with the source changes.

## Execution order and dependencies

1. Specify `reprocess-raw --output` behavior and shell tests.
2. Implement source-preserving temporary processing and atomic publication.
3. Extend and test the shared plugin process module.
4. Add settings and migration.
5. Add the command and file-menu entry points.
6. Add the B5 exemption modal and exact-page retry.
7. Run local process-tree and Obsidian smoke tests.
8. Run the full plugin, shell, and Python verification suites.

Steps 3–6 may start only after the CLI interface is stable; steps 3, 5, and 6
also require #53. PaddleOCR has no
place in this dependency chain.

## Estimated effort

| Work | Estimate |
| --- | ---: |
| Source-preserving CLI mode and tests | 0.5–1 day |
| Plugin process management and cancellation | 0.5 day |
| Settings and three UI entry points | 0.5 day |
| B5 exemption flow and smoke tests | 0.5–1 day |
| **Total** | **2–3 days** |
