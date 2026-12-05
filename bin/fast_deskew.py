"""OCRmyPDF plugin: `--rotate-pages` and `--deskew` at half the cost (#206).

pdf-combine loads this file next to every engine whenever it passes either
flag. It replaces three of OCRmyPDF 17.8.0's page steps; the engine's own
`get_orientation` and `get_deskew` still decide every angle.

- With `--rotate-pages`, the page is rasterized upright while OSD runs on
  the preview. Almost every page needs no turn, and then that raster is the
  one OCRmyPDF would draw next; after a turn it is drawn again, as before.
- With `--rotate-pages`, the skew angle is measured on the orientation
  preview while OSD runs on it, instead of afterwards on the full raster.
  Turning a page by 0° or 180° keeps the angle of its lines, so the angle
  holds for the raster too; after a 90° or 270° turn it is measured again
  on the raster, as before.
- A page skewed less than `DEADBAND` degrees is left as it is: rotating it
  would resample the whole page for a tilt the text layer does not notice.
- A deskewed page whose visible image becomes a JPEG is written with PNG
  compression level 1: the same pixels, written about 2.5 times faster.
"""
from __future__ import annotations

import logging
from concurrent.futures import Future, ThreadPoolExecutor

from PIL import Image, ImageColor

from ocrmypdf._pipeline import (
    calculate_image_dpi,
    get_page_square_dpi,
    should_visible_page_image_use_jpg,
)
from ocrmypdf._pipelines import _common

log = logging.getLogger(__name__)

#: Degrees. Tesseract's angle on an upright scan scatters by a few tenths of a
#: degree, and the words in `pdftotext -bbox` barely change even at 4°, so
#: half a degree keeps a wide margin (bench/ERGEBNIS.md, Nachtrag 34).
DEADBAND = 0.5

_get_orientation_correction = _common.get_orientation_correction
_rasterize = _common.rasterize
# A renamed step would make the rebinding below a silent no-op.
for _name in ("get_orientation_correction", "rasterize", "preprocess_deskew"):
    if not callable(getattr(_common, _name, None)):
        raise ImportError(f"ocrmypdf._pipelines._common has no {_name}; see issue #206")

_pool: ThreadPoolExecutor | None = None
#: Page number -> skew angle, or its measurement still running. Both calls of
#: `preprocess_deskew` for one page (unpaper's `--clean` makes two) get the
#: same angle.
_angles: dict[int, Future | float] = {}
#: Page number -> its upright raster, drawn while OSD runs.
_rasters: dict[int, Future] = {}


def _measure(image, page_context) -> float:
    engine = page_context.plugin_manager.get_ocr_engine(options=page_context.options)
    return engine.get_deskew(image, page_context.options)


def get_orientation_correction(preview, page_context) -> int:
    global _pool
    # Created in the worker that uses it, never before a fork.
    _pool = _pool or ThreadPoolExecutor()
    pageno = page_context.pageinfo.pageno
    # The arguments of OCRmyPDF's first rasterize call for an upright page.
    _rasters[pageno] = _pool.submit(
        _rasterize, page_context.origin, page_context, correction=0, remove_vectors=False
    )
    angle = None
    if page_context.options.deskew:
        angle = _pool.submit(_measure, preview, page_context)
    correction = _get_orientation_correction(preview, page_context)
    if angle is not None and correction % 180 == 0:
        _angles[pageno] = angle
    return correction


def rasterize(input_file, page_context, correction=0, output_tag="", remove_vectors=None):
    upright = _rasters.pop(page_context.pageinfo.pageno, None)
    if upright is not None:
        # Always wait: it writes the file this call would write.
        try:
            path = upright.result()
        except Exception:  # drawn again below, where an error is reported as usual
            path = None
        reusable = (input_file == page_context.origin and correction == 0
                    and output_tag == "" and remove_vectors is False)
        if path is not None and reusable:
            return path
    return _rasterize(input_file, page_context, correction=correction,
                      output_tag=output_tag, remove_vectors=remove_vectors)


def _angle(image, page_context) -> float:
    pageno = page_context.pageinfo.pageno
    angle = _angles.get(pageno)
    if angle is None:
        angle = _angles[pageno] = _measure(image, page_context)
    return angle.result() if isinstance(angle, Future) else angle


def preprocess_deskew(input_file, page_context):
    angle = _angle(input_file, page_context)
    if abs(angle) < DEADBAND:
        log.debug("deskew %.3f° is below %.1f°, page left as it is", angle, DEADBAND)
        return input_file
    output_file = page_context.get_path("pp_deskew.png")
    dpi = get_page_square_dpi(page_context, calculate_image_dpi(page_context))
    with Image.open(input_file) as im:
        deskewed = im.rotate(
            angle,
            resample=Image.Resampling.BICUBIC,
            fillcolor=ImageColor.getcolor("white", mode=im.mode),
        )
        # A JPEG visible image is encoded from this file again; a PNG one goes
        # into the PDF as written, so it keeps the default compression.
        fast = should_visible_page_image_use_jpg(page_context.pageinfo)
        deskewed.save(output_file, dpi=dpi, compress_level=1 if fast else 6)
    return output_file


_common.get_orientation_correction = get_orientation_correction
_common.rasterize = rasterize
_common.preprocess_deskew = preprocess_deskew
