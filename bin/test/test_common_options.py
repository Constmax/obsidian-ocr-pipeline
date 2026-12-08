"""Behavioral tests for issue #48: common Stage-1 options parse the same way.

lib_init used to infer "not supplied" by comparing a value with its default,
so an explicit `--jobs 2` was replaced by RAM auto-detection. Unknown options
only warned, and a missing option value died with Bash's `unbound variable`.
These tests pin the option parser in pdf-lib.sh, as reprocess-raw uses it
(the shell-only commands that shared it went with #276).

External tools are stubs on PATH. The ocrmypdf stub logs its call and fails,
so a valid run ends at the quality gate after the OCR arguments are built.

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


def _stub(stub_dir, name, body):
    path = stub_dir / name
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(0o755)
    return path


def _sandbox(tmp_path, ram_gb):
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    log = tmp_path / "calls.log"
    # The Apple Vision plugin probe fails; every real OCR call is logged.
    _stub(stubs, "ocrmypdf", f'[ "$1" = "--plugin" ] && exit 1\necho "ocrmypdf $*" >> "{log}"\nexit 1\n')
    _stub(stubs, "qpdf", "exit 0\n")
    # OCRmyPDF needs tesseract with every engine; runs check for it (#217).
    _stub(stubs, "tesseract", "exit 0\n")
    _stub(stubs, "pdfinfo", 'printf "Pages: 1\\n"\n')
    _stub(stubs, "gs", "exit 0\n")
    _stub(stubs, "pdftotext", "exit 1\n")
    _stub(stubs, "python3", "exit 1\n")
    # `sysctl -n hw.memsize` exists only on macOS.
    _stub(stubs, "sysctl", f"echo {ram_gb * GB}\n")

    work = tmp_path / "work"
    work.mkdir()
    (work / "in.pdf").write_text("orig")
    env = dict(
        os.environ,
        PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}",
        VENV_ROOT=str(tmp_path / "no-venvs"),
    )
    return {"log": log, "work": work, "env": env}


def _run(tmp_path, options, ram_gb=64):
    """reprocess-raw <in.pdf> <options>: replaces in.pdf, no pikepdf needed before OCR."""
    box = _sandbox(tmp_path, ram_gb)
    result = subprocess.run(
        [BASH, str(BIN / "reprocess-raw.sh"), str(box["work"] / "in.pdf"), *options],
        env=box["env"], capture_output=True, text=True, timeout=30,
    )
    calls = box["log"].read_text().splitlines() if box["log"].exists() else []
    return result, calls


def _jobs(result):
    """The `Jobs: N` line lib_init prints."""
    for line in result.stdout.splitlines():
        if "Jobs:" in line:
            return int(line.split("Jobs:")[1])
    raise AssertionError(result.stdout + result.stderr)


# ── Explicit values ────────────────────────────────────────────────────────

@pytest.mark.parametrize("ram_gb", [8, 64])
def test_explicit_default_jobs_is_not_auto_detected(tmp_path, ram_gb):
    result, calls = _run(tmp_path, ["--jobs", "2"], ram_gb)

    assert _jobs(result) == 2
    ocr_calls = [call for call in calls if call.startswith("ocrmypdf ")]
    assert ocr_calls, result.stdout + result.stderr
    assert all("--jobs 2 " in call for call in ocr_calls), ocr_calls


def test_unset_jobs_is_auto_detected(tmp_path):
    result, _ = _run(tmp_path, [], ram_gb=64)

    assert _jobs(result) == 4


# ── Fail fast ──────────────────────────────────────────────────────────────

def _assert_usage_error(result, calls, message):
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert message in result.stderr, output
    assert "unbound variable" not in output, output
    # Rejected before lib_init: no dependency check, no OCR.
    assert "Checking dependencies" not in output, output
    assert calls == [], calls


@pytest.mark.parametrize("option", ["--engine", "--jobs"])
def test_missing_value_is_a_usage_error(tmp_path, option):
    result, calls = _run(tmp_path, [option])

    _assert_usage_error(result, calls, f"{option} needs a value")


def test_option_is_not_taken_as_a_value(tmp_path):
    result, calls = _run(tmp_path, ["--jobs", "--no-quality-gate"])

    _assert_usage_error(result, calls, "--jobs needs a value")


@pytest.mark.parametrize("option", ["--bogus", "--dpi", "--fast", "--force-ocr", "--cleanup", "--min-average-chars"])
def test_unknown_option_fails(tmp_path, option):
    """These belonged to the commands #276 removed."""
    result, calls = _run(tmp_path, ["--jobs", "2", option])

    _assert_usage_error(result, calls, f"Unknown option: {option}")


@pytest.mark.parametrize("options,message", [
    (["--jobs", "0"], "--jobs must be a positive whole number"),
    (["--jobs", "two"], "--jobs must be a positive whole number"),
    (["--engine", "easyocr"], "--engine must be 'auto', 'apple', 'tesseract', or 'paddle'"),
])
def test_invalid_value_is_a_usage_error(tmp_path, options, message):
    result, calls = _run(tmp_path, options)

    _assert_usage_error(result, calls, message)
