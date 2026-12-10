"""scan_as_pattern.py repaints a page's images as pattern fills (issue #284).

PdfCraft selects the full-page scan image on a click beside the text; it does
not pick tiling patterns. The repaint must keep the page's pixels and its
text layer. Needs pikepdf and poppler (pdftoppm, pdftotext): runs in the
ocrmypdf CI job (`make test-ocrmypdf`), skips elsewhere.
"""
import shutil
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

pikepdf = pytest.importorskip("pikepdf")

SCRIPT = Path(__file__).resolve().parent.parent / "scan_as_pattern.py"
needs_poppler = pytest.mark.skipif(not shutil.which("pdftoppm"), reason="poppler not installed")


def _scan(path):
    """One A4 page like Stage 1 writes it: a scan image under nested cm, a visible label."""
    pdf = pikepdf.new()
    # A 60x80 gray image with a dark diagonal band, so a shifted repaint shows.
    pixels = bytes(40 if abs(x - y * 0.75) < 6 else 230 for y in range(80) for x in range(60))
    image = pikepdf.Stream(pdf, zlib.compress(pixels), Type=pikepdf.Name.XObject,
                           Subtype=pikepdf.Name.Image, Width=60, Height=80,
                           ColorSpace=pikepdf.Name.DeviceGray, BitsPerComponent=8,
                           Filter=pikepdf.Name.FlateDecode)
    font = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                              BaseFont=pikepdf.Name.Helvetica)
    page = pdf.add_blank_page(page_size=(600, 800))
    page.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=image),
                                        Font=pikepdf.Dictionary(F1=font))
    page.Contents = pdf.make_stream(
        b"q 0.5 0 0 0.5 0 0 cm q 1200 0 0 1600 0 0 cm /Im0 Do Q Q\n"
        b"BT /F1 24 Tf 100 700 Td (Label) Tj ET\n")
    pdf.save(path)


def _drawn_images(path):
    with pikepdf.open(path) as pdf:
        page = pdf.pages[0]
        images = {str(k) for k, v in page.Resources.XObject.items() if v.Subtype == "/Image"}
        return [str(ops[0]) for ops, op in pikepdf.parse_content_stream(page)
                if str(op) == "Do" and str(ops[0]) in images]


def _run(path):
    return subprocess.run([sys.executable, str(SCRIPT), str(path)],
                          capture_output=True, text=True, timeout=60)


def _render(path, out):
    subprocess.run(["pdftoppm", "-r", "36", "-gray", "-singlefile", str(path), str(out)], check=True)
    return Path(f"{out}.pgm").read_bytes()


def test_the_page_draws_no_image_object_after_the_repaint(tmp_path):
    scan = tmp_path / "scan.pdf"
    _scan(scan)
    assert _drawn_images(scan) == ["/Im0"]

    result = _run(scan)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _drawn_images(scan) == []


@needs_poppler
def test_the_repaint_keeps_pixels_and_text(tmp_path):
    scan = tmp_path / "scan.pdf"
    _scan(scan)
    before = _render(scan, tmp_path / "before")
    text_before = subprocess.run(["pdftotext", str(scan), "-"], capture_output=True, text=True).stdout

    assert _run(scan).returncode == 0

    after = _render(scan, tmp_path / "after")
    assert len(after) == len(before)
    differing = sum(a != b for a, b in zip(before, after))
    assert differing / len(before) < 0.01, f"{differing} of {len(before)} bytes differ"
    assert subprocess.run(["pdftotext", str(scan), "-"], capture_output=True, text=True).stdout == text_before
