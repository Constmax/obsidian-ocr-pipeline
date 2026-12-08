"""Behavioral test: reprocess-raw runs without optional flags on bash 3.2.

macOS /bin/bash is 3.2, where "${arr[@]}" on an empty array counts as unbound
under `set -u` and aborts the script. The OCR arguments were once built from
such an array, so every run without --force-ocr died
before OCR: the default path of `reprocess-raw --output` and of the Obsidian
OCR text layer action. Bash 4.4 and later accept the expansion, so this test
detects the bug only where /bin/bash is 3.2 (macOS); elsewhere it still checks
that the default path reaches OCR.

External tools are stubs on PATH. The ocrmypdf stub fails, so each run ends at
the quality gate, after the argument handling under test.

Run with: python3 -m pytest bin/test -q
"""
import os
import subprocess
from pathlib import Path

import pytest


pytestmark = pytest.mark.slow  # end-to-end runs; `make test-fast` skips them


BIN = Path(__file__).resolve().parent.parent
BASH = "/bin/bash" if Path("/bin/bash").exists() else "bash"


def _stub(stub_dir, name, body):
    path = stub_dir / name
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(0o755)
    return path


def test_cli_without_optional_flags_reaches_ocr(tmp_path):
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
    # `sysctl -n hw.memsize` exists only on macOS. 8 GB.
    _stub(stubs, "sysctl", "echo 8589934592\n")

    work = tmp_path / "work"
    work.mkdir()
    (work / "in.pdf").write_text("orig")
    env = dict(
        os.environ,
        PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}",
        VENV_ROOT=str(tmp_path / "no-venvs"),
    )

    result = subprocess.run(
        [BASH, str(BIN / "reprocess-raw.sh"), str(work / "in.pdf")],
        env=env, capture_output=True, text=True, timeout=30,
    )
    output = result.stdout + result.stderr

    assert "unbound variable" not in output, output
    calls = log.read_text().splitlines() if log.exists() else []
    assert any(call.startswith("ocrmypdf ") for call in calls), output
    assert not any("--force-ocr" in call for call in calls[:1]), calls
