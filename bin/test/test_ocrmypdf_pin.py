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
LINUX_LOCK = REPO / "requirements" / "ocrmypdf-linux.lock"


def _pins(lock):
    return dict(re.findall(r"^([a-z0-9][a-z0-9._-]*)==(\S+)", lock.read_text(), re.M))


def _locked(package):
    pins = _pins(LOCK)
    assert package in pins, f"{package} missing from {LOCK}"
    return pins[package]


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


def test_the_linux_lock_pins_the_macos_versions_without_apple_vision():
    macos, linux = _pins(LOCK), _pins(LINUX_LOCK)
    mac_only = {name for name in macos if name == "ocrmypdf-appleocr" or name.startswith("pyobjc")}
    assert {name: macos[name] for name in macos.keys() - mac_only} == linux


def test_setup_installs_the_lock_without_upgrading():
    setup = (REPO / "setup.sh").read_text()
    assert "requirements/$LOCK" in setup
    assert "LOCK=ocrmypdf.lock" in setup and "LOCK=ocrmypdf-linux.lock" in setup
    assert "--require-hashes" in setup
    assert "ocrmypdf==" not in setup
    assert not re.search(r"pip install[^\n]* -U\b", setup)
