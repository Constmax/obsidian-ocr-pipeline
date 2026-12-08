#!/usr/bin/env bash
# Component of setup.sh: symlinks the Stage 1 CLI (reprocess-raw) to ~/bin and checks
# dependencies. Does not install anything by itself — use ./setup.sh
# in repo root for full setup.
# Idempotent — running multiple times is harmless.

set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${BIN_DIR:-$HOME/bin}"

mkdir -p "$BIN_DIR"

echo "== Symlinks to $BIN_DIR"
name=reprocess-raw
src="$REPO/bin/$name.sh"
dst="$BIN_DIR/$name"
[ -f "$src" ] || { echo "   !! missing: $src"; exit 1; }
chmod +x "$src"
if [ -L "$dst" ] && [ "$(readlink "$dst")" = "$src" ]; then
    echo "   already linked: $name"
else
    [ -e "$dst" ] && echo "   replacing existing: $dst"
    ln -sf "$src" "$dst"
    echo "   linked:           $name"
fi

# Links this repository once set that now point at a missing file: Stage 2
# (pdf2md, archived at the git tag pdf2md-archiv) and the shell-only Stage-1
# commands removed in #276.
for name in pdf2md pdf-auto pdf-combine pdf-workflow; do
    case "$name" in pdf2md) old="$REPO/bin/pdf2md" ;; *) old="$REPO/bin/$name.sh" ;; esac
    if [ -L "$BIN_DIR/$name" ] && [ "$(readlink "$BIN_DIR/$name")" = "$old" ]; then
        rm -f "$BIN_DIR/$name"
        echo "   removed:          $name (no longer part of this repository)"
    fi
done

echo
echo "== Dependencies"
MISSING=()
for cmd in ocrmypdf qpdf gs tesseract pdfinfo pdftotext; do
    if command -v "$cmd" >/dev/null 2>&1; then
        echo "   ok      $cmd"
    else
        echo "   MISSING $cmd"
        MISSING+=("$cmd")
    fi
done

echo
echo "== Engines"
if [ "$(uname -s)" != Darwin ]; then
    echo "   n/a     Apple Vision Plugin (macOS only; Tesseract reads on Linux for now)"
elif ocrmypdf --plugin ocrmypdf_appleocr --help >/dev/null 2>&1; then
    echo "   ok      Apple Vision Plugin"
else
    echo "   missing Apple Vision Plugin (\${VENV_ROOT:-~/.venvs}/ocrmypdf/bin/pip install ocrmypdf-appleocr==0.3.4)"
fi
if tesseract --list-langs 2>/dev/null | grep -qx deu; then
    echo "   ok      Tesseract language package 'deu'"
else
    echo "   MISSING Tesseract language package 'deu' (macOS: brew install tesseract-lang; Linux: tesseract-ocr-deu or tesseract-langpack-deu)"
fi

echo
echo "== Python (for verify_pages.py, the B5 gate)"
for candidate in "${VENV_ROOT:-$HOME/.venvs}/ocrmypdf/bin/python3" python3; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c "import pikepdf" 2>/dev/null; then
        echo "   ok      pikepdf in $candidate"
        PIKEPDF_OK=1
        break
    fi
done
[ "${PIKEPDF_OK:-0}" = 1 ] || echo "   MISSING pikepdf (pip install pikepdf) — reprocess-raw needs it"

if [ ${#MISSING[@]} -gt 0 ]; then
    echo
    echo "Missing core tools: ${MISSING[*]}"
    echo "  run ./setup.sh in repo root once (brew packages + ocrmypdf-venv)"
    exit 1
fi

case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) echo; echo "Note: $BIN_DIR is not in PATH."
       echo "  echo 'export PATH=\"\$HOME/bin:\$PATH\"' >> ~/.zshrc && source ~/.zshrc" ;;
esac

echo
echo "Done. The plugin is configured via ./setup.sh in repo root."

