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


def _scan(path, content=None):
    """One page like Stage 1 writes it: a scan image under nested cm, a visible label."""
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
    stencil = pikepdf.Stream(pdf, zlib.compress(bytes([0x0F] * 20)), Type=pikepdf.Name.XObject,
                             Subtype=pikepdf.Name.Image, Width=8, Height=20, ImageMask=True,
                             BitsPerComponent=1, Filter=pikepdf.Name.FlateDecode)
    page.Resources.XObject.Mask = stencil
    page.Contents = pdf.make_stream(content or (
        b"q 0.5 0 0 0.5 30 20 cm q 1100 0 0 1500 0 0 cm /Im0 Do Q Q\n"
        b"BT /F1 24 Tf 100 700 Td (Label) Tj ET\n"))
    pdf.save(path)


def _drawn_images(path):
    with pikepdf.open(path) as pdf:
        page = pdf.pages[0]
        images = {str(k) for k, v in page.Resources.XObject.items()
                  if v.Subtype == "/Image" and not v.get("/ImageMask", False)}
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


@needs_poppler
@pytest.mark.parametrize("content", [
    # The scan outside q/Q: later fills without a colour must stay black.
    b"200 0 0 300 50 100 cm /Im0 Do\n0 0 1 1 re f\n",
    # A stencil mask paints in the current fill colour, which a pattern tile would lose.
    b"1 0 0 rg q 100 0 0 250 400 400 cm /Mask Do Q q 300 0 0 400 50 50 cm /Im0 Do Q\n",
], ids=["image-outside-q", "coloured-stencil"])
def test_the_graphics_around_the_scan_render_unchanged(tmp_path, content):
    scan = tmp_path / "scan.pdf"
    _scan(scan, content)
    before = _render(scan, tmp_path / "before")

    assert _run(scan).returncode == 0

    after = _render(scan, tmp_path / "after")
    differing = sum(a != b for a, b in zip(before, after))
    assert differing / len(before) < 0.01, f"{differing} of {len(before)} bytes differ"
    assert _drawn_images(scan) == []


def test_a_page_without_a_page_level_image_gets_a_warning(tmp_path):
    scan = tmp_path / "scan.pdf"
    _scan(scan, b"BT /F1 24 Tf 100 700 Td (Label) Tj ET\n")

    result = _run(scan)

    assert result.returncode == 0
    assert "⚠️" in result.stdout, result.stdout
