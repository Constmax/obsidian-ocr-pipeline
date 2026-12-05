# Scripts — Complete Flag Reference

## Common Flags

All three scripts share these flags:

| Flag | Default | Meaning |
|---|---|---|
| `--engine auto\|apple\|tesseract\|paddle` | `auto` | OCR engine selection |
| `--paddle-mode accurate\|fast` | `fast` | PaddleOCR mode; only with `--engine paddle` |
| `--dpi N` | `300` | Pre-OCR downscaling (0 = disabled) |
| `--jobs N` | by RAM (1–4) | Parallel OCR workers |
| `--split-columns` | off | Automatically detect two-column pages, split, then re-merge back into original page layout (ignored with `--engine paddle`) |
| `--split-columns-all` | off | Same as `--split-columns`, but without detection — splits every page |
| `--keep-split` | off | Suppress re-merge (output remains split into half-pages) |
| `--no-quality-gate` | off | Disable automated quality check + auto-retry |
| `--min-average-chars N` | `200` | The quality gate's floor for characters per page on average. `reprocess-raw` passes `1`: its B5 gate checks every page (#218) |
| `--text-only` | off | Add only a text layer, keep the pages: no MediaBox fix, downscaling, rotation, deskew, unpaper, optimization (`--optimize 0`) or column-split retry. Set by `reprocess-raw --in-place` (#180); not meant to be combined with the split or `--dpi` flags |

These flags are parsed and validated in one place (`parse_common_option` in
`pdf-lib.sh`), so all three scripts apply the same rules: a missing or invalid
value (`--jobs 0`, `--dpi abc`) and any unknown option stop the script with a
usage error before any processing. A value you pass explicitly is kept as
given, even when it equals the default: `--jobs 2` is never replaced by RAM
detection, and `--dpi`/`--jobs` win over the `--fast` presets.

### Engine Selection

- `auto`: Uses PaddleOCR in fast mode when its `--paddle-check fast` passes, otherwise Apple Vision if `ocrmypdf-appleocr` is installed, otherwise Tesseract (#198). An installed but unready PaddleOCR is passed over with its reason on stderr. With `--split-columns` or `--split-columns-all`, `auto` skips PaddleOCR, because PaddleOCR reads whole pages and would ignore the split
- `apple`: Forces Apple Vision (fails with error if plugin is missing). Every Apple Vision run also loads `bin/appleocr_no_boxes.py`, which keeps the red line boxes `ocrmypdf-appleocr` strokes under the scan out of the text layer (#209)
- `tesseract`: Forces Tesseract (automatically applies `--tesseract-pagesegmode 1` for column detection and `--clean` when `unpaper` is available)
- `paddle`: PaddleOCR PP-OCRv5 through the `ocrmypdf_paddle` plugin (fails with an error before any OCR if the plugin does not load or `--paddle-check` finds its runtime, models or, in fast mode, Apple Vision not ready; an `ocrmypdf_paddle` from before that option is reported as too old). The Stage-1 benchmark (#71) retained it in fast mode, which the plugin offers and `auto` prefers. Runs one OCR job whatever `--jobs` says (`--jobs` still applies to a fallback engine). `--paddle-mode fast` lets Apple Vision read the lines and PP-OCRv5 re-read only citation lines (macOS 13+, see [paddle-textlayer.md](paddle-textlayer.md)). `setup.sh` installs the plugin into the Stage-1 venv through `install-paddle.sh` ([installation.md](installation.md#paddleocr-install-paddlesh)).

`resolve_engine` in `pdf-lib.sh` turns the requested engine into one resolved value (`apple`, `tesseract` or `paddle`); the OCR arguments and the fallbacks below are derived from that value alone.

Every OCRmyPDF call writes plain PDF (`--output-type pdf`), not OCRmyPDF's default PDF/A. The PDF/A conversion runs Ghostscript over the whole file: it dropped every annotation (highlights included) and split an existing text layer into one font per glyph, which pdf.js renders measurably slower (#210). The Ghostscript steps before OCR (`fix_mediabox` for pixel-sized pages, `gs_downscale` unless `--dpi 0`) still rewrite the file; they keep an existing text layer's fonts and the highlights, but drop an annotation Ghostscript cannot parse, such as one with a broken appearance stream. The column split carries page content only, so split pages lose their annotations. `--text-only` (the plugin's in-place mode) runs none of these steps.
With `--rotate-pages` or `--deskew` (every run except `--text-only` and the column-split retry), every engine also loads `bin/fast_deskew.py`, which halves what the two flags cost (#206). The engine still decides every angle. The plugin draws the upright page while OSD runs on the preview, and measures the skew on that preview at the same time. It leaves a page skewed less than 0.5° as it is, and writes a deskewed page whose visible image becomes a JPEG with faster PNG compression (same pixels). After a 90° or 270° turn, the page is drawn and measured again, as before.

### DPI Tuning

- `300`: Sweet spot for OCR — Tesseract's optimal resolution, required for fine legal print in Hemmer scripts (Default)
- `200`: Reduced memory usage, slight quality loss on fine print (--fast Default)
- `150`: Absolute minimum — fallback for OOM crashes with `--jobs 1`
- `0`: Downscaling completely disabled

`--dpi` is an exact upper limit (#201): colour and grayscale images above it are resampled to it, not only those above Ghostscript's default 1.5× threshold (a 400-DPI scan used to pass untouched at `--dpi 300`). Resampled images are re-encoded as JPEG at `JPEG_QFACTOR` (`pdf-lib.sh`, 1.6: on a 400-DPI scan 32 % smaller than Ghostscript's default quality at equal Tesseract confidence). JPEG images at or below the limit pass through unchanged; other images at or below it (Flate/PNG scans) are re-encoded by Ghostscript as before, now at the same quality. Bitonal (1-bit) images stay bitonal and are only resampled by whole factors (600 → 300, not 400 → 300). The plugin never passes `--dpi`: its in-place runs skip downscaling (#180).

`--force-ocr` on a page that already has text undoes the limit: OCRmyPDF rasterizes such pages at 400 DPI. The plugin never passes `--force-ocr`.

Downscaling defaults to **Bicubic** resampling (`/Bicubic`) instead of Ghostscript's default `/Subsample` to preserve text edge sharpness.

### Jobs Tuning

- `auto` (without `--jobs`): Automatically determined via `detect_safe_jobs()` (RAM from `sysctl hw.memsize` on macOS, `/proc/meminfo` on Linux): ≤ 8 GB RAM → 1 job, ≤ 16 GB → 2 jobs, > 16 GB → 4 jobs. Overridable with `--jobs N`.
- `2`: Safe on Apple Silicon with ≥ 16 GB RAM
- `1`: Single-threaded, enforced on 8 GB Macs (M1 Air, etc.)
- `4-8`: High-end machines with abundant RAM only

## pdf-auto

```bash
pdf-auto <folder> [--output-dir <dir>] [--engine ...] [--dpi N] [--jobs N] \
                  [--cleanup] [--fast] \
                  [--split-columns] [--split-columns-all] [--keep-split] \
                  [--no-quality-gate]
```

### Specific Flags

- `--output-dir <dir>`: Custom output path (Default: `<folder>/_processed/`)
- `--cleanup`: Move originals to `<folder>/_archive/` after success (empties input folder, improving repeatability)
- `--fast`: Presets for large batch jobs (an explicit `--dpi`/`--jobs` wins):
  - `--dpi 200` (instead of 300)
  - `--jobs 1` (more stable)
- `--split-columns`: Per-page detection of two-column layouts, splits pages, and re-merges back into original page layout post-OCR — structural solution against column interleaving in Hemmer/Kaiser materials, including mixed documents (see "Column Splitting" below)
- `--split-columns-all`: Forces splitting on every page (bypasses auto-detection) — fallback when layout detection fails
- `--keep-split`: Suppresses re-merge; output remains in (twice as many) half-pages
- `--no-quality-gate`: Skips post-OCR quality verification and automatic engine retry

### Quality Gate

After every OCR run, the pipeline automatically validates:
1. **Characters/page** on average ≥ `--min-average-chars` (default 200; catches total failures). `reprocess-raw`, and with it the plugin, passes `1`: lecture slides, diagrams and mostly blank pages stay under 200 and used to fail after three full OCR passes, while its B5 gate (Check 2 below) checks every page anyway. On that path only a result with less than one character per page on average (in practice: no text) moves to the next engine (#218). Characters are counted as bytes of `pdftotext -raw` output without its page-ending form feeds, so an umlaut counts twice
2. **Garbage score** < 0.40 (catches column mixing, §→88 corruption, unexpected mid-word capitals)
3. **iso ratio** < 0.40 (special check: >40% 1-2 character words = guaranteed column mixing)

Threshold 0.40 instead of 0.30: Tolerates unavoidable OCR artifacts in older Hemmer scans (e.g., "eaglen" for "hemmer") while reliably catching structural failures.

On failure the gate walks a fixed fallback matrix:

| Engine | Then | Then |
|---|---|---|
| Apple Vision | Tesseract | Tesseract with column split |
| Tesseract | Tesseract with column split | Apple Vision (if installed) |
| PaddleOCR | Apple Vision, or Tesseract without it | Tesseract, after Apple Vision (#198) |

The column-split retry needs `pikepdf`, re-merges to the original format and is skipped when `--split-columns` already splits. PaddleOCR never splits: it orders both columns itself, and `--split-columns`/`--split-columns-all` with `--engine paddle` are ignored with a warning, for the fallback engine too (#153; split mode cost words and order in `bench/ERGEBNIS.md`, Nachtrag 26). An engine switch re-runs OCR on the same pre-OCR input with the first attempt's text handling: `--skip-text` unless the run asked for `--force-ocr`, so pages that already carry text are not rasterized (#215). A gate failure caused by a bad existing text layer is therefore not repaired by the fallback; rerun with `--force-ocr` (CLI only: the plugin never passes it). Every switch is printed on stderr with its reason (`🔄 Fallback: PaddleOCR fast → Apple Vision (quality gate failed)`), and the summary names the engine that produced the file (`pdf-auto`: per file, plus a fallback count). If every attempt fails, no file is written, and the run's last `❌` line names why (#217): `❌ Quality gate failed: <metric> — no file written` when an attempt produced a result (the metric of the last one, e.g. `only 0 characters per page (min: 200)`, or `(min: 1)` from `reprocess-raw`), `❌ OCR failed on every attempt — no file written` when every OCR run failed. `pdf-combine`, `pdf-workflow` and `reprocess-raw` add no `❌` line after it.

### Multi-Part File Detection

Regex: `^(.+)[[:space:]]+[Tt]eil[[:space:]]+([0-9]+)\.[Pp][Dd][Ff]$`

- ✅ `Verwaltungsrecht AT Skript Teil 1.pdf`
- ✅ `Strafrecht BT TEIL 12.pdf`
- ❌ `Verwaltungsrecht-Teil-1.pdf` (no spaces)
- ❌ `Part 1 ....pdf` (English)

Parts are merged sorted alphanumerically and numerically.

### Output Naming

- `Foo Teil 1.pdf` + `Foo Teil 2.pdf` → `Foo.pdf` (part suffix stripped)
- `Urteil BGH 2024.pdf` (no part pattern) → `Urteil BGH 2024.pdf`

## pdf-workflow

```bash
pdf-workflow <folder> <output-name> [--engine ...] [--dpi N] [--jobs N] \
             [--split-columns] [--split-columns-all] [--keep-split] [--no-quality-gate]
```

### Supported Inputs

- Images: `.jpg`, `.jpeg`, `.png`, `.tiff`, `.tif` (case-insensitive)
- PDFs: existing PDFs are appended

### Sorting

Natural Sort (`sort -V`):
- `(1).jpeg`, `(2).jpeg`, ..., `(10).jpeg` → correctly sorted
- `seite_01.jpg`, `seite_02.jpg` → correctly sorted
- `img1.jpg`, `img10.jpg`, `img2.jpg` → sorted as 1, 2, 10 via `-V`

### Output Name Handling

- `.pdf` extension is automatically stripped if provided
- Empty output name → error
- Collision with input file: Output is excluded from PDF list (prevents infinite loop during re-runs)

## pdf-combine

```bash
pdf-combine <folder> <output-name> [--force-ocr] [--engine ...] [--dpi N] [--jobs N] \
            [--split-columns] [--split-columns-all] [--keep-split] [--no-quality-gate]
```

### Specific Flags

- `--force-ocr`: Perform OCR even on pages with existing text layer (Default: `--skip-text`)
  - Useful for replacing low-quality existing OCR
  - Discards legacy text layer and generates fresh text layer

### Sorting

Alphanumeric with Natural Sort. Use numerical prefixes for explicit ordering: `01_`, `02_`, ...

## reprocess-raw

```bash
reprocess-raw <raw-pdf-file> [--output FILE [--text-only] | --in-place [--keep-original FILE]] [pdf-combine-options] [--min-chars N] [--allow-pages LIST]
reprocess-raw --check-engine [--engine E] [--paddle-mode M]
reprocess-raw --version
```

Wrapper around `pdf-combine` for the scenario "re-process an existing `raw/` file with the updated pipeline" (e.g. after bug fixes). Workflow:

1. Copies source file to a private temporary directory (`$TMPDIR`, outside the vault) and executes `pdf-combine` with passed options plus `--min-average-chars 1`: Check 2 replaces the quality gate's average, so a slide deck gets its text layer in one OCR pass; the garbage and split checks still run (#218).
2. **Check 1 — Page Count:** Output page count must match original exactly. Mismatch → original remains unchanged, result saved as `<name>_FAILED_pagecount.pdf` alongside source.
3. **Check 2 — B5 Gate (`column_tools.py verify-pages`):** Every page must contain ≥ `--min-chars` characters (Default 50, via `pdftotext -raw`). A document-wide character average (as checked by standard quality gate) can mask a single textless page inside an otherwise healthy large document — which corrupted fourteen `raw/` files on 2026-07-06 (see `BUGREPORT-2026-07-06-split-merge.md`). Mismatch → original remains unchanged, result saved as `<name>_FAILED_pages.pdf`, affected pages reported individually.
4. Only if both checks pass: the result replaces the source in one rename. It is copied to a hidden `.<name>.pdf.XXXXXX` file beside the source (a copy of the source first, so mode and attributes carry over) and renamed over it with `mv`, so the source is never a partial file. If the source no longer matches the copy OCR started from (it changed while OCR ran), it is left alone and the result goes to `<name>_FAILED_changed.pdf`. A symlinked source is resolved: the file it points to is replaced. A read-only or locked source (`chmod a-w`, Finder's *Locked*) is refused before OCR; one that becomes read-only during OCR is left alone and the result goes to `<name>_FAILED_readonly.pdf`.

`--allow-pages "1,5-7"` exempts known cover or diagram pages lacking body text from Check 2. Without `pikepdf` available (Python dependency of `column_tools.py`), the script aborts for safety rather than silently skipping B5 validation.

### Plugin mode: `--in-place`

The interface the Obsidian plugin uses (#180): the default mode without its artifacts. The same checks and the same atomic replacement run, but failed checks, a failing `pdf-combine`, a source changed or made read-only during OCR, and cancellation (`SIGTERM` to the process group) write nothing: no `_FAILED_` file, no hidden temporary copy, the source byte-identical. Without `pikepdf` the script fails before OCR. `--in-place` and `--output` exclude each other.

`--in-place` only adds a text layer: it passes `pdf-combine --text-only`, which skips `fix_mediabox` and `gs_downscale`, leaves out `--rotate-pages`, `--deskew` and unpaper's `--clean`, runs OCRmyPDF with `--optimize 0`, and never retries with a column split. The page images and annotations stay byte for byte, including an annotation Ghostscript would drop (#243). Flags that re-render pages (`--split-columns`, `--split-columns-all`, `--keep-split`, `--force-ocr`, `--dpi`) are usage errors with `--in-place`. A PDF whose every page already has text (`verify-pages --min-chars 1`) is refused before OCR, because `--skip-text` would add nothing. Both in-place modes refuse a folder that is not writable before OCR, and print a `❌` line when creating, writing or renaming the hidden copy fails.

`--keep-original FILE` (with `--in-place` only) keeps the replaced file at FILE: a hard link made just before the rename, or a copy where hard links fail. FILE's folder must exist and FILE must not; both are checked before OCR. When nothing is replaced, FILE is not left behind, except after `SIGKILL` during that copy, which can leave a partial FILE. The plugin passes a fresh folder under `.ocr-originals/` and moves the file to the trash afterwards. A change to the source in the milliseconds between the final comparison and the rename is still lost. `SIGKILL` between the hidden copy and the rename can leave a hidden `.<name>.pdf.XXXXXX` file.

### Source-preserving mode: `--output FILE`

For shell callers who want to keep the original. The same checks run, but the source is never written:

- `FILE` is resolved (symlinked folders included) before any processing. The script refuses a destination that is the source under any spelling, that already exists (file, folder or dangling symlink), or whose folder is missing.
- Existing text is preserved: `--force-ocr` is only passed if the caller adds it.
- Failed checks, a failing `pdf-combine` and cancellation (`SIGTERM` to the process group) write nothing: no destination, no `_FAILED_` file, no hidden temporary copy. Without `pikepdf` the script fails before OCR.
- Publication never overwrites. The result is copied to a hidden `.<FILE>.XXXXXX` file in the destination folder and hard-linked (`ln`) to `FILE`; `ln` fails if `FILE` appeared while OCR was running. Afterwards the script confirms the link really is `FILE`, because BSD `ln` puts the link *inside* a folder that appeared under that name.
- Hard links were verified inside iCloud Drive vaults (`~/Documents` and the Obsidian iCloud container). There is no `mv` fallback: on a filesystem without hard links, publication fails cleanly instead of accepting a check-then-rename race. macOS `mv -n` also exits 0 when it refuses to overwrite, so it cannot report that race.
- `SIGKILL` cannot be trapped. If it lands between the hidden copy and its removal, a hidden `.<FILE>.XXXXXX` file can remain; it never carries the `.pdf` suffix. Cancel with `SIGTERM` to the process group first.

`--text-only` gives `--output` the treatment of `--in-place`: it passes `pdf-combine --text-only`, rejects the flags that re-render pages (`--text-only adds only a text layer: <flag> is not allowed`), and refuses a PDF whose every page already has text before OCR. Without `--output` or `--in-place` it is a usage error (`--text-only needs --output or --in-place`). The plugin runs `--output <copy> --text-only` when its setting Save result asks for a copy.

### Engine check: `--check-engine`

Resolves the engine exactly as a run would and exits without reading or writing a file: `0` when a run would start on that engine here (prints `🧠 Engine: …`), `4` (`check-failed`) with the reason on stderr otherwise. The plugin runs `reprocess-raw --check-engine --engine paddle --paddle-mode fast` before it offers PaddleOCR (contract: `stage1.checkEngine` in `contracts/cli-contract.json`). It also fails when a tool a run needs is missing: `ocrmypdf`, `qpdf`, `gs`, `pdftotext`, and `tesseract`, which OCRmyPDF 17.8 needs with every engine plugin (a run checks the same tools before it starts), or `pikepdf`, which the B5 gate of `--in-place` and `--output` needs (#217). For PaddleOCR the check covers what a run needs before its first page: the plugin loads, and `ocrmypdf --plugin ocrmypdf_paddle --paddle-check <mode>` reports the pinned runtime, the model files and (fast mode) Apple Vision ready.

### Version: `--version`

Prints `reprocess-raw <version> (contract <n>, commit <sha>)` and exits `0` without reading anything else: the version from `plugin/manifest.json` of the same checkout, the CLI contract version and the short commit (`unknown` outside a git checkout). The plugin compares it at startup (#225, `stage1.version`). `reprocess-raw` always runs the `pdf-combine.sh` next to it, never `~/bin/pdf-combine`, so one checkout never mixes with another.

### `column_tools.py verify-pages`

```bash
column_tools.py verify-pages <pdf> [--min-chars N] [--allow-pages LIST]
```

Underlying verification tool, executable independently: extracts every page via `pdftotext -raw`, reports pages falling below threshold (excluding `--allow-pages`) to stderr, and exits code 1 on violations.

## Pre-OCR Pipeline (Automated)

`pdf-auto` (per group), `pdf-combine` and `pdf-workflow` run one shared
sequence, `run_pdf_pipeline` in `pdf-lib.sh`: merge the inputs, the three
steps below, OCR with the quality gate, re-merge the halves, write the
result. The scripts differ only in how they find their inputs and in two OCR
flags (`pdf-combine` passes `--force-ocr` on request and never unpaper's
`--clean`). The output file is written last and only when every step
succeeded; on any failure the script prints a `❌` line and leaves no file at
the output path. Intermediate files never land next to the inputs.

Prior to OCR, every PDF passes through three automated steps without requiring flags:

```
Step 1: MediaBox Fix         Step 2: Downscale          Step 3: Column Split
┌──────────────────┐       ┌─────────────────┐        ┌──────────────────┐
│ Page side >      │  →    │ 300 DPI         │   →    │ (if --split-     │
│ 1263 pts?        │       │ Bicubic         │        │  columns active) │
│ → scale to A4    │       │                 │        │ Left + right     │
│   (595×842 pts)  │       │                 │        │ half-page        │
└──────────────────┘       └─────────────────┘        └──────────────────┘
```

### Step 1: MediaBox Fix

**Problem**: Certain PDFs (typically Hemmer scans) define MediaBox using image pixel dimensions (e.g., 2439×3413 pts @ 72 PPI), setting logical page dimensions to 33.9 × 47.4 inches. Rasterizing at 300 DPI during OCR yields 144 megapixels per page, exceeding available RAM (even on 16 GB systems).

**Solution**: `fix_mediabox()` checks every page and scales only those whose longer side is above 1263 pts (1.5 × A4 height) via Ghostscript `-dPDFFitPage` to standard A4 (595×842 pts); qpdf puts them back between the other pages. Slides (960×540) and landscape A4 keep their size and orientation (#219). At 300 DPI, this consumes only 8.7 megapixels per page, running comfortably on 8 GB RAM systems.

No flag required — executes automatically prior to downscaling.

### Step 2: Pre-OCR Downscaling

Implemented via Ghostscript intermediary stage between MediaBox Fix and OCRmyPDF:

```bash
gs -sDEVICE=pdfwrite \
   -dDownsampleColorImages=true -dColorImageResolution=300 \
   -dColorImageDownsampleType=/Bicubic \
   -dDownsampleGrayImages=true  -dGrayImageResolution=300 \
   -dGrayImageDownsampleType=/Bicubic \
   -dDownsampleMonoImages=true  -dMonoImageResolution=300 \
   -dMonoImageDownsampleType=/Bicubic \
   -dColorImageDownsampleThreshold=1.0 \
   -dGrayImageDownsampleThreshold=1.0 \
   -dMonoImageDownsampleThreshold=1.0 \
   -sOutputFile=downscaled.pdf \
   -c "<< /ColorACSImageDict << /QFactor 1.6 /Blend 1 /HSamples [2 1 1 2] /VSamples [2 1 1 2] >>
         /GrayACSImageDict  << /QFactor 1.6 /Blend 1 /HSamples [2 1 1 2] /VSamples [2 1 1 2] >>
      >> setdistillerparams" \
   -f input.pdf
```

**Rationale**: Phone scans and online tools produce 400-600 DPI files → 300+ megapixels per page → exceeds PIL allocation limits → OOM crash. 300 DPI represents Tesseract's optimal target resolution; Bicubic resampling preserves font edge sharpness superior to Ghostscript default `/Subsample`.

**Note**: Ghostscript may temporarily increase file size if input was previously JPEG-compressed. Final file size post OCR + optimization will be reduced.

## Column Splitting (`--split-columns`)

Enabled via `--split-columns` flag in all three CLI scripts. For two-column layouts (Hemmer course materials, Kaiser exams, law journals), every page **detected as two-column** is split vertically prior to OCR, processed separately, and merged back into a single page matching original dimensions:

```
Original (N pages, mixed)            Per page: Detection → Split (if 2-col) → OCR → Merge
┌──────────┬──────────┐    two-col   ┌──────────┐  ┌──────────┐    ┌──────────┬──────────┐
│   Left   │  Right   │  detected → │   Left   │  │  Right   │ →  │   Left   │  Right   │
│  Column  │  Column  │             │  Column  │  │  Column  │    │  Column  │  Column  │
└──────────┴──────────┘              └──────────┘  └──────────┘    └──────────┴──────────┘

┌────────────────────┐   single-col  ┌────────────────────┐
│ Single-column page │ → detected →  │ Single-column page │ (passed through unchanged)
└────────────────────┘               └────────────────────┘

Output: N pages, original size — guaranteed correct reading order per page
```

Column mixing (alternating lines between left and right columns) becomes structurally impossible for detected two-column pages. Single-column pages (cover sheets, diagrams, single-column court decisions) pass through untouched. Output PDF retains exact page count of original document.

### Detection

Line-based analysis built on `pdftotext -bbox` (when text layer exists, e.g., during internal auto-retry on failed quality gate): word bounding boxes are clustered into visual lines; lines are classified as "left", "right", or "full" (spanning across page midpoint, e.g. headers).

Decision logic matches each left line to its **nearest right line of similar vertical center** (rather than global page min/max edges) and validates line-pair gutter against a plausible width range (3–15% of page width). A page is classified as two-column if a minimum fraction of matched pairs (≥ 30%) exhibits a plausible gutter. This pairwise approach is essential because global edge detection fails on skewed photographed binder pages (skew shifts column gutter diagonally, causing global min/max calculation to yield negative gutter despite genuine two-column layout) — validated on real Hemmer scan material. The pairwise test also filters out sliver false positives (e.g., binder photos catching a sliver of an adjacent page): image artifacts lacking real second columns fail to form consistent plausible line pairs.

**Before initial OCR, no text layer exists** — standard path in primary pipeline execution. In this case, detection rasterizes page image (`pdftoppm`) and scans for a continuous vertical gutter band.

`--split-columns-all` skips layout detection and splits every page (fallback for non-standard layouts).

Implemented via Ghostscript CropBox (split) and pikepdf `add_overlay` (merge); requires no dependencies beyond ocrmypdf venv (`pikepdf`, `PIL`).

`pikepdf` is mandatory for splitting. Without it, `--split-columns` and `--split-columns-all` abort before any processing — a split without its page map cannot be merged back, so there is no fallback that could return half-pages. A split or re-merge that fails at runtime likewise fails the run and writes no file. Workflows without column splitting still run without `pikepdf`; only the automatic column-split retry is skipped.

### Reading Order Post-Merge (`pdftotext -raw`)

Post-split-and-merge text layer geometry is precise (words are positioned accurately), but Poppler default reading order heuristics (`pdftotext` without flags) fail to recognize reconstructed two-column layout, returning line-interleaved text despite correct geometry. Cause: `merge_pdf()` embeds left and right halves via separate `add_overlay` calls; Poppler discards resulting content stream order in default mode in favor of custom spatial block clustering.

**Fix: `pdftotext -raw` instead of default mode.** `-raw` follows content stream emission order instead of Poppler's reconstructed reading order — guaranteed correct because `merge_pdf()` writes left half first, then right half. Verified: yields complete left column followed by complete right column on two-column pages, working identically on single-column pages. Skill uses `-raw` internally across all quality gates (`quality_check` in `pdf-lib.sh`, `verify_ocr_split` in `column_tools.py`); apply `-raw` flag when processing these PDFs in downstream tools or scripts.

## Memory Profile

With automated MediaBox Fix, large scans remain RAM-safe:

| Scenario | Pixels/Page | RAM Requirement |
|---|---|---|
| A4 Page @ 300 DPI (post MediaBox Fix) | 8.7 MP | ~150 MB/page |
| Hemmer Two-Column Half-Page @ 300 DPI | 4.3 MP | ~80 MB/half |
| Unfixed Original (72 PPI MediaBox) @ 300 DPI | 144 MP | **OOM** (>8 GB) |
| 50 A4 Pages, jobs 1 (8 GB Mac) | 8.7 MP each | ~500 MB peak |

`detect_safe_jobs()` detects system memory and sets `--jobs` to 1 on 8 GB Macs. Overridable via `--jobs N`.

`ocrmypdf --max-image-mpixels` is configured to 400 MP in `build_ocr_args` (accommodates edge cases lacking MediaBox Fix) passed as CLI argument rather than environment variable (as ocrmypdf ignores `PILLOW_MAX_IMAGE_PIXELS`).

