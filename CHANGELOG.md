# Changelog

All notable changes to the Obsidian plugin "OCR Text Layer" and the Stage-1
CLIs it runs. Versions are git tags without a `v` prefix; the GitHub release
of each tag carries `main.js`, `manifest.json`, `styles.css` and a zip of the
plugin folder.

## 0.5.0 (preview)

First release. A preview for testing; 0.9.0 is the release candidate for the
small circle, 1.0.0 follows its feedback (tracking issue #234).

### Plugin

- New name and id: **OCR Text Layer** (`ocr-text-layer`), formerly OCR Preview
  (`ocr-preview`). `setup.sh` / `plugin/install-plugin.sh --enable` disables
  the old ids. Hotkeys bound to the old commands must be set again.
- One action, **Add OCR text layer** (file menu of a PDF; command palette:
  **Add text layer to PDF**): writes an invisible, searchable text
  layer into the PDF in place. The replaced original goes to the system trash (or the vault's `.trash`);
  a PDF whose pages all have text already is refused.
- Setting **Save result**: replace the original (default), or write a copy
  `<name>-ocr.pdf` next to it or into a copy folder (folder suggestions while
  typing); an existing file is never overwritten. A ribbon button (and the
  command **Switch between replacing the PDF and making a copy**) toggles
  replace and copy. Copies run `reprocess-raw --output <copy> --text-only`.

### CLI

- `reprocess-raw --text-only` now needs `--output` or `--in-place`; with
  `--output` it applies the in-place safeguards (text layer only, page-
  rewriting flags refused, a PDF whose pages all have text refused).
- Settings: the OCR engine, and an installation check that names a missing
  CLI and how to install it.

### Removed

- Stage 2 (`pdf2md`, PDF → Markdown) and the review view are archived at the
  git tag `pdf2md-archiv`.

### Requirements

- macOS 13 or later on Apple Silicon, Obsidian desktop 1.11 or later.
- The Stage-1 CLIs, installed by `./setup.sh` from a checkout of the same tag
  (see README).
