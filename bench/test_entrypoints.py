"""Cheap import smoke tests for the supported benchmark entry points."""

import os
import subprocess
import sys
from pathlib import Path

import pytest


BENCH = Path(__file__).resolve().parent
REPOSITORY = BENCH.parent
SUPPORTED_ENTRYPOINTS = (
    "reading_order.py",
    "stage1_bench.py",
)


@pytest.mark.parametrize("script_name", SUPPORTED_ENTRYPOINTS)
def test_supported_entrypoint_imports(script_name):
    script = BENCH / script_name
    code = (
        "import runpy, sys; "
        f"sys.path.insert(0, {str(BENCH)!r}); "
        f"runpy.run_path({str(script)!r}, run_name='bench_smoke')"
    )
    environment = os.environ.copy()
    environment["VAULT_ROOT"] = str(REPOSITORY)
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPOSITORY,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_text_metrics_score_words_order_and_citations():
    """stage1_bench.score_pages() scores every page through vergleiche()."""
    sys.path.insert(0, str(BENCH))
    try:
        from text_metrics import vergleiche
    finally:
        sys.path.remove(str(BENCH))

    truth = "Nach § 823 I BGB haftet der Schaediger."
    scores = vergleiche(truth, "haftet der Schaediger nach § 823 BGB")

    assert scores["woerter"] == 8
    assert scores["wortgenauigkeit"] == 6 / 8
    assert 0 < scores["reihenfolge"] < 1
    assert scores["zitattreue"] == 0.0
    assert scores["fehlende_zitate"] == ["§ 823 I BGB"]
    assert vergleiche("", "anything") is None
