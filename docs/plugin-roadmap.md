# Plugin Architecture: Thin Client over the Installed CLIs

This document records the architecture decision for the Obsidian plugin
(`plugin/`), what it does today, and what is still missing. It does **not**
track bugs or the work order: open work lives in the
[GitHub issues](https://github.com/Constmax/obsidian-ocr-pipeline/issues).

## What the Plugin Does

A user right-clicks a scanned PDF in the vault, chooses **Add OCR text
layer**, and gets the same PDF back, in place, with an invisible and
searchable text layer. No terminal, no venv, no flags. Action, settings and
smoke test: [plugin.md](plugin.md).

- **OCR text layer:** the PDF file menu and the command palette run
  `reprocess-raw --in-place` (Stage 1, #180), with a progress notice that can
  be hidden while the status bar keeps showing the run, cancellation of the
  whole process group (`SIGTERM`, then `SIGKILL`), page exemptions for the B5
  gate, and the replaced original in the trash. Design record:
  [stage1-ui.md](stage1-ui.md).
- **Settings:** the OCR engine and `reprocess-raw --check-engine`.
- **Contract:** everything the plugin reads from the CLI is pinned in
  [cli-contract.md](cli-contract.md) and tested from both sides.

## The Core Architectural Question

Obsidian plugins are TypeScript running in Electron. This pipeline is Bash +
Python + OCRmyPDF + Ghostscript + Tesseract + Apple Vision. **This cannot be
bundled directly.** Three approaches:

### A · Thin Client via Local Installation (chosen)

The plugin executes the installed CLI via `child_process.spawn` and parses
its output. The pipeline remains the exact code in this repository.

- **Pros:** No re-implementation. Every pipeline fix benefits the plugin.
- **Cons:** Desktop only (`child_process` does not exist on mobile). The user
  must run `./setup.sh` beforehand. A plugin relying on external binaries would
  need clear labeling for the Community Store; this one is private.
- **Interface:** Stage 1 prints human text; the plugin reads exit codes and a
  few pinned message lines from it (see [cli-contract.md](cli-contract.md)).

### B · Sidecar Daemon

A lightweight local HTTP server started by the plugin and served via `fetch`.

- **Pros:** Engines stay loaded between jobs. Clean progress via Server-Sent
  Events. Precursor to "runs on Mac, controlled from iPad".
- **Cons:** Process lifecycle, port conflicts, zombie processes on Obsidian
  crashes. Significantly more code for marginal gains.

### C · Re-implementation in TypeScript/WASM

Apple Vision and OCRmyPDF do not exist in WASM, and Tesseract.js is noticeably
worse than native Tesseract. The measured results in `bench/ERGEBNIS.md`
would be void. Non-viable.

**Decision:** A. Revisit B once batch processing across many files becomes the
primary usage pattern.

## What Is Still Missing

- **Batch OCR over many PDFs** (#21).
- **Stage-1 engine model:** issue #133 proposes dropping OCRmyPDF altogether;
  that would change the engines described in
  [paddle-textlayer.md](paddle-textlayer.md).
- **Sidecar daemon and mobile support**: only after the above.

## Non-Goals

- No cloud OCR. Course materials remain local on the machine.
- No change to a PDF's pages: the action adds only a text layer, and the
  replaced original goes to the trash.
- No expectation of error-free OCR. The scan stays the source of truth; the
  text layer makes it searchable.
