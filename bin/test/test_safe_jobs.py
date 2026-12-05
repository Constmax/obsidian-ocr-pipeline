"""detect_safe_jobs on Linux, where `sysctl -n hw.memsize` does not exist.

Under `set -euo pipefail` a failing sysctl used to abort every CLI before OCR
on Linux. The RAM then comes from /proc/meminfo (PDF_LIB_MEMINFO in tests).

Run with: python3 -m pytest bin/test -q
"""
import os
import subprocess
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent


def _jobs(tmp_path, meminfo_kb):
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    (stubs / "sysctl").write_text("#!/bin/bash\necho 'sysctl: unknown oid' >&2\nexit 255\n")
    (stubs / "sysctl").chmod(0o755)
    meminfo = tmp_path / "meminfo"
    if meminfo_kb is not None:
        meminfo.write_text(f"MemTotal:       {meminfo_kb} kB\nMemFree:          1000 kB\n")
    env = dict(os.environ, PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}",
               PDF_LIB_MEMINFO=str(meminfo))
    return subprocess.run(
        ["bash", "-c",
         f'set -euo pipefail\nSCRIPT_DIR="{BIN}"\nsource "{BIN}/pdf-lib.sh"\n'
         'detect_safe_jobs\necho "JOBS=$JOBS"'],
        env=env, capture_output=True, text=True, timeout=30, check=False)


def test_linux_reads_the_ram_from_meminfo(tmp_path):
    result = _jobs(tmp_path, 16 * 1024 * 1024)  # 16 GB
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "JOBS=2"


def test_unknown_ram_runs_serially_instead_of_aborting(tmp_path):
    result = _jobs(tmp_path, None)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "JOBS=1"
