# Changelog

All notable changes to the Obsidian plugin "OCR Text Layer" and the Stage-1
CLIs it runs. Versions are git tags without a `v` prefix; the GitHub release
of each tag carries `main.js`, `manifest.json`, `styles.css` and a zip of the
plugin folder.

## Unreleased

### Added

- `setup.sh` runs on Linux (apt or dnf): system packages under their distro
  names, `uv` through its official installer after asking, and the Stage-1
  venv from `requirements/ocrmypdf-linux.lock` (the macOS versions without
  Apple Vision). OCR runs on Tesseract there for now, until PaddleOCR
  accurate is measured on real pages; `SETUP_PADDLE=1` installs it to measure.
  Windows still stops with a message.

### Removed

- The column split: `--split-columns`, `--split-columns-all`, `--keep-split`
  and the automatic split retry of the quality gate. It was measured worse
  than unsplit OCR (`bench/ERGEBNIS.md`, Nachtrag 26), and the plugin never
  used it. The fallback chains are now Apple Vision → Tesseract and
  Tesseract → Apple Vision. The B5 gate moved from `column_tools.py
  verify-pages` to `verify_pages.py` (#270).
- The shell-only Stage-1 commands `pdf-auto`, `pdf-workflow` and
  `pdf-combine`, the Claude skill (`skill/`) and its vault docs. `reprocess-raw`
  is the one command left; it OCRs the file itself and always adds a text
  layer only. Gone with them: `--force-ocr`, `--dpi`, `--fast`, `--cleanup`,
  `--min-average-chars` (the floor is 1), the MediaBox fix, downscaling,
  rotation and deskew. `--text-only` is still accepted and changes nothing.
  Without `--in-place` or `--output`, too, a PDF whose pages all have text
  is now refused, since there is nothing to add.
  `install.sh` removes the old `~/bin` links (#276).

### Fixed

- `install-paddle.sh` installs PaddleOCR again on a Stage-1 venv built from
  the lockfile: the plugin's `[fast]` extra accepted only
  `pyobjc-framework-Vision` below 13, the lock pins 13.1, so `setup.sh` ended
  with "PaddleOCR not ready". A test now checks the plugin's ranges against
  the lock (#278).
- The Stage-1 CLIs no longer abort on Linux before OCR: the RAM-based jobs
  default reads `/proc/meminfo` where `sysctl hw.memsize` does not exist.

## 0.9.0 (release candidate)

The release candidate for the small circle: test it in a fresh macOS user
account, report what breaks; 1.0.0 follows that feedback (tracking issue
#234). Includes everything listed under 0.5.0, which was never published as
a GitHub release.

### Changed

- `setup.sh` stops on Intel Macs, macOS before 13 and Linux, asks before it
  installs Homebrew, warns when `VAULT_ROOT` points to no vault, and writes the
  PATH line only for zsh (prints it for bash and fish) (#228).
- **PaddleOCR defaults to fast mode** (`--paddle-mode fast`: Apple Vision
  reads, PP-OCRv5 re-reads citation lines) in the CLIs and in
  `ocrmypdf_paddle`; `--paddle-mode accurate` stays available (#224). The
  plugin already ran fast mode.
- `reprocess-raw` always runs the `pdf-combine.sh` next to it, never
  `~/bin/pdf-combine` from another checkout (#225).

### Added

- `npm run lint` fails on any warning (#226). CI runs with read-only
  permissions, cancels a superseded run, and checks the shellcheck download
  against its checksum (#229).
- README: the engine table names `auto`/PaddleOCR, and a list of known limits
  (#230).
- The Stage-1 venv is installed from `requirements/ocrmypdf.lock` (hashes,
  no upgrades), so a rerun of `setup.sh` installs exactly what the checkout
  pins; a test keeps every other OCRmyPDF pin equal to the lock (#227).
- `uninstall.sh` removes what `setup.sh` installed and lists the Homebrew
  packages it leaves (#228).
- `reprocess-raw --version` prints the version, the CLI contract version and
  the commit. At startup the plugin compares it with its own version and
  names `./setup.sh` when they differ (#225).
- `ocrmypdf_paddle` carries the same version as the plugin.
- Plugin setting **Save result**: replace the original (default), or write a
  copy `<name>-ocr.pdf` next to it or into a copy folder (folder suggestions
  while typing); an existing file is never overwritten. A ribbon button (and
  the command **Switch between replacing the PDF and making a copy**) toggles
  replace and copy. Copies run `reprocess-raw --output <copy> --text-only`
  (#263).
- `reprocess-raw --output … --text-only` applies the in-place safeguards
  (text layer only, page-rewriting flags refused, a PDF whose pages all have
  text refused); `--text-only` alone is a usage error (#263).

## 0.5.0 (preview, not published)

First version number after the split; tagged in the code only.

### Plugin

- New name and id: **OCR Text Layer** (`ocr-text-layer`), formerly OCR Preview
  (`ocr-preview`). `setup.sh` / `plugin/install-plugin.sh --enable` disables
  the old ids. Hotkeys bound to the old commands must be set again.
- One action, **Add OCR text layer** (file menu of a PDF; command palette:
  **Add text layer to PDF**): writes an invisible, searchable text
  layer into the PDF in place. The replaced original goes to the system trash (or the vault's `.trash`);
  a PDF whose pages all have text already is refused.
- Settings: the OCR engine, and an installation check that names a missing
  CLI and how to install it.

### Removed

- Stage 2 (`pdf2md`, PDF → Markdown) and the review view are archived at the
  git tag `pdf2md-archiv`.

### Requirements

- macOS 13 or later on Apple Silicon, Obsidian desktop 1.11 or later.
- The Stage-1 CLIs, installed by `./setup.sh` from a checkout of the same tag
  (see README).
