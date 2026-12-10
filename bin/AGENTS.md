# bin/AGENTS.md

Stage 1: `reprocess-raw` adds a text layer to a PDF via ocrmypdf.

Quirk: never hand tesseract a path under `/tmp` on macOS. Leptonica's
`genPathname()` rewrites it to `$TMPDIR` on purpose, so the file is "not
found" while tesseract still exits 0. Use `mktemp -d`.

## Plugin path

The plugin's "Add OCR text layer" runs `reprocess-raw --in-place
--keep-original <path>` (`plugin/src/cli.ts`, `addTextLayer`) with the
engine the user chose (`plugin/src/ocr-settings.ts`), or `reprocess-raw
--output <copy> --text-only` when the setting Save result asks for a copy
(`--text-only` changes nothing: every run adds a text layer only). No
MediaBox fix, downscaling, rotation or deskew, `--optimize 0` (#180).
The quality gate's average floor is 1 character per page: the B5 gate
checks every page, so slide decks pass (#218). `auto` (the plugin
default) uses PaddleOCR fast when it is ready (#198). The shell-only
commands and the steps only they ran were removed in #276; the plugin is
the only caller.

## Pipeline

- `reprocess-raw.sh` checks the source and destination, runs
  `ocr_text_layer` from `pdf-lib.sh` on a copy, then checks page count and
  B5 and replaces or publishes. Pin a change in `bin/test/test_pipeline.py`
  (OCR step, fallback chains in `test_engine_matrix.py`) or
  `bin/test/test_reprocess_raw_output.py` (modes, publication).
- `--engine auto|apple|tesseract|paddle` is resolved once by `resolve_engine`
  into `RESOLVED_ENGINE`; OCR arguments and the fallback matrix derive from
  that one value.
- `--scan-as-pattern` (plugin setting, off by default) runs
  `scan_as_pattern.py` on the result after B5: page images become pattern
  fills so PdfCraft does not select the whole page (#284). Pinned by
  `test_scan_as_pattern.py` (real pikepdf and poppler, ocrmypdf job).
- The B5 gate (per-page character floor, `verify_pages.py`)
  exists because of `docs/BUGREPORT-2026-07-06-split-merge.md`.
- `bin/test` holds behavioral tests with stubbed tools on `PATH`; only
  `test_hocr_text_layer_order.py`, `test_existing_text_layer.py` and
  `test_appleocr_no_boxes.py` (macOS) run the pinned ocrmypdf.

## Pinned toolchain

Upgrade a pin together with the migration it needs:

- **ocrmypdf `17.8.0`** (`setup.sh`): `bin/` selects engines by plugin
  (`--plugin ocrmypdf_appleocr` / `ocrmypdf_paddle`) and leaves ocrmypdf's own
  `--ocr-engine` at `auto`, which is how both plugins activate
  (`ocrmypdf_paddle._selected`). Verify that mechanism on the new version.
- **ocrmypdf-appleocr `0.3.4`**: from 0.4.0 it self-registers via entry
  point, which collides with the `--plugin` check in `install.sh`.
  `appleocr_no_boxes.py` rebinds its `generate_pdf` to drop the red line
  boxes (#209); `test_appleocr_no_boxes.py` checks that on the new version.
