#!/usr/bin/env bash
# One-time setup for a new laptop: installs everything required by the
# obsidian-ocr-pipeline (Stage 1 + plugin) on macOS (Apple Silicon) or Linux
# (apt or dnf). Windows is not supported: the plugin runs the bash CLIs in bin/.
# Idempotent — running multiple times is harmless (even after git pull).
#
# Usage:  VAULT_ROOT=<vault> ./setup.sh   (checkout outside the vault, #228)
# Without VAULT_ROOT the repo's parent is taken as the vault (older layout:
# repo inside the vault). SETUP_YES=1 installs Homebrew (macOS) or uv (Linux)
# without asking.
# Undo: ./uninstall.sh

set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VAULT_ROOT_SET="${VAULT_ROOT:+1}"
VAULT_ROOT="${VAULT_ROOT:-$(dirname "$REPO")}"
# venv convention: all pipeline venvs live under $VENV_ROOT (Default
# ~/.venvs). This is the single canonical location — bin/pdf-lib.sh
# and bin/reprocess-raw.sh derive candidate paths from it.
# Overridable: VENV_ROOT=<path> ./setup.sh
export VENV_ROOT="${VENV_ROOT:-$HOME/.venvs}"
export PATH="$HOME/bin:$PATH"

# Fast mode reads lines with Apple Vision (macOS only); Linux gets the
# accurate mode, which the plugin does not use yet (docs/installation.md).
RELOAD_KEY="Ctrl+R"; PADDLE_MODE=accurate
if [ "$(uname -s)" = Darwin ]; then RELOAD_KEY="Cmd+R"; PADDLE_MODE=fast; fi

say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
ok()   { printf '   ok      %s\n' "$*"; }
warn() { printf '\033[33m   ⚠ %s\033[0m\n' "$*"; }

confirm() { # $1 = question; SETUP_YES=1 answers yes
    [ "${SETUP_YES:-0}" = 1 ] && return 0
    printf '   %s [y/N] ' "$1"
    local answer
    read -r answer || answer=""
    case "$answer" in y|Y|yes) return 0 ;; *) return 1 ;; esac
}

# ─────────────────────────────────────────────────────── ① Preflight
say "Preflight"
OS="$(uname -s)"
case "$OS" in
    Darwin|Linux) ;;
    MINGW*|MSYS*|CYGWIN*)
        echo "!! Windows is not supported yet: the plugin runs the bash CLIs in bin/, which Windows cannot start."
        echo "   Use macOS or Linux (docs/installation.md)."; exit 1 ;;
    *) echo "!! Only macOS (Apple Silicon) and Linux are supported (this system: $OS)"; exit 1 ;;
esac

if [ "$OS" = Linux ]; then
    # Linux has no Apple Vision: Stage 1 reads with Tesseract for now, as a
    # stopgap until PaddleOCR accurate is measured on real pages
    # (docs/installation.md, Linux).
    if command -v apt-get >/dev/null 2>&1; then
        PKG=apt
    elif command -v dnf >/dev/null 2>&1; then
        PKG=dnf
    else
        echo "!! Linux without apt-get or dnf: install these packages yourself, then re-run with SETUP_SKIP_PACKAGES=1:"
        echo "   qpdf ghostscript img2pdf tesseract (+ German language data) poppler pngquant unpaper curl"
        [ "${SETUP_SKIP_PACKAGES:-0}" = 1 ] || exit 1
        PKG=none
    fi
    DISTRO="$(sed -n 's/^PRETTY_NAME="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' /etc/os-release 2>/dev/null || true)"
    ok "Linux (${DISTRO:-unknown distribution}, packages via $PKG)"
    warn "no Apple Vision on Linux: OCR runs on Tesseract for now (weaker on citations), see docs/installation.md"
    SUDO=""
    [ "$(id -u)" = 0 ] || SUDO=sudo
else # macOS, unindented: the block predates Linux support
# hw.optional.arm64 is 1 on Apple Silicon even when this shell runs under
# Rosetta, where uname -m says x86_64.
if [ "$(sysctl -in hw.optional.arm64 2>/dev/null)" != 1 ]; then
    echo "!! Only Apple Silicon is supported: Apple Vision and the Paddle fast mode need it (this Mac: $(uname -m))"; exit 1
fi
if [ "$(uname -m)" = arm64 ]; then
    ok "Apple Silicon"
else
    warn "Apple Silicon, but this shell runs under Rosetta ($(uname -m)): rerun from a native Terminal"
fi
MACOS="$(sw_vers -productVersion 2>/dev/null || echo 0)"
if [ "${MACOS%%.*}" -lt 13 ] 2>/dev/null; then
    echo "!! macOS 13 or later is required (this Mac: $MACOS)"; exit 1
fi
ok "macOS $MACOS"

if xcode-select -p >/dev/null 2>&1; then
    ok "Xcode Command Line Tools"
else
    echo "   Xcode CLT missing. Please run and confirm the macOS dialog:"
    echo "      xcode-select --install"
    echo "   Then re-run ./setup.sh."
    exit 1
fi

if command -v brew >/dev/null 2>&1; then
    ok "Homebrew ($(brew --version | head -1))"
else
    echo "   Homebrew missing. setup.sh would install it with the official installer"
    echo "   (https://brew.sh, script from the Homebrew/install HEAD branch)."
    if ! confirm "Install Homebrew now?"; then
        echo "   Install Homebrew yourself (https://brew.sh), then re-run ./setup.sh."; exit 1
    fi
    echo "   Installing Homebrew ..."
    NONINTERACTIVE=1 /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    case "$(uname -m)" in
        arm64) eval "$(/opt/homebrew/bin/brew shellenv)" ;;
        *)     eval "$(/usr/local/bin/brew shellenv)" ;;
    esac
fi
command -v brew >/dev/null 2>&1 || { echo "!! brew not available"; exit 1; }
# The non-interactive Homebrew installer does not write to ~/.zprofile — the
# eval above only takes effect in the current process. Otherwise new terminals
# will lack gs, tesseract, qpdf, pdfinfo, and verification in ⑧ would only see
# them because it runs in the process with eval-PATH.
if grep -q 'brew shellenv' "$HOME/.zprofile" 2>/dev/null; then
    ok "brew shellenv already in ~/.zprofile"
else
    # shellcheck disable=SC2016 # $(...) should stay literal shell command in ~/.zprofile
    printf '\n# obsidian-ocr-pipeline\neval "$(%s/bin/brew shellenv)"\n' "$(brew --prefix)" >> "$HOME/.zprofile"
    echo "   brew shellenv added to ~/.zprofile (new terminal required)"
fi
fi # macOS

if [ -z "${VAULT_ROOT_SET:-}" ] && [ ! -d "$VAULT_ROOT/.obsidian" ]; then
    warn "no vault at '$VAULT_ROOT' — pass it: VAULT_ROOT=<vault> ./setup.sh (the plugin step is skipped otherwise)"
fi

# ─────────────────────────────────────────────── ② System packages
if [ "$OS" = Darwin ]; then
    say "System packages (brew bundle)"
    brew bundle --file="$REPO/Brewfile"
    ok "Brewfile packages"
else
    # The Brewfile's packages under their Linux names; jbig2enc is not
    # packaged on Debian/Ubuntu (optional: OCRmyPDF compresses less without it).
    say "System packages ($PKG)"
    case "$PKG" in
        apt)
            $SUDO apt-get update -qq
            $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq qpdf ghostscript img2pdf tesseract-ocr tesseract-ocr-deu \
                poppler-utils pngquant unpaper curl ;;
        dnf)
            $SUDO dnf install -y -q qpdf ghostscript img2pdf tesseract tesseract-langpack-deu \
                poppler-utils pngquant unpaper curl ;;
    esac
    ok "system packages"
    # uv (managed Python 3.12) has no distro package everywhere: the official
    # installer puts it into ~/.local/bin.
    export PATH="$HOME/.local/bin:$PATH"
    if command -v uv >/dev/null 2>&1; then
        ok "uv ($(uv --version))"
    else
        echo "   uv missing. setup.sh would install it with the official installer"
        echo "   (https://docs.astral.sh/uv, script from https://astral.sh/uv/install.sh) into ~/.local/bin."
        if ! confirm "Install uv now?"; then
            echo "   Install uv yourself (https://docs.astral.sh/uv), then re-run ./setup.sh."; exit 1
        fi
        if ! curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh \
            || ! command -v uv >/dev/null 2>&1; then
            echo "!! uv could not be installed (see above): install it yourself (https://docs.astral.sh/uv), then re-run ./setup.sh"
            exit 1
        fi
    fi
fi

# ───────────────────────────────────── ③ Stage-1-venv (ocrmypdf)
say "Stage 1 — ocrmypdf-venv"
# Python 3.12 via uv (python-build-standalone): bundles expat itself, and
# Linux gets the same interpreter as macOS whatever the distro ships.
# Homebrew Python bottles have broken pyexpat on macOS
# (Symbol not found: _XML_SetAllocTrackerActivationThreshold).
uv python install 3.12 >/dev/null 2>&1 || true
# sort: fixed order for multiple 3.12 builds (find returns directory order).
# '|| true': if uv dir is missing, find exits with 1 and 'set -e' would abort here,
# instead of reaching the uv fallback below.
PY312="$(find "$HOME/.local/share/uv/python" -path '*/cpython-3.12*/bin/python3.12' 2>/dev/null | sort | head -1 || true)"
[ -n "$PY312" ] || PY312="$(uv python find 3.12 2>/dev/null | head -1 || true)"
[ -n "$PY312" ] || { echo "!! no Python 3.12 found (uv python install 3.12)"; exit 1; }
if ! "$PY312" -c "import pyexpat" >/dev/null 2>&1; then
    echo "!! Python $PY312 has a broken pyexpat (libexpat issue on macOS)."
    echo "   Workaround: uv python uninstall 3.12 && uv python install --force 3.12"
    exit 1
fi

mkvenv() { # $1 = venv path, $2 = Python interpreter
    # An existing venv is only reused if it has pip AND carries the expected
    # Python version: a foreign or old venv (e.g. with Python 3.11 instead of 3.12)
    # would otherwise be silently used and bypass the pyexpat guarantee from step ③.
    local version venv_version
    version="$("$2" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo "?")"
    if [ -d "$1" ]; then
        if [ ! -x "$1/bin/pip" ]; then
            warn "$1 without pip — recreating"
            rm -rf "$1"
        else
            venv_version="$("$1/bin/python" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo "?")"
            if [ "$venv_version" != "$version" ]; then
                warn "$1 with Python $venv_version instead of $version — recreating"
                rm -rf "$1"
            fi
        fi
    fi
    [ -d "$1" ] || uv venv --seed --python "$2" "$1"
}

mkvenv "$VENV_ROOT/ocrmypdf" "$PY312"
# The venv is installed from a lockfile with hashes (#227), never upgraded:
# a rerun after git pull installs exactly what the checkout pins. Why
# ocrmypdf 17.8.0 and ocrmypdf-appleocr 0.3.4: requirements/ocrmypdf.in.
# Linux installs the same versions without Apple Vision (ocrmypdf-linux.lock).
# `uv pip install`, not `sync`: sync would remove what install-paddle.sh adds.
if [ "$OS" = Darwin ]; then LOCK=ocrmypdf.lock; else LOCK=ocrmypdf-linux.lock; fi
uv pip install -q --python "$VENV_ROOT/ocrmypdf/bin/python" --require-hashes \
    -r "$REPO/requirements/$LOCK"
mkdir -p "$HOME/bin"
ln -sfn "$VENV_ROOT/ocrmypdf/bin/ocrmypdf" "$HOME/bin/ocrmypdf"
if [ "$OS" = Darwin ]; then ok "ocrmypdf + Apple Vision plugin"; else ok "ocrmypdf"; fi

# PaddleOCR (retained by #71): into the same venv, but it may only add
# packages, never change the ones above. A failure leaves Apple Vision and
# Tesseract as they are and is reported in ⑧. Skip with SETUP_PADDLE=0.
# Linux skips it unless SETUP_PADDLE=1: the plugin runs PaddleOCR only in fast
# mode, which needs Apple Vision; accurate mode is there to be measured.
PADDLE_OK=0
if [ "$OS" = Linux ]; then PADDLE_DEFAULT=0; else PADDLE_DEFAULT=1; fi
if [ "${SETUP_PADDLE:-$PADDLE_DEFAULT}" = 0 ]; then
    if [ "$OS" = Linux ] && [ -z "${SETUP_PADDLE:-}" ]; then
        ok "PaddleOCR skipped on Linux (SETUP_PADDLE=1 installs accurate mode for measuring)"
    else
        warn "PaddleOCR skipped (SETUP_PADDLE=0)"
    fi
elif bash "$REPO/install-paddle.sh"; then
    PADDLE_OK=1
else
    warn "PaddleOCR not installed — Stage 1 runs with Apple Vision and Tesseract (see above)"
fi

# ─────────────────────────────────────────────── ④ PATH (~/bin)
say "PATH (~/bin)"
# The plugin finds the CLIs in ~/bin without PATH; the PATH line is for
# terminal use. setup.sh writes it only for zsh (the macOS default shell) and
# prints it for other shells (#228).
case "$(basename "${SHELL:-/bin/zsh}")" in
    zsh)
        if grep -q 'HOME/bin' "$HOME/.zshrc" 2>/dev/null; then
            ok "export PATH=\"\$HOME/bin:\$PATH\" already in ~/.zshrc"
        else
            cat >> "$HOME/.zshrc" <<'ZEILEN'

# obsidian-ocr-pipeline
export PATH="$HOME/bin:$PATH"
ZEILEN
            echo "   added to ~/.zshrc (new terminal required; this run already uses it)"
        fi ;;
    bash)
        # Most Linux distributions put ~/bin on PATH from ~/.profile once it exists.
        # shellcheck disable=SC2088 # printed for the user, not expanded
        if [ "$OS" = Linux ]; then BASH_PROFILE='~/.profile'; else BASH_PROFILE='~/.bash_profile'; fi
        # shellcheck disable=SC2016 # the line is printed for the user to copy
        warn "your shell is bash: if a new terminal lacks ~/bin, add this line to $BASH_PROFILE yourself: "'export PATH="$HOME/bin:$PATH"' ;;
    fish)
        warn "your shell is fish: run once: fish_add_path ~/bin" ;;
    *)
        warn "your shell is ${SHELL:-unknown}: put ~/bin on its PATH yourself" ;;
esac
# Non-default VENV_ROOT must be in terminal profile, otherwise bin/pdf-lib.sh and bin/reprocess-raw.sh will not find the venv in next terminal
# (they would silently fall back to default $HOME/.venvs).
if [ "$VENV_ROOT" != "$HOME/.venvs" ]; then
    if grep -qF "VENV_ROOT=\"$VENV_ROOT\"" "$HOME/.zshrc" 2>/dev/null; then
        ok "export VENV_ROOT=\"$VENV_ROOT\" already in ~/.zshrc"
    else
        printf '\n# obsidian-ocr-pipeline\nexport VENV_ROOT="%s"\n' "$VENV_ROOT" >> "$HOME/.zshrc"
        echo "   VENV_ROOT added to ~/.zshrc (new terminal required; this run already uses it)"
    fi
fi

# ─────────────────────────────── ⑤ Stage-1-Links + Verification
say "Stage 1 — CLI scripts"
# Backup: log existing ~/bin symlinks pointing elsewhere before replacing
# (restore via ln -sfn).
BACKUP="$REPO/.setup-bin-backup-$(date +%Y%m%d-%H%M%S).txt"
FOUND=0
for name in pdf-auto pdf-combine pdf-workflow reprocess-raw; do
    src="$REPO/bin/$name.sh"
    if [ -L "$HOME/bin/$name" ] && [ "$(readlink "$HOME/bin/$name")" != "$src" ]; then
        printf '%s -> %s\n' "$name" "$(readlink "$HOME/bin/$name")" >> "$BACKUP"
        FOUND=1
    fi
done
if [ "$FOUND" = 1 ]; then
    echo "   backed up old symlinks: $BACKUP"
else
    rm -f "$BACKUP"
fi
bash "$REPO/install.sh"

# ─────────────────────────────────────────────── ⑥ Plugin (Stage 3)
say "Stage 3 — Plugin"
if [ -d "$VAULT_ROOT/.obsidian" ]; then
    VAULT_ROOT="$VAULT_ROOT" bash "$REPO/plugin/install-plugin.sh" --enable
    if pgrep -xi obsidian >/dev/null 2>&1; then
        warn "Obsidian is running — reload once ($RELOAD_KEY)"
    fi
else
    warn "'$VAULT_ROOT' has no .obsidian/ — plugin step skipped (Stage 1 installed)"
fi

# ─────────────────────────────────────────────── ⑦ Verification
say "Verification"
FAIL=0
WARN=0
for cmd in pdf-auto pdf-combine pdf-workflow reprocess-raw ocrmypdf qpdf gs img2pdf tesseract pdfinfo pdftotext; do
    if command -v "$cmd" >/dev/null 2>&1; then
        ok "$cmd"
    else
        echo "   MISSING $cmd"
        FAIL=1
    fi
done
if [ "$OS" = Linux ]; then
    ok "Apple Vision: not on Linux (Tesseract reads for now)"
elif ocrmypdf --plugin ocrmypdf_appleocr --help >/dev/null 2>&1; then
    ok "Apple Vision plugin"
else
    warn "Apple Vision plugin not usable"
    WARN=1
fi
if tesseract --list-langs 2>/dev/null | grep -qx deu; then
    ok "Tesseract language package 'deu'"
else
    echo "   MISSING Tesseract 'deu'"
    FAIL=1
fi
if [ "$OS" = Linux ] && [ -z "${SETUP_PADDLE:-}" ]; then
    : # skipped on purpose, see ③
elif [ "$PADDLE_OK" = 1 ] && ocrmypdf --plugin ocrmypdf_paddle --paddle-check "$PADDLE_MODE" >/dev/null 2>&1; then
    ok "PaddleOCR ($PADDLE_MODE mode)"
else
    warn "PaddleOCR not ready (optional; bash $REPO/install-paddle.sh)"
    WARN=1
fi
if [ -d "$VAULT_ROOT/.obsidian" ]; then
    # The plugin id comes from plugin/manifest.json (Issue #104).
    PLUGIN_ID="$(bash "$REPO/plugin/install-plugin.sh" --print-id)"
    if [ -f "$VAULT_ROOT/.obsidian/plugins/$PLUGIN_ID/main.js" ]; then
        ok "Plugin in $VAULT_ROOT/.obsidian/plugins/$PLUGIN_ID/"
    else
        echo "   MISSING plugin files (Stage 3)"
        FAIL=1
    fi
else
    warn "no .obsidian/ — plugin step skipped (Stage 1 installed)"
    WARN=1
fi

echo
if [ "$FAIL" = 1 ]; then
    echo "Done — with errors (see above)."
    exit 1
fi
if [ "$WARN" = 1 ]; then
    echo "Done — with open items (see ⚠)."
else
    echo "Done. Reload Obsidian ($RELOAD_KEY), then everything is ready to use."
fi
echo "Note: open a new terminal window for new shells (PATH changes)."

