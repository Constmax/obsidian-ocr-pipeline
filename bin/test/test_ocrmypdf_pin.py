"""One source of truth for the OCRmyPDF pin (#227).

requirements/ocrmypdf.lock is what setup.sh installs into the Stage-1 venv.
The other places that name an OCRmyPDF version (CI, the cloud session hook,
the PaddleOCR plugin's dependency, the tests that need the private renderer)
must name the same one; setup.sh must name none and install the lock.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LOCK = REPO / "requirements" / "ocrmypdf.lock"


def _locked(package):
    match = re.search(rf"^{re.escape(package)}==(\S+)", LOCK.read_text(), re.M)
    assert match, f"{package} missing from {LOCK}"
    return match.group(1)


def test_every_copy_of_the_pin_matches_the_lock():
    version = _locked("ocrmypdf")
    copies = {
        ".github/workflows/ci.yml": f'"ocrmypdf=={version}"',
        ".claude/hooks/session-start.sh": f"OCRMYPDF_VERSION={version}",
        "ocrmypdf_paddle/pyproject.toml": f'"ocrmypdf=={version}"',
        "bin/test/test_hocr_text_layer_order.py": f'PINNED_OCRMYPDF = "{version}"',
        "bin/test/test_existing_text_layer.py": f'PINNED_OCRMYPDF = "{version}"',
        "bin/test/test_appleocr_no_boxes.py": f'!= "{version}"',
        "bin/test/test_fast_deskew.py": f'PINNED_OCRMYPDF = "{version}"',
    }
    for path, expected in copies.items():
        assert expected in (REPO / path).read_text(), f"{path} does not pin {version}"


def test_the_lock_keeps_appleocr_below_its_entry_point_release():
    assert _locked("ocrmypdf-appleocr") == "0.3.4"


def test_setup_installs_the_lock_without_upgrading():
    setup = (REPO / "setup.sh").read_text()
    assert "requirements/ocrmypdf.lock" in setup
    assert "--require-hashes" in setup
    assert "ocrmypdf==" not in setup
    assert not re.search(r"pip install[^\n]* -U\b", setup)
