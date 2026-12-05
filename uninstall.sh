#!/usr/bin/env bash
# Removes what setup.sh installed (#228): the ~/bin links into this checkout,
# the venvs, the model caches, the shell lines marked "# obsidian-ocr-pipeline"
# in ~/.zshrc, and the plugin with its community-plugins.json entry.
# Homebrew (Linux: the apt/dnf packages and uv) stays, as it may serve other
# tools: the script lists the brew command instead. The checkout itself stays as well.
#
# Usage:  VAULT_ROOT=<vault> ./uninstall.sh [--yes] [--dry-run]
#   --yes      remove without asking
#   --dry-run  list what would be removed, change nothing

set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VAULT_ROOT="${VAULT_ROOT:-$(dirname "$REPO")}"
VENV_ROOT="${VENV_ROOT:-$HOME/.venvs}"
MARKER="# obsidian-ocr-pipeline"
YES=0
DRY_RUN=0

for arg in "$@"; do
    case "$arg" in
        --yes) YES=1 ;;
        --dry-run) DRY_RUN=1 ;;
        -h|--help) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "!! unknown option: $arg"; exit 1 ;;
    esac
done

PLUGIN_ID="$(bash "$REPO/plugin/install-plugin.sh" --print-id)"
# Earlier plugin ids, see plugin/install-plugin.sh.
PLUGIN_IDS=("$PLUGIN_ID" ocr-preview ocr-vorschau)

# ── Collect ──────────────────────────────────────────────────────────────
LINKS=()
for name in pdf-auto pdf-combine pdf-workflow reprocess-raw pdf2md; do
    link="$HOME/bin/$name"
    if [ -L "$link" ]; then
        case "$(readlink "$link")" in
            "$REPO"/*) LINKS+=("$link") ;;
        esac
    fi
done
if [ -L "$HOME/bin/ocrmypdf" ]; then
    case "$(readlink "$HOME/bin/ocrmypdf")" in
        "$VENV_ROOT"/*) LINKS+=("$HOME/bin/ocrmypdf") ;;
    esac
fi

DIRS=()
# A custom OCRMYPDF_PADDLE_MODEL_DIR may be a shared folder: it is only listed.
for dir in "$VENV_ROOT/ocrmypdf" "$VENV_ROOT/mlxocr" "$HOME/.cache/ocrmypdf-paddle" \
           "$HOME/.cache/huggingface/hub/models--mlx-community--PaddleOCR-VL-1.5-4bit"; do
    if [ -e "$dir" ]; then DIRS+=("$dir"); fi
done
if [ -d "$VAULT_ROOT/.obsidian/plugins" ]; then
    for id in "${PLUGIN_IDS[@]}"; do
        if [ -d "$VAULT_ROOT/.obsidian/plugins/$id" ]; then
            DIRS+=("$VAULT_ROOT/.obsidian/plugins/$id")
        fi
    done
fi

SHELL_FILES=()
if grep -qxF "$MARKER" "$HOME/.zshrc" 2>/dev/null; then SHELL_FILES+=("$HOME/.zshrc"); fi

# Only when one of the ids is enabled there.
COMMUNITY="$VAULT_ROOT/.obsidian/community-plugins.json"
if [ ! -f "$COMMUNITY" ] || ! grep -qE "\"($(IFS='|'; echo "${PLUGIN_IDS[*]}"))\"" "$COMMUNITY"; then
    COMMUNITY=""
fi

# ── Show ─────────────────────────────────────────────────────────────────
echo "== uninstall.sh would remove:"
for item in ${LINKS[@]+"${LINKS[@]}"} ${DIRS[@]+"${DIRS[@]}"}; do
    echo "   $item"
done
for file in ${SHELL_FILES[@]+"${SHELL_FILES[@]}"}; do
    echo "   the lines marked '$MARKER' in $file"
done
if [ -n "$COMMUNITY" ]; then echo "   the plugin ids ${PLUGIN_IDS[*]} in $COMMUNITY"; fi
echo
echo "== Stays (remove by hand if nothing else needs it):"
if [ "$(uname -s)" = Darwin ]; then
    brew_packages="$(sed -n 's/^brew "\([^"]*\)".*/\1/p' "$REPO/Brewfile" | tr '\n' ' ')"
    echo "   Homebrew packages: brew uninstall ${brew_packages% }"
    echo "   Homebrew itself and its 'brew shellenv' line in ~/.zprofile"
else
    echo "   the system packages setup.sh installed with apt or dnf (qpdf, ghostscript, img2pdf, tesseract, poppler, pngquant, unpaper)"
    echo "   uv in ~/.local/bin (uv's own uninstall: https://docs.astral.sh/uv)"
fi
echo "   this checkout: $REPO"
if [ -n "${OCRMYPDF_PADDLE_MODEL_DIR:-}" ]; then
    echo "   the PaddleOCR models in OCRMYPDF_PADDLE_MODEL_DIR: $OCRMYPDF_PADDLE_MODEL_DIR"
fi

if [ "$DRY_RUN" = 1 ]; then exit 0; fi
if [ "$YES" != 1 ]; then
    printf '\nRemove the items listed above? [y/N] '
    read -r answer || answer=""
    case "$answer" in
        y|Y|yes) ;;
        *) echo "Nothing removed."; exit 1 ;;
    esac
fi

# ── Remove ───────────────────────────────────────────────────────────────
for item in ${LINKS[@]+"${LINKS[@]}"}; do
    rm -f "$item"
done
for item in ${DIRS[@]+"${DIRS[@]}"}; do
    rm -rf "$item"
done
for file in ${SHELL_FILES[@]+"${SHELL_FILES[@]}"}; do
    # Drop each marker line, the line setup wrote after it, and the blank line
    # setup wrote before it.
    tmp="$(mktemp "$file.XXXXXX")"
    awk -v marker="$MARKER" '
        skip { skip = 0; next }
        $0 == marker { skip = 1; pending = ""; held = 0; next }
        held { print pending; held = 0 }
        $0 == "" { pending = $0; held = 1; next }
        { print }
        END { if (held) print pending }
    ' "$file" > "$tmp"
    cat "$tmp" > "$file"
    rm -f "$tmp"
done
if [ -n "$COMMUNITY" ]; then
    python3 - "$COMMUNITY" "${PLUGIN_IDS[@]}" <<'PY'
import json, sys
path, ids = sys.argv[1], set(sys.argv[2:])
with open(path, encoding="utf-8") as f:
    enabled = json.load(f)
with open(path, "w", encoding="utf-8") as f:
    json.dump([i for i in enabled if i not in ids], f, indent=2)
    f.write("\n")
PY
fi
if [ "$(uname -s)" = Darwin ]; then RELOAD_KEY="Cmd+R"; else RELOAD_KEY="Ctrl+R"; fi
echo "Done. Reload Obsidian ($RELOAD_KEY) and open a new terminal."
