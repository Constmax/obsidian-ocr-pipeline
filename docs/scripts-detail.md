# reprocess-raw — Complete Flag Reference

`reprocess-raw` is the one Stage-1 command: the plugin's "Add text layer to
PDF" runs it, and so can a terminal. The batch, image and merge commands
(`pdf-auto`, `pdf-workflow`, `pdf-combine`) and the page-rewriting steps
(MediaBox fix, downscaling, rotation, deskew, `--dpi`, `--force-ocr`) were
removed in #276; the column split in #270.

## OCR Options

| Flag | Default | Meaning |
|---|---|---|
| `--engine auto\|apple\|tesseract\|paddle` | `auto` | OCR engine selection |
| `--paddle-mode accurate\|fast` | `fast` | PaddleOCR mode; only with `--engine paddle` |
| `--jobs N` | by RAM (1–4) | Parallel OCR workers |
| `--no-quality-gate` | off | Disable the quality check and the engine fallback |

These options are parsed and validated in one place (`parse_common_option`
in `pdf-lib.sh`): a missing or invalid value (`--jobs 0`) and any unknown
option stop the script with a usage error before any processing. An explicit
`--jobs` is kept as given, even when it equals the default.

### Engine Selection

- `auto`: Uses PaddleOCR in fast mode when its `--paddle-check fast` passes, otherwise Apple Vision if `ocrmypdf-appleocr` is installed, otherwise Tesseract (#198). An installed but unready PaddleOCR is passed over with its reason on stderr
- `apple`: Forces Apple Vision (fails with error if plugin is missing). Every Apple Vision run also loads `bin/appleocr_no_boxes.py`, which keeps the red line boxes `ocrmypdf-appleocr` strokes under the scan out of the text layer (#209)
- `tesseract`: Forces Tesseract (with `--tesseract-pagesegmode 1` for column detection)
- `paddle`: PaddleOCR PP-OCRv5 through the `ocrmypdf_paddle` plugin (fails with an error before any OCR if the plugin does not load or `--paddle-check` finds its runtime, models or, in fast mode, Apple Vision not ready; an `ocrmypdf_paddle` from before that option is reported as too old). The Stage-1 benchmark (#71) retained it in fast mode, which the plugin offers and `auto` prefers. Runs one OCR job whatever `--jobs` says (`--jobs` still applies to a fallback engine). `--paddle-mode fast` lets Apple Vision read the lines and PP-OCRv5 re-read only citation lines (macOS 13+, see [paddle-textlayer.md](paddle-textlayer.md)). `setup.sh` installs the plugin into the Stage-1 venv through `install-paddle.sh` ([installation.md](installation.md#paddleocr-install-paddlesh)).

`resolve_engine` in `pdf-lib.sh` turns the requested engine into one resolved value (`apple`, `tesseract` or `paddle`); the OCR arguments and the fallbacks below are derived from that value alone.

Every OCRmyPDF call adds a text layer and keeps the pages: `--skip-text` (a page that already has text is left as it is), `--optimize 0`, plain PDF (`--output-type pdf`) instead of OCRmyPDF's default PDF/A, and no rotation, deskew, unpaper or Ghostscript step. The PDF/A conversion ran Ghostscript over the whole file: it dropped every annotation (highlights included) and split an existing text layer into one font per glyph, which pdf.js renders measurably slower (#210). `--max-image-mpixels 400` lets pixel-sized pages through without refitting them. Page images and annotations stay byte for byte (#243).

### Jobs

- `auto` (without `--jobs`): Automatically determined via `detect_safe_jobs()` (RAM from `sysctl hw.memsize` on macOS, `/proc/meminfo` on Linux): ≤ 8 GB RAM → 1 job, ≤ 16 GB → 2 jobs, > 16 GB → 4 jobs. Overridable with `--jobs N`.
- `2`: Safe on Apple Silicon with ≥ 16 GB RAM
- `1`: Single-threaded, enforced on 8 GB Macs (M1 Air, etc.)
- `4-8`: High-end machines with abundant RAM only

## Quality Gate

After every OCR run (unless `--no-quality-gate`) the result is checked:
1. **Characters/page** on average ≥ 1: only a result with (next to) no text moves to the next engine. The B5 gate (Check 2 below) checks every page anyway; a floor of 200 made lecture slides, diagrams and mostly blank pages fail after three full OCR passes (#218). Characters are counted as bytes of `pdftotext -raw` output without its page-ending form feeds, so an umlaut counts twice
2. **Garbage score** < 0.40 (catches column mixing, §→88 corruption, unexpected mid-word capitals)
3. **iso ratio** < 0.40 (special check: >40% 1-2 character words = guaranteed column mixing)

Threshold 0.40 instead of 0.30: Tolerates unavoidable OCR artifacts in older Hemmer scans (e.g., "eaglen" for "hemmer") while reliably catching structural failures.

On failure the gate walks a fixed fallback matrix:

| Engine | Then | Then |
|---|---|---|
| Apple Vision | Tesseract | – |
| Tesseract | Apple Vision (if installed) | – |
| PaddleOCR | Apple Vision, or Tesseract without it | Tesseract, after Apple Vision (#198) |

The column split and its retry were removed (#270): with PaddleOCR it cost words and order, and with Apple Vision it misplaced more full-width lines than it fixed (`bench/ERGEBNIS.md`, Nachtrag 26). An engine switch re-runs OCR on the same input, again with `--skip-text`, so pages that already carry text are not rasterized (#215). Every switch is printed on stderr with its reason (`🔄 Fallback: PaddleOCR fast → Apple Vision (quality gate failed)`), and the summary names the engine that produced the file. If every attempt fails, no file is written, and the run's last `❌` line names why (#217): `❌ Quality gate failed: <metric> — no file written` when an attempt produced a result (the metric of the last one, e.g. `only 0 characters per page (min: 1)`), `❌ OCR failed on every attempt — no file written` when every OCR run failed. `reprocess-raw` adds no `❌` line after it.

## reprocess-raw

```bash
reprocess-raw <pdf-file> [--output FILE | --in-place [--keep-original FILE]] [OCR options] [--min-chars N] [--allow-pages LIST] [--scan-as-pattern]
reprocess-raw --check-engine [--engine E] [--paddle-mode M]
reprocess-raw --version
```

Adds a text layer to one PDF and keeps its pages. Workflow:

1. Refuses a PDF whose every page already has text (`verify_pages.py --min-chars 1`), because `--skip-text` would add nothing. Copies the source to a private temporary directory (`$TMPDIR`, outside the vault) and runs OCR with the quality gate on it (`ocr_text_layer` in `pdf-lib.sh`).
2. **Check 1 — Page Count:** Output page count must match original exactly. Mismatch → original remains unchanged, result saved as `<name>_FAILED_pagecount.pdf` alongside source.
3. **Check 2 — B5 Gate (`verify_pages.py`):** Every page must contain ≥ `--min-chars` characters (Default 50, via `pdftotext -raw`). A document-wide character average (as checked by standard quality gate) can mask a single textless page inside an otherwise healthy large document — which corrupted fourteen `raw/` files on 2026-07-06 (see `BUGREPORT-2026-07-06-split-merge.md`). Mismatch → original remains unchanged, result saved as `<name>_FAILED_pages.pdf`, affected pages reported individually.
4. Only if both checks pass: the result replaces the source in one rename. It is copied to a hidden `.<name>.pdf.XXXXXX` file beside the source (a copy of the source first, so mode and attributes carry over) and renamed over it with `mv`, so the source is never a partial file. If the source no longer matches the copy OCR started from (it changed while OCR ran), it is left alone and the result goes to `<name>_FAILED_changed.pdf`. A symlinked source is resolved: the file it points to is replaced. A read-only or locked source (`chmod a-w`, Finder's *Locked*) is refused before OCR; one that becomes read-only during OCR is left alone and the result goes to `<name>_FAILED_readonly.pdf`.

`--scan-as-pattern` runs `scan_as_pattern.py` on the result after both checks pass and before it is published (#284). It repaints every image the page content draws directly as a one-tile pattern fill whose matrix is the transformation in effect at the image, so the pixels stay and the page no longer draws an image object; images inside Form XObjects and stencil masks (`/ImageMask`) stay, and a page that draws no image directly gets a ⚠️ line. PdfCraft selects the full-page scan on a click beside the text, but it does not pick patterns. Afterwards tools that look for images (`pdfimages`, image export, compression) no longer find the scan. A failed repaint is a failed run: the source stays unchanged (the legacy mode keeps `<name>_FAILED_pattern.pdf`). A second run on the result is refused when every page has text; only a page exempted with `--allow-pages` that still has none lets it start. OCRmyPDF then finds no image on that page to take its resolution from; that case is untested.

`--allow-pages "1,5-7"` exempts known cover or diagram pages lacking body text from Check 2. Without `pikepdf` available (Python dependency of `verify_pages.py`), the script aborts for safety rather than silently skipping B5 validation.

### Plugin mode: `--in-place`

The interface the Obsidian plugin uses (#180): the default mode without its artifacts. The same checks and the same atomic replacement run, but failed checks, failed OCR, a source changed or made read-only during OCR, and cancellation (`SIGTERM` to the process group) write nothing: no `_FAILED_` file, no hidden temporary copy, the source byte-identical. Without `pikepdf` the script fails before OCR. `--in-place` and `--output` exclude each other.

Both in-place modes refuse a folder that is not writable before OCR, and print a `❌` line when creating, writing or renaming the hidden copy fails.

`--keep-original FILE` (with `--in-place` only) keeps the replaced file at FILE: a hard link made just before the rename, or a copy where hard links fail. FILE's folder must exist and FILE must not; both are checked before OCR. When nothing is replaced, FILE is not left behind, except after `SIGKILL` during that copy, which can leave a partial FILE. The plugin passes a fresh folder under `.ocr-originals/` and moves the file to the trash afterwards. A change to the source in the milliseconds between the final comparison and the rename is still lost. `SIGKILL` between the hidden copy and the rename can leave a hidden `.<name>.pdf.XXXXXX` file.

### Source-preserving mode: `--output FILE`

For shell callers who want to keep the original. The same checks run, but the source is never written:

- `FILE` is resolved (symlinked folders included) before any processing. The script refuses a destination that is the source under any spelling, that already exists (file, folder or dangling symlink), or whose folder is missing.
- Failed checks, failed OCR and cancellation (`SIGTERM` to the process group) write nothing: no destination, no `_FAILED_` file, no hidden temporary copy. Without `pikepdf` the script fails before OCR.
- Publication never overwrites. The result is copied to a hidden `.<FILE>.XXXXXX` file in the destination folder and hard-linked (`ln`) to `FILE`; `ln` fails if `FILE` appeared while OCR was running. Afterwards the script confirms the link really is `FILE`, because BSD `ln` puts the link *inside* a folder that appeared under that name.
- Hard links were verified inside iCloud Drive vaults (`~/Documents` and the Obsidian iCloud container). There is no `mv` fallback: on a filesystem without hard links, publication fails cleanly instead of accepting a check-then-rename race. macOS `mv -n` also exits 0 when it refuses to overwrite, so it cannot report that race.
- `SIGKILL` cannot be trapped. If it lands between the hidden copy and its removal, a hidden `.<FILE>.XXXXXX` file can remain; it never carries the `.pdf` suffix. Cancel with `SIGTERM` to the process group first.

The plugin runs `--output <copy> --text-only` when its setting Save result asks for a copy. `--text-only` is still accepted and changes nothing: every run adds a text layer only (#276).

### Engine check: `--check-engine`

Resolves the engine exactly as a run would and exits without reading or writing a file: `0` when a run would start on that engine here (prints `🧠 Engine: …`), `4` (`check-failed`) with the reason on stderr otherwise. The plugin runs `reprocess-raw --check-engine --engine paddle --paddle-mode fast` before it offers PaddleOCR (contract: `stage1.checkEngine` in `contracts/cli-contract.json`). It also fails when a tool a run needs is missing: `ocrmypdf`, `qpdf`, `gs`, `pdftotext`, and `tesseract`, which OCRmyPDF 17.8 needs with every engine plugin (a run checks the same tools before it starts), or `pikepdf`, which the B5 gate of `--in-place` and `--output` needs (#217). For PaddleOCR the check covers what a run needs before its first page: the plugin loads, and `ocrmypdf --plugin ocrmypdf_paddle --paddle-check <mode>` reports the pinned runtime, the model files and (fast mode) Apple Vision ready.

### Version: `--version`

Prints `reprocess-raw <version> (contract <n>, commit <sha>)` and exits `0` without reading anything else: the version from `plugin/manifest.json` of the same checkout, the CLI contract version and the short commit (`unknown` outside a git checkout). The plugin compares it at startup (#225, `stage1.version`). `reprocess-raw` always sources the `pdf-lib.sh` and runs the `verify_pages.py` next to it, so one checkout never mixes with another.

### `verify_pages.py`

```bash
verify_pages.py <pdf> [--min-chars N] [--allow-pages LIST]
```

Underlying verification tool, executable independently: extracts every page via `pdftotext -raw`, reports pages falling below threshold (excluding `--allow-pages`) to stderr, and exits code 1 on violations.
