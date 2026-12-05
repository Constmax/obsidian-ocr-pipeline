"""`bin/fast_deskew.py`: rotation and deskew at half the cost, same pages (#206).

The plugin measures the skew on the orientation preview, draws the upright
raster while OSD runs, and leaves pages skewed less than DEADBAND degrees
as they are. These tests pin what a page looks like afterwards: a slight
tilt stays, a real one is straightened, a turned page is turned.

Requirements: ocrmypdf==17.8.0, the tesseract binary with English and OSD
data, pdftotext; missing ones skip, unless REQUIRE_OCRMYPDF=1 (CI).

Run with: ~/.venvs/ocrmypdf/bin/python -m pytest bin/test/test_fast_deskew.py -q
"""
import io
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SHIM = Path(__file__).resolve().parent.parent / "fast_deskew.py"
PINNED_OCRMYPDF = "17.8.0"
LINE = "The seller is liable for defects of the thing after the passing of risk"

pytestmark = pytest.mark.slow  # runs the OCRmyPDF CLI; `make test-fast` skips it


def _require(condition, reason):
    if condition:
        return
    if os.environ.get("REQUIRE_OCRMYPDF") == "1":
        pytest.fail(reason)
    pytest.skip(reason)


@pytest.fixture(scope="module")
def ocrmypdf():
    try:
        import ocrmypdf as module
    except ImportError:
        _require(False, "ocrmypdf is not installed")
    _require(module.__version__ == PINNED_OCRMYPDF,
             f"ocrmypdf {module.__version__} is not the pinned {PINNED_OCRMYPDF}")
    for tool in ("tesseract", "pdftotext"):
        _require(shutil.which(tool) is not None, f"{tool} is not on PATH")
    return module


def _page(tilt=0.0, turn=0):
    """An A4 page at 300 dpi with 20 lines, tilted by `tilt` degrees and
    turned by `turn` degrees, both counterclockwise."""
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("L", (2480, 3508), 255)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=56)
    for row in range(20):
        draw.text((200, 300 + row * 140), f"{row:02d} {LINE}", fill=0, font=font)
    if tilt:
        image = image.rotate(tilt, resample=Image.Resampling.BICUBIC, fillcolor=255)
    return image.rotate(turn, expand=True) if turn else image


def _ocr(tmp_path, page, *flags):
    """The page image of the result, after OCRmyPDF with the plugin."""
    import img2pdf
    import pikepdf

    png = io.BytesIO()
    page.save(png, "PNG")
    source, result = tmp_path / "in.pdf", tmp_path / "out.pdf"
    # Lossless, so the page image is compared, not JPEG noise.
    source.write_bytes(img2pdf.convert(
        png.getvalue(), layout_fun=img2pdf.get_fixed_dpi_layout_fun((300, 300))))
    subprocess.run([sys.executable, "-m", "ocrmypdf", "-q", "-l", "eng", "--output-type", "pdf",
                    "--optimize", "0", "--plugin", str(SHIM), *flags, source, result],
                   check=True)
    with pikepdf.open(result) as pdf:
        [image] = pdf.pages[0].get_images().values()
        return pikepdf.PdfImage(image).as_pil_image().convert("L"), result


def _stray_ink(page, result):
    """Pixels inked in `result` but more than 2 px away from ink in `page`."""
    from PIL import ImageChops, ImageFilter

    inked = result.point(lambda v: 255 if v < 128 else 0)
    far = page.filter(ImageFilter.MinFilter(5)).point(lambda v: 255 if v >= 128 else 0)
    return ImageChops.multiply(inked, far).histogram()[255]


def _skew(image, tmp_path):
    """Tesseract's skew of `image`, in degrees."""
    path = tmp_path / "skew.png"
    image.save(path)
    run = subprocess.run(["tesseract", str(path), "stdout", "--psm", "2", "-l", "eng"],
                         capture_output=True, text=True, check=True)
    # Tesseract prints the angle to stdout or stderr, depending on the page.
    radians = (run.stdout + run.stderr).split("Deskew angle:")[1].split()[0]
    return math.degrees(float(radians))


def test_a_slight_tilt_is_left_as_it_is(ocrmypdf, tmp_path):
    """Without the plugin, OCRmyPDF turns this page by 0.2° and moves about
    76,000 inked pixels by more than 2 px."""
    page = _page(tilt=0.2)

    result, _ = _ocr(tmp_path, page, "--deskew", "--rotate-pages")

    assert _stray_ink(page, result) == 0


def test_a_real_tilt_is_straightened(ocrmypdf, tmp_path):
    page = _page(tilt=3.0)
    assert abs(_skew(page, tmp_path)) > 2.5

    result, _ = _ocr(tmp_path, page, "--deskew", "--rotate-pages")

    assert abs(_skew(result, tmp_path)) < 0.5


@pytest.mark.parametrize("turn", [90, 180])
def test_a_turned_page_is_turned_upright_and_straightened(ocrmypdf, tmp_path, turn):
    """A turned page is drawn again after OSD, and after 90° its skew is
    measured again on that raster. The synthetic page scores just below
    OCRmyPDF's default threshold, hence the lower one."""
    page = _page(tilt=3.0, turn=turn)

    result, pdf = _ocr(tmp_path, page, "--deskew", "--rotate-pages",
                       "--rotate-pages-threshold", "2")

    text = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True,
                          check=True).stdout
    assert "00 The seller is liable" in text
    assert abs(_skew(result, tmp_path)) < 0.5
