"""The OCR step of reprocess-raw: ocr_text_layer in pdf-lib.sh (#276).

reprocess-raw OCRs one PDF into a text layer: which OCR flags it builds,
what lands at the output path, and that every failure leaves no output and
no scratch files behind. It used to be the merge-to-OCR pipeline that the
shell-only commands shared (#50); those went with #276.

Every tool is a stub on PATH. Files are text; each stub wraps its input's
content, so the output shows the whole chain, e.g. `apple(a)`.
The pikepdf Python (for verify_pages.py) is a stub venv under VENV_ROOT.

Run with: python3 -m pytest bin/test -q
"""
import os
import subprocess
from pathlib import Path

import pytest


pytestmark = pytest.mark.slow  # end-to-end runs; `make test-fast` skips them


BIN = Path(__file__).resolve().parent.parent
BASH = "/bin/bash" if Path("/bin/bash").exists() else "bash"
GB = 1073741824


def _stub(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(0o755)


# ocrmypdf <args...> <in> <out>. The engine follows --plugin: Apple Vision
# and PaddleOCR are "installed" only with FAKE_APPLE / FAKE_PADDLE, otherwise
# their probe fails and Tesseract is left. An installed PaddleOCR answers
# `--paddle-check MODE` with "not ready" and FAKE_PADDLE_UNREADY as reason
# when that is set, or like a plugin from before that option (argparse
# usage error) with FAKE_PADDLE_OLD. Output: `ocr(...)` for Tesseract, `apple(...)`,
# `paddle(...)`. FAKE_OCR_FAIL lists engines whose OCR call fails; `1` fails
# every engine. A `--plugin` path that is no file fails like ocrmypdf.
OCRMYPDF = '''
engine=tesseract
case " $* " in
    *" ocrmypdf_appleocr "*) engine=apple ;;
    *" ocrmypdf_paddle "*) engine=paddle ;;
esac
if [ "${@: -1}" = "--help" ]; then
    case "$engine" in
        apple) [ -n "${FAKE_APPLE:-}" ] ;;
        paddle) [ -n "${FAKE_PADDLE:-}" ] ;;
    esac
    exit
fi
if [ "${@: -2:1}" = "--paddle-check" ]; then
    echo "ocrmypdf $*" >> "$FAKE_LOG"
    if [ -n "${FAKE_PADDLE_OLD:-}" ]; then
        echo "OCRmyPDF: error: the following arguments are required: output_pdf" >&2
        exit 2
    fi
    if [ -n "${FAKE_PADDLE_UNREADY:-}" ]; then
        printf 'PaddleOCR engine is not ready:\n  %s\n' "$FAKE_PADDLE_UNREADY" >&2
        exit 1
    fi
    echo "PaddleOCR engine is ready (${@: -1} mode)." >&2
    exit
fi
echo "ocrmypdf $*" >> "$FAKE_LOG"
prev=
for arg in "$@"; do
    if [ "$prev" = --plugin ]; then
        case "$arg" in */*) [ -f "$arg" ] || { echo "no plugin file $arg" >&2; exit 2; } ;; esac
    fi
    prev="$arg"
done
for failing in ${FAKE_OCR_FAIL:-}; do
    [ "$failing" = 1 ] || [ "$failing" = "$engine" ] && exit 1
done
in="${@: -2:1}"; out="${@: -1}"
[ "$engine" = tesseract ] && engine=ocr
printf '%s(%s)' "$engine" "$(cat "$in")" > "$out"
'''

# The quality gate reads pdftotext: 300 characters pass, nothing fails.
# FAKE_BAD_TEXT lists contents (space-separated) whose OCR text is empty.
# FAKE_TEXT_CHARS sets the count of the others.
# Like poppler, every page ends in a form feed, an empty one too.
PDFTOTEXT = '''
content="$(cat "$2")"
for bad in ${FAKE_BAD_TEXT:-}; do [ "$content" = "$bad" ] && { printf '\\f'; exit 0; }; done
head -c "${FAKE_TEXT_CHARS:-300}" /dev/zero | tr "\\0" x
printf '\\f'
'''

# verify_pages.py <pdf> ... (reprocess-raw's B5 gate): a scan has pages
# without text, short pages. FAKE_B5_PASS: OCR results (wrapped contents)
# have enough text on every page.
PIKEPDF_PYTHON = '''
[ "$1" = "-c" ] && exit 0
echo "$(basename "$1") $(basename "$2") ${*:3}" >> "$FAKE_LOG"
case "$(cat "$2")" in *\\(*) [ -n "${FAKE_B5_PASS:-}" ] ;; *) exit 1 ;; esac
'''


@pytest.fixture
def box(tmp_path):
    stubs = tmp_path / "stubs"
    log = tmp_path / "calls.log"
    _stub(stubs / "ocrmypdf", OCRMYPDF)
    _stub(stubs / "qpdf", "exit 0\n")
    _stub(stubs / "pdftotext", PDFTOTEXT)
    _stub(stubs / "pdfinfo", 'printf "Pages: 1\\nPage    1 size: 595 x 842 pts (A4)\\n"\n')
    _stub(stubs / "gs", "exit 0\n")
    _stub(stubs / "tesseract", "exit 0\n")
    # Word statistics of the garbage heuristic: no python3 → defer to metric 1.
    _stub(stubs / "python3", "exit 1\n")
    _stub(stubs / "sysctl", f"echo {64 * GB}\n")
    _stub(tmp_path / "venvs" / "ocrmypdf" / "bin" / "python3", PIKEPDF_PYTHON)

    work = tmp_path / "work"
    work.mkdir()
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    env = dict(
        os.environ,
        PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}",
        VENV_ROOT=str(tmp_path / "venvs"),
        TMPDIR=str(tmp),
        FAKE_LOG=str(log),
    )

    class Box:
        pass

    b = Box()
    b.work, b.tmp, b.log, b.env = work, tmp, log, env

    def run(*args, **fake):
        """reprocess-raw <work>/a.pdf --output <work>/out.pdf <args>. OCR
        results pass B5 unless the test sets FAKE_B5_PASS="" itself."""
        fake.setdefault("b5_pass", "1")
        env = dict(b.env, **{f"FAKE_{k.upper()}": v for k, v in fake.items()})
        return subprocess.run(
            [BASH, str(BIN / "reprocess-raw.sh"), str(work / "a.pdf"),
             "--output", str(work / "out.pdf"), *args],
            env=env, capture_output=True, text=True, timeout=30,
        )

    def calls(prefix=""):
        lines = log.read_text().splitlines() if log.exists() else []
        return [line for line in lines if line.startswith(prefix)]

    def files(folder=None):
        folder = folder or work
        return {p.name: p.read_text() for p in folder.iterdir() if p.is_file()}

    b.run, b.calls, b.files = run, calls, files
    return b


def _write(folder, contents):
    for name, text in contents.items():
        (folder / name).write_text(text)


def _ocr_calls(box):
    """OCRmyPDF calls that read pages; the PaddleOCR readiness probe reads none."""
    return [call for call in box.calls("ocrmypdf") if "--paddle-check" not in call.split()]


def _ocr_flags(call):
    """The ocrmypdf flags that would change the pages or their text."""
    words = call.split()
    return {flag for flag in ("--skip-text", "--force-ocr", "--clean", "--rotate-pages", "--deskew")
            if flag in words}


def failure_reason(result, keep=5):
    """The line the plugin shows as the failure reason (classifyOcrFailure):
    the last line starting with ❌ among the last `keep` non-empty lines of
    stdout, then of stderr, trimmed."""
    def tail(text):
        return [line.strip() for line in text.splitlines() if line.strip()][-keep:]
    lines = tail(result.stdout) + tail(result.stderr)
    return next((line for line in reversed(lines) if line.startswith("❌")), None)


def _assert_no_scratch(box):
    assert list(box.tmp.iterdir()) == [], list(box.tmp.iterdir())


# ── The text layer ─────────────────────────────────────────────────────────

def test_text_layer_only(box, tmp_path):
    """No Ghostscript (MediaBox fix, downscale), no rotation, deskew, unpaper
    or optimization: the pages stay as they are (#180, #276)."""
    _stub(tmp_path / "stubs" / "gs", 'echo "gs $*" >> "$FAKE_LOG"\nexit 1\n')
    _write(box.work, {"a.pdf": "a"})

    result = box.run("--engine", "tesseract")

    assert result.returncode == 0, result.stdout + result.stderr
    assert box.files()["out.pdf"] == "ocr(a)"
    assert box.calls("gs") == []
    [ocr] = _ocr_calls(box)
    words = ocr.split()
    assert _ocr_flags(ocr) == {"--skip-text"}
    assert words[words.index("--optimize") + 1] == "0"
    assert words[words.index("--output-type") + 1] == "pdf"
    _assert_no_scratch(box)


def test_fallback_keeps_the_pages_too(box):
    _write(box.work, {"a.pdf": "a"})

    result = box.run("--engine", "tesseract", bad_text="ocr(a)", apple="1")

    assert result.returncode == 0, result.stdout + result.stderr
    assert box.files()["out.pdf"] == "apple(a)"
    for call in _ocr_calls(box):
        assert _ocr_flags(call) == {"--skip-text"}, call


@pytest.mark.parametrize("option", ["--force-ocr", "--dpi", "--fast", "--split-columns"])
def test_options_of_the_removed_commands_are_usage_errors(box, option):
    _write(box.work, {"a.pdf": "a"})

    result = box.run(option, "300")

    assert result.returncode == 1, result.stdout
    assert f"Unknown option: {option}" in result.stderr
    assert box.calls("ocrmypdf") == []


# ── Failures: no file written, nothing left behind ─────────────────────────

@pytest.mark.parametrize("options,fake", [
    ([], {"bad_text": "ocr(a)"}),                            # quality gate
    (["--no-quality-gate"], {"ocr_fail": "1"}),              # OCR itself
], ids=["quality-gate", "ocr"])
def test_failure_writes_nothing(box, options, fake):
    _write(box.work, {"a.pdf": "a"})

    result = box.run("--engine", "tesseract", *options, **fake)

    assert result.returncode != 0, result.stdout
    assert box.files() == {"a.pdf": "a"}
    assert "❌" in result.stdout + result.stderr
    _assert_no_scratch(box)


@pytest.mark.parametrize("options,fake,reason", [
    ([], {"bad_text": "ocr(a)"},
     "❌ Quality gate failed: only 0 characters per page (min: 1) — no file written"),
    ([], {"ocr_fail": "1"}, "❌ OCR failed on every attempt — no file written"),
    (["--no-quality-gate"], {"ocr_fail": "1"}, "❌ OCR failed — no file written"),
], ids=["quality-gate", "every-run-crashed", "ocr"])
def test_failure_names_its_cause_last(box, options, fake, reason):
    """#217: the plugin shows the last ❌ line; reprocess-raw adds none after the cause."""
    _write(box.work, {"a.pdf": "a"})

    result = box.run("--engine", "tesseract", *options, **fake)

    assert result.returncode == 1, result.stdout
    assert failure_reason(result) == reason, result.stdout + result.stderr


def test_no_quality_gate_skips_the_gate(box):
    _write(box.work, {"a.pdf": "a"})

    result = box.run("--engine", "tesseract", "--no-quality-gate", bad_text="ocr(a)",
                     b5_pass="1")

    assert result.returncode == 0, result.stdout + result.stderr
    assert box.files()["out.pdf"] == "ocr(a)"
    assert len(_ocr_calls(box)) == 1
