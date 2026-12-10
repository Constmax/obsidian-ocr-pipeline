#!/usr/bin/env python3
"""Repaint each page's image XObjects as tiling-pattern fills, in place (issue #284).

PdfCraft selects the full-page scan image on a click beside the text, which
turns the whole page blue. It does not pick tiling patterns, so this paints
the same image through a one-tile pattern whose matrix is the CTM at the
image's `Do`: the pixels stay, the image object on the page goes. Images
inside Form XObjects are left alone (Stage 1 draws its scan on the page), and
so are stencil masks (`/ImageMask`), which paint in the current fill colour
that a pattern tile would not see.

Usage: scan_as_pattern.py <pdf>     exit 0 done, 1 failed (cause on a ❌ line)
"""
import sys

import pikepdf
from pikepdf import Name, Operator


def _concat(m, ctm):
    """`m cm` applied to `ctm`, as PDF 6-number matrices."""
    a, b, c, d, e, f = m
    A, B, C, D, E, F = ctm
    return [a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D,
            e * A + f * C + E, e * B + f * D + F]


def repaint_page(pdf, page):
    """Replace every image `Do` in the page's content; returns how many."""
    xobjects = page.Resources.get("/XObject", {})
    images = {str(k) for k, v in xobjects.items()
              if v.get("/Subtype") == "/Image" and not v.get("/ImageMask", False)}
    if not images:
        return 0
    patterns = page.Resources.get("/Pattern") or pikepdf.Dictionary()
    ctm, stack, out, count = [1, 0, 0, 1, 0, 0], [], [], 0
    for operands, op in pikepdf.parse_content_stream(page):
        name = str(op)
        if name == "q":
            stack.append(ctm)
        elif name == "Q" and stack:
            ctm = stack.pop()
        elif name == "cm":
            ctm = _concat([float(x) for x in operands], ctm)
        elif name == "Do" and str(operands[0]) in images:
            image = str(operands[0])
            key = next(f"/ScanPattern{i}" for i in range(len(patterns) + 1)
                       if f"/ScanPattern{i}" not in patterns)
            patterns[key] = pikepdf.Stream(
                pdf, f"{image} Do".encode(), Type=Name.Pattern, PatternType=1, PaintType=1,
                TilingType=1, BBox=[0, 0, 1, 1], XStep=1, YStep=1, Matrix=ctm,
                Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary({image: xobjects[image]})))
            # The image fills the unit square of the current space; so does the pattern
            # tile. q/Q keeps the pattern from becoming the fill colour of what follows.
            out += [([], Operator("q")), ([Name.Pattern], Operator("cs")),
                    ([Name(key)], Operator("scn")), ([0, 0, 1, 1], Operator("re")),
                    ([], Operator("f")), ([], Operator("Q"))]
            count += 1
            continue
        out.append((operands, op))
    if count:
        page.Resources.Pattern = patterns
        page.Contents = pdf.make_stream(pikepdf.unparse_content_stream(out))
    return count


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[-1])
        return 1
    try:
        with pikepdf.open(argv[1], allow_overwriting_input=True) as pdf:
            count = sum(repaint_page(pdf, page) for page in pdf.pages)
            pdf.save(argv[1])
    except Exception as error:  # pikepdf raises its own and OS errors alike
        print(f"❌ Cannot repaint the scan as a pattern: {error}")
        return 1
    if count == 0:
        print("⚠️  No page draws an image directly; nothing painted as a pattern")
    else:
        print(f"🎨 Scan painted as a pattern: {count} image(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
