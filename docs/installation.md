# Installation & Troubleshooting

Setup runs via the one-time setup — `./setup.sh` in repo root
(documented in [README.md](../README.md)). This page is the
troubleshooting guide: what to do if setup fails, and what to do
if something fails afterwards.

## Layout, Requirements and Side Effects

- **Layout (#228):** clone a release tag **outside** the vault and run
  `VAULT_ROOT=<vault> ./setup.sh`. Inside the vault, Obsidian indexes the repo
  docs and iCloud syncs the editable install that `~/bin` points to. Without
  `VAULT_ROOT`, setup takes the repo's parent as the vault (older layout) and
  warns when that folder has no `.obsidian/`.
- **Requirements:** macOS 13 or later on Apple Silicon, or Linux with `apt`
  or `dnf`; setup stops on an Intel Mac (checked with
  `sysctl hw.optional.arm64`, so a Rosetta shell on Apple Silicon only warns),
  on older macOS and on Windows (Git Bash, MSYS, Cygwin). Obsidian desktop
  1.11 or later. Windows needs the CLIs in `bin/` ported from bash to Python
  first: the plugin spawns `~/bin/reprocess-raw`, which Windows cannot run.
- **Side effects:** setup installs Homebrew with the official installer from
  the Homebrew/install HEAD branch, after asking (`SETUP_YES=1` skips the
  question); Python 3.12 through `uv` from Homebrew; the venv under
  `$VENV_ROOT`; links in `~/bin`; the plugin in the vault. It appends lines
  marked `# obsidian-ocr-pipeline` to `~/.zprofile` (`brew shellenv`) and, for
  zsh, to `~/.zshrc` (`PATH`); a `VENV_ROOT` other than the default goes to
`~/.zshrc` whatever the shell. For bash
  and fish it prints the PATH line instead of writing it. The plugin finds the
  CLIs in `~/bin` without PATH. On Linux, see the next item.
- **Linux (stopgap):** setup installs `qpdf ghostscript img2pdf tesseract
  (+ German data) poppler pngquant unpaper curl` with `sudo apt-get` or
  `sudo dnf` (`jbig2enc` is not packaged on Debian/Ubuntu; OCRmyPDF only
  compresses less), `uv` with its official installer into `~/.local/bin`
  after asking (`SETUP_YES=1` skips the question), and the venv from
  `requirements/ocrmypdf-linux.lock`. Nothing goes to `~/.zprofile`. Without
  Apple Vision, `auto` resolves to Tesseract, which reads citations far worse
  (`bench/ERGEBNIS.md`); the target engine on Linux is PaddleOCR accurate,
  not yet measured on real pages. PaddleOCR is skipped on Linux unless
  `SETUP_PADDLE=1`: the plugin runs it only in fast mode, which needs Apple
  Vision, so `install-paddle.sh` there checks and smoke-tests accurate mode
  for CLI runs (`--engine paddle --paddle-mode accurate`). With it installed,
  `auto` prints that fast mode is not ready and stays on Tesseract. Another
  distribution: install those packages yourself and run
  `SETUP_SKIP_PACKAGES=1 ./setup.sh`.
- **Custom `VENV_ROOT`:** works in terminals (setup writes it to `~/.zshrc`),
  but Obsidian started from the Dock does not read `~/.zshrc`. The plugin then
  still reaches OCRmyPDF through `~/bin/ocrmypdf`, while the Python lookups in
  `bin/pdf-lib.sh` (pikepdf, PaddleOCR) fall back to `~/.venvs`. For the
  plugin, keep the default `~/.venvs`.
- **Uninstall:** `VAULT_ROOT=<vault> ./uninstall.sh` lists and, after a `y`,
  removes the `~/bin` links into this checkout, `$VENV_ROOT/ocrmypdf` and
  `mlxocr`, the PaddleOCR model cache `~/.cache/ocrmypdf-paddle` (a custom
  `$OCRMYPDF_PADDLE_MODEL_DIR` is only listed: it may be a shared folder), the old Stage-2 model cache, the marked lines
  in `~/.zshrc`, and the plugin folder (also the old ids `ocr-preview`,
  `ocr-vorschau`) with its `community-plugins.json` entry. Homebrew, its
  packages (it prints the `brew uninstall` command), the `brew shellenv` line
  and the checkout stay; on Linux the apt/dnf packages and `uv` stay. `--dry-run` only lists, `--yes` skips the question.

## If `setup.sh` Fails at Step X

The sections correspond to the script's execution blocks.

### ① Xcode CLT / Homebrew

- "Xcode CLT missing …" → Run `xcode-select --install`, confirm the
  macOS dialog, then re-run `./setup.sh`.
- "Homebrew missing …" → The script asks, then installs Homebrew itself
  (official installer script); answering no stops it with a pointer to
  https://brew.sh. The `eval` only affects the running process —
  `setup.sh` therefore appends `brew shellenv` to `~/.zprofile`.
  Check: `command -v brew` in a **new** terminal.
- If installation fails: Check the installer script's error output
  (usually network issues or missing Xcode CLT, see above).

### ② `brew bundle` Fails

- Retry manually: `brew bundle --file=Brewfile` — the detailed error message will appear there.
- `ocrmypdf` is intentionally **not** in the Brewfile (pyexpat issue, see below) —
  do not install via brew; it is installed in step ③ via venv.

### ③ uv / Python 3.12 / pyexpat

- "no Python 3.12 found (uv python install 3.12)" → Offline? Run manually:
  `uv python install 3.12` — stderr shows the cause.
- "Python … has a broken pyexpat" → Use the script's recommended workaround:
  ```bash
  uv python uninstall 3.12 && uv python install --force 3.12
  ```
  then re-run `./setup.sh`.

### ④ PATH (~/bin)

- bash or fish → setup prints the line to add yourself instead of writing it.
- "added to ~/.zshrc" → `~/bin` is in PATH in **new** terminals; already open
  terminals do not reflect the change.
- `command not found: pdf-auto` (after setup) → Open a new terminal
  (`.zshrc`/`.zprofile` are only read at shell startup).

### ⑤ `~/bin` Symlinks

- Existing symlinks pointing elsewhere are backed up to
  `.setup-bin-backup-<timestamp>.txt` in the repo before being replaced. Restore via
  `ln -sfn <target> ~/bin/<name>`.
- "MISSING pdf-auto …" in verification → Check step ④.

### ⑥ Vault without `.obsidian/`

- "'…' has no .obsidian/" → Plugin step is skipped; Stage 1 is
  installed. Start Obsidian once (creates `.obsidian/`), then re-run
  `./setup.sh`.

## Which Environment Holds Which Engine

All venvs live under `$VENV_ROOT` (default `~/.venvs`, see `setup.sh`). Each
OCR engine runs from exactly one of them:

| Environment | Created by | Engine | Packages | Used by |
|---|---|---|---|---|
| `~/.venvs/ocrmypdf` (Python 3.12 via uv) | `setup.sh` ③ | Stage 1: Tesseract, Apple Vision and PaddleOCR through OCRmyPDF | `ocrmypdf==17.8.0`, `ocrmypdf-appleocr==0.3.4`; `install-paddle.sh` adds `ocrmypdf_paddle[fast]` (editable, from the checkout) with `rapidocr==3.9.2`, `onnxruntime==1.26.0` | `pdf-auto`, `pdf-combine`, `pdf-workflow`, `reprocess-raw` (via `~/bin/ocrmypdf`), the plugin's engine setting |

**Lockfile (#227):** setup installs the venv from
`requirements/ocrmypdf.lock` (macOS arm64, Python 3.12, with hashes) through
`uv pip install --require-hashes`, never with `-U`, so a rerun after `git pull`
installs exactly what the checkout pins. It uses `install`, not `sync`, so the
packages `install-paddle.sh` adds stay. The direct pins and their reasons are
in `requirements/ocrmypdf.in`. To change one, edit that file and regenerate:

```bash
uv pip compile requirements/ocrmypdf.in --python-version 3.12 \
  --python-platform aarch64-apple-darwin --generate-hashes --no-header \
  --annotation-style line -o requirements/ocrmypdf.lock
```

Linux installs `requirements/ocrmypdf-linux.lock`: the same versions, without
`ocrmypdf-appleocr` and pyobjc (marked `sys_platform == 'darwin'` in the
`.in`). Regenerate it after the macOS lock, constrained by it:

```bash
uv pip compile requirements/ocrmypdf.in -c requirements/ocrmypdf.lock \
  --python-version 3.12 --python-platform x86_64-unknown-linux-gnu \
  --generate-hashes --no-header --annotation-style line \
  -o requirements/ocrmypdf-linux.lock
```

`bin/test/test_ocrmypdf_pin.py` (part of `make check`) fails when the Linux
lock pins other versions than the macOS lock, or when CI, the cloud
session hook, `ocrmypdf_paddle/pyproject.toml` or the pinned tests name
another OCRmyPDF version than the lock.

Stage 2 (`pdf2md`) is archived at the git tag `pdf2md-archiv`. A
`~/.venvs/mlxocr` left from an earlier setup is no longer used and can be
deleted; `install.sh` removes the `~/bin/pdf2md` link it once set.

Tesseract itself comes from Homebrew (`tesseract-lang` in the `Brewfile`); the
Apple Vision engine needs macOS. OCRmyPDF 17.8 needs `tesseract` with every
engine, Apple Vision and PaddleOCR included: without it every Stage-1 run and
`reprocess-raw --check-engine` stop with `❌ Missing tools: tesseract` (#217).
`--check-engine` also fails with `❌ pikepdf not found` when no Python on the
venv path imports `pikepdf`, which `reprocess-raw`'s B5 gate needs; rerun
`./setup.sh` for either.

### PaddleOCR (`install-paddle.sh`)

`setup.sh` calls `install-paddle.sh` right after the Stage-1 venv (skip with
`SETUP_PADDLE=0`); it can also run alone. It installs `ocrmypdf_paddle[fast]`
into `~/.venvs/ocrmypdf` with every package already there as a pip
constraint, so it can add RapidOCR and ONNX Runtime but never change what
Apple Vision and Tesseract run on. Then it runs `pip check`, fetches the
pinned model files into `~/.cache/ocrmypdf-paddle/models`
(`OCRMYPDF_PADDLE_MODEL_DIR`; `python -m ocrmypdf_paddle fetch-models`, SHA-256
checked), runs `--paddle-check` for both modes, and OCRs one generated page
in fast mode with every HTTP proxy pointed at a closed port. An OCR run never
downloads.

Any failing step stops with a recovery command and leaves Apple Vision and
Tesseract untouched (verified in a clean venv, #72):

- "pip could not add the plugin without changing the installed Stage-1
  packages" → pip's message names the conflict. The fast-mode extra accepts
  any `pyobjc-framework-Vision` 12.x, the one `ocrmypdf-appleocr` brought.
- "pip check found a conflict" → `pip uninstall -y ocrmypdf-paddle rapidocr
  onnxruntime`, then run the script again.
- "the model files could not be fetched" → network or ModelScope;
  `python -m ocrmypdf_paddle fetch-models` retries only this step.

The install is editable: `git pull` in the checkout that ran `setup.sh`
updates the engine. An `ocrmypdf_paddle` from another, older checkout is
reported by `--engine paddle` as "too old for this pipeline". Without
installing it, `PYTHONPATH=<repo>/ocrmypdf_paddle/src` loads it from a
checkout, as `bench/reading_order.py` does.

For development, `make check` also needs Node ≥ 22 and `shellcheck`
(`brew install node shellcheck`); neither is part of the `Brewfile`, because
using the pipeline needs neither. The Python tests run with the `PYTHON` of
the Makefile (default `python3`), which needs `pytest`, `pyyaml`, `pymupdf`,
`numpy` and `pillow`; with `pytest-xdist` added they run on all cores
(`python3 -m pip install pytest-xdist`, or `--user` / a venv where PEP 668
refuses the system Python).

## Python 3.12 expat Bug

Homebrew builds of ocrmypdf sometimes link against a Python with broken
`pyexpat` on macOS. Affected: Brew Python 3.12 and newer (e.g. 3.14). Symptoms:

```
ImportError: No module named expat
Symbol not found: _XML_SetAllocTrackerActivationThreshold
```

Because of this, `setup.sh` never installs ocrmypdf via brew, but inside a
dedicated venv (`~/.venvs/ocrmypdf`) with Python 3.12 from **uv**
(python-build-standalone) — which bundles expat itself.

Check if system Python is affected:

```bash
~/.venvs/ocrmypdf/bin/python -c "import pyexpat" || echo "pyexpat broken"
```

Fix: Reinstall uv Python and re-run setup:

```bash
uv python uninstall 3.12 && uv python install --force 3.12
./setup.sh
```

## Plugin (Stage 3)

```bash
VAULT_ROOT=<vault> plugin/install-plugin.sh --enable
```

- Copies `main.js`, `manifest.json`, and `styles.css` to
  `$VAULT_ROOT/.obsidian/plugins/<id>/`, with the id taken from
  `plugin/manifest.json` (`plugin/install-plugin.sh --print-id` shows it).
  The committed `main.js`
  is default — no Node needed; only `--build` (npm, dev machine)
  requires node/npm.
- Copying is default: when vault lives in iCloud Drive, symlinks can lose
  files. `--symlink` remains a dev opt-in (local only, never iCloud).
- `--enable` also enables the plugin in `community-plugins.json` and disables
  the earlier ids `ocr-vorschau` and `ocr-preview`; their folders under
  `.obsidian/plugins/` can be deleted. Without it: Settings → Community
  Plugins → Enable "OCR Text Layer". Reload once (`Cmd+R`) either way.
- Usage: [plugin.md](plugin.md).
- Settings → OCR Text Layer → **Check installation** runs `reprocess-raw
  --check-engine` from inside Obsidian, with Obsidian's `PATH`.

## Verification

```bash
# Test main tools
ocrmypdf --version
tesseract --list-langs    # must contain 'deu'
gs --version
sort -V /dev/null && echo "natural sort OK"

# Apple Vision check
ocrmypdf --plugin ocrmypdf_appleocr --help >/dev/null 2>&1 && echo "Apple Vision OK"
```

## Common Errors

### `command not found: pdf-auto`

PATH does not include `~/bin` — open a new terminal (see "④ PATH" above).
Line in `~/.zshrc`:

```bash
echo 'export PATH="$HOME/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
```

### `brew install ocrmypdf` fails with "pyexpat"

Intentional behavior: Do not use brew ocrmypdf — see "Python 3.12 expat Bug".
`setup.sh` uses the venv approach.

### `'pngquant' could not be executed`

Legacy script version with hardcoded `--optimize 3`. Update scripts.

### `zsh: killed` during OCR

RAM kill by macOS OOM killer. Try fixes in this order:
1. `--jobs 1 --dpi 150`
2. `--jobs 1 --dpi 100`
3. Split file (fewer pages processed concurrently)

### Paths with spaces misquoted

Always wrap in quotes:

```bash
pdf-auto "/path/with spaces/folder"
```

or drag folder from Finder into Terminal (auto-escapes spaces).

## iCloud Notes

### Scripts in iCloud?

No — scripts belong in `~/bin/` (local filesystem, not iCloud). Only
input/output PDFs can reside in iCloud.

### Vault synchronized in iCloud

This is normal. Scripts read/write to iCloud paths like any other
path. If "Optimize Mac Storage" is enabled:

```bash
# Download all files in a folder before running script
brctl download "<path>"
```

### Obsidian External Terminal Plugin

Opens terminal at vault root. PATH/Scripts function normally since they live in
`~/bin/`, not inside the vault.

## Cloud Containers (Claude Code on the web)

`setup.sh` is macOS-only. In a Linux cloud session the SessionStart hook
`.claude/hooks/session-start.sh` (registered in `.claude/settings.json`) builds
the toolchain `make check` needs, with the same pins as CI: apt packages
`tesseract-ocr tesseract-ocr-deu poppler-utils qpdf ghostscript` (German data
only here: the tests use a stub engine, real Stage-1 runs pass `-l deu`), shellcheck `v0.11.0`, Python
3.12 venvs `$VENV_ROOT/dev` (pytest, pytest-xdist, pymupdf, pillow, pikepdf;
put first on `PATH` for the session) and `$VENV_ROOT/ocrmypdf` (ocrmypdf
`17.8.0` + pytest, which the Makefile picks up by itself), and `npm ci` in
`plugin/`. It runs only when `CLAUDE_CODE_REMOTE=true`, on `startup` and
`resume` (a resumed session may land in a fresh container), and skips steps
that are already done. The hook is async: the session starts at once while the install
runs in the background (about 30 s in a fresh container). It is finished when
`$VENV_ROOT/.session-start.done` exists; its output goes to
`$VENV_ROOT/.session-start.log`, where a failed step also shows up. Apple Vision cannot run there; their tests use
fakes and pass without them. Keep the pins in sync with `ci.yml` and `setup.sh`.

