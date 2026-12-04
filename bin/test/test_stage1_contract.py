"""Stage-1 side of the CLI contract with the plugin (Issue #55).

Stage 1 has no structured channel: the plugin reads the B5 short pages and
the failure reason from human output. contracts/cli-contract.json holds the
lines the real scripts print, and plugin/test/cli-contract.test.ts parses the
same lines, so a reworded message breaks one of the two suites.

pdftotext and pikepdf are stubbed as in test_reprocess_raw_output.py.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_pipeline import BASH, box, failure_reason  # noqa: F401  (fixture)

BIN = Path(__file__).resolve().parent.parent
CONTRACT = json.loads(
    (BIN.parent / "contracts" / "cli-contract.json").read_text(encoding="utf-8"))
STAGE1 = CONTRACT["stage1"]

FAKE_PIKEPDF = '''
class _Document:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.pages = [None] * f.read().count(b"\\f")


class Pdf:
    @staticmethod
    def open(path):
        return _Document(path)
'''


def test_verify_pages_prints_the_contract_short_page_lines(tmp_path):
    spec = STAGE1["shortPages"]
    (tmp_path / "pikepdf.py").write_text(FAKE_PIKEPDF)
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    pdftotext = stubs / "pdftotext"
    pdftotext.write_text('#!/bin/bash\ncat "$2"\n')
    pdftotext.chmod(0o755)
    pdf = tmp_path / "casebook.pdf"
    pdf.write_text("".join(page + "\f" for page in spec["pages"]))
    env = dict(os.environ, PYTHONPATH=str(tmp_path),
               PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}")

    result = subprocess.run(
        [sys.executable, str(BIN / "column_tools.py"), "verify-pages", str(pdf),
         "--min-chars", str(spec["minChars"])],
        capture_output=True, text=True, env=env, timeout=30, check=False)

    assert result.returncode == 1, result.stderr
    assert result.stderr.splitlines() == spec["stderr"]


def test_reprocess_raw_reports_its_failure_on_a_contract_line(tmp_path):
    spec = STAGE1["failure"]

    result = subprocess.run(
        ["bash", str(BIN / "reprocess-raw.sh"), "missing.pdf"],
        cwd=tmp_path, capture_output=True, text=True, timeout=30, check=False)

    assert result.returncode == CONTRACT["exitCodes"]["error"]
    assert result.stdout.splitlines() == spec["stdout"]


@pytest.mark.slow  # runs the pipeline end to end on stubbed tools
def test_reprocess_raw_reports_a_quality_gate_failure_on_the_contract_line(box, tmp_path):
    """#217: the cause, not reprocess-raw's own summary, is the plugin's reason."""
    spec = STAGE1["qualityGate"]
    scan = tmp_path / "vault" / "scan.pdf"
    scan.parent.mkdir()
    scan.write_text("scan")

    result = subprocess.run(
        [BASH, str(BIN / "reprocess-raw.sh"), str(scan), "--in-place"],
        env=dict(box.env, FAKE_BAD_TEXT="ocr(scan)"),
        capture_output=True, text=True, timeout=30, check=False)

    assert result.returncode == CONTRACT["exitCodes"]["error"], result.stdout + result.stderr
    assert failure_reason(result) == spec["line"], result.stdout + result.stderr
    assert scan.read_text() == "scan"


def test_check_engine_reports_an_unusable_engine_on_contract_lines(tmp_path):
    spec = STAGE1["checkEngine"]
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for tool, body in [("ocrmypdf", "exit 1\n"), ("qpdf", ""), ("gs", ""), ("pdftotext", ""),
                       ("tesseract", "")]:
        (stubs / tool).write_text("#!/bin/bash\n" + body)
        (stubs / tool).chmod(0o755)
    # A Python with pikepdf, which --check-engine requires (#217).
    venv_python = tmp_path / "venvs" / "ocrmypdf" / "bin" / "python3"
    venv_python.parent.mkdir(parents=True)
    venv_python.write_text("#!/bin/bash\nexit 0\n")
    venv_python.chmod(0o755)
    env = dict(os.environ, PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}",
               VENV_ROOT=str(tmp_path / "venvs"))

    result = subprocess.run(
        ["bash", str(BIN / "reprocess-raw.sh"), *spec["args"]],
        cwd=tmp_path, capture_output=True, text=True, env=env, timeout=30, check=False)

    assert result.returncode == CONTRACT["exitCodes"][spec["notUsable"]["exitCode"]]
    assert result.stderr.splitlines() == spec["notUsable"]["stderr"]


def test_version_prints_the_plugin_version_contract_and_commit():
    # Issue #225: one version for plugin and CLIs; the plugin compares it.
    import re
    spec = STAGE1["version"]
    manifest = json.loads((BIN.parent / "plugin" / "manifest.json").read_text(encoding="utf-8"))

    result = subprocess.run(
        [BASH, str(BIN / "reprocess-raw.sh"), *spec["args"]],
        capture_output=True, text=True, timeout=30, check=False)

    assert result.returncode == CONTRACT["exitCodes"]["success"], result.stdout + result.stderr
    [line] = result.stdout.splitlines()
    match = re.match(spec["pattern"], line)
    assert match, line
    assert match.group(1) == manifest["version"]
    assert int(match.group(2)) == CONTRACT["contractVersion"]
    assert re.fullmatch(r"[0-9a-f]{7,}|unknown", match.group(3)), line
