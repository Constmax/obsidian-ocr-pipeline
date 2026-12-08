#!/usr/bin/env python3
"""Reading order of the Stage-1 text layer, measured on a hand-checked truth set.

Issue #69, docs/paddle-textlayer.md step 3. Run from the repository root, in
this order:

  VAULT_ROOT=/path/to/vault python bench/reading_order.py prepare
  python bench/reading_order.py recognize   # RapidOCR and the pinned models
  python bench/reading_order.py overlay     # images for the hand check
  python bench/reading_order.py run         # every workflow on every page
  python bench/reading_order.py score       # comparison of the workflows
  python bench/reading_order.py ablate      # order_lines with each rule off

All commands need the pinned OCRmyPDF environment (img2pdf, pikepdf).
`recognize` and the Paddle workflows also need rapidocr, onnxruntime and
OCRMYPDF_PADDLE_MODEL_DIR (docs/paddle-textlayer.md, step 2), and
`paddle-fast` also pyobjc-framework-Vision on macOS 13 or later, so `run`
starts it only when named. Every workflow runs what the plugin's "Add OCR
text layer" runs, `reprocess-raw --output --text-only` (no rotation, deskew
or downscaling, #269), with the Stage-1 venv under VENV_ROOT.

The truth (bench/reading_order_truth.json) names each source page and lists
hand-drawn regions in reading order: header, column body, footnotes, margin
notes, full-width headings and footers. It holds no page text. The truth
lines are the PP-OCRv5 lines recognized on the page image, which the pinned
models reproduce exactly. Each line belongs to the smallest region containing
its centre and is read in rows within that region. Page images, recognized
text, overlays and outputs are copyrighted course material and stay in
bench/reading-order-lauf/.

Scoring, as the plan specifies: a truth line is matched when at least half
of its 4-grams (lower-case letters, digits and § only) occur in the
workflow's `pdftotext -raw` text at one consistent offset. Ordering accuracy
is the share of matched line pairs whose extracted order agrees with the
truth. Lines with fewer than 10 such characters are too ambiguous to place
and are left out; unmatched lines and lines found more often than the truth
holds them (each further copy with at least 80 % of the 4-grams) are
reported separately. Whether the text columns are interleaved is decided on
the lines placed without ambiguity: lines whose text occurs once in the
truth and has exactly one such nearly complete copy in the extracted text.
A section where a column keeps fewer than half of its matched lines that way
(a noisy scan, a duplicated column) is checked on all its matched lines;
the report marks a page flagged only that way `*?` instead of `*` (#123).
"""
import argparse
import itertools
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from paths import BENCH, PADDLE_SRC, REPOSITORY, REPROCESS_RAW, VAULT_ROOT, stage1_env

TRUTH = BENCH / "reading_order_truth.json"
RUN_DIR = BENCH / "reading-order-lauf"
VERIFY_PAGES = REPOSITORY / "bin" / "verify_pages.py"

GRAM = 4
MIN_CHARS = 10
MIN_COVERAGE = 0.5
#: A second copy counts as a duplicate only when it is nearly complete;
#: lines sharing a phrase ("eine lange erste/zweite Zeile") reach half.
DUPLICATE_COVERAGE = 0.8
#: Interleaving is decided on the unambiguously placed lines only while every
#: column of a section keeps at least this share of its matched lines.
MIN_DECIDED = 0.5
MIN_PAGE_CHARS = 50  # B5 default of reprocess-raw

ROLES = {"header", "heading", "body", "footnote", "note", "footer"}
COLUMN_ROLES = {"body", "footnote", "note"}

#: The plugin's command line per page, `reprocess-raw <page> --output <out>
#: --text-only`, with these engine flags. The fast mode needs Apple Vision
#: (macOS); it is what the plugin's Automatic runs there. Until #270 these were
#: named `unsplit-*` and compared with split workflows.
WORKFLOWS = {
    "apple": ["--engine", "apple"],
    "tesseract": ["--engine", "tesseract"],
    "paddle": ["--engine", "paddle", "--paddle-mode", "accurate"],
    "paddle-fast": ["--engine", "paddle", "--paddle-mode", "fast"],
}
#: Workflows `run` starts only when named, because they need Apple Vision.
OPT_IN_WORKFLOWS = ("paddle-fast",)
DEFAULT_WORKFLOWS = [name for name in WORKFLOWS if name not in OPT_IN_WORKFLOWS]
#: Line orders computed from the truth lines without OCRmyPDF, for reference.
LINE_ORDERS = ("rapidocr-order", "order_lines")


# ── Truth ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class TruthLine:
    order: int
    text: str
    key: str
    role: str
    column: str | None
    section: int
    full_width: bool
    polygon: tuple


def load_truth(path=TRUTH):
    pages = json.loads(Path(path).read_text(encoding="utf-8"))["pages"]
    for page in pages:
        two_column = any(region.get("column") for region in page["regions"])
        for region in page["regions"]:
            role, column = region["role"], region.get("column")
            if role not in ROLES:
                raise ValueError(f"{page['id']}: unknown role {role!r}")
            if column not in (None, "L", "R"):
                raise ValueError(f"{page['id']}: column must be L or R, not {column!r}")
            if two_column and (role in COLUMN_ROLES) != bool(column):
                raise ValueError(
                    f"{page['id']}: on a two-column page {role} regions "
                    f"{'need' if role in COLUMN_ROLES else 'take no'} column")
    return pages


def normalize(text):
    """Lower-case letters, digits and § only: what every engine can agree on."""
    text = unicodedata.normalize("NFKC", text).lower()
    return "".join(c for c in text if c.isalnum() or c == "§")


def _midpoint(points):
    return (sum(x for x, _ in points) / len(points), sum(y for _, y in points) / len(points))


def _thickness(polygon):
    """Line height of a quadrilateral: its area over its length."""
    by_x = sorted(polygon)
    (ax, ay), (bx, by) = _midpoint(by_x[:2]), _midpoint(by_x[2:])
    length = math.hypot(bx - ax, by - ay) or 1.0
    cx, cy = _midpoint(polygon)
    ring = sorted(polygon, key=lambda p: math.atan2(p[1] - cy, p[0] - cx))
    area = abs(sum(x0 * y1 - x1 * y0
                   for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]))) / 2
    return area / length


def read_rows(lines):
    """Lines of one region in rows, top to bottom, each row left to right.

    A row is keyed by the height of the line's left end, so long lines on a
    skewed page do not swallow their neighbours.
    """
    measured = []
    for line in lines:
        points = sorted(tuple(p) for p in line["polygon"])
        left_y = (points[0][1] + points[1][1]) / 2
        measured.append((left_y, points[0][0], _thickness(points), line))
    measured.sort(key=lambda m: (m[0], m[1]))
    rows = []
    for m in measured:
        if rows and abs(m[0] - rows[-1][0][0]) <= 0.4 * min(m[2], rows[-1][0][2]):
            rows[-1].append(m)
        else:
            rows.append([m])
    return [m[3] for row in rows for m in sorted(row, key=lambda m: m[1])]


def truth_lines(regions, lines, width, height):
    """(truth lines in reading order, indices of lines outside every region)."""
    two_column = any(region.get("column") for region in regions)
    members = defaultdict(list)
    unassigned = []
    for i, line in enumerate(lines):
        if len(line["polygon"]) != 4 or not line["text"].strip():
            continue
        cx, cy = _midpoint([tuple(p) for p in line["polygon"]])
        cx, cy = cx / width * 1000, cy / height * 1000
        containing = [k for k, region in enumerate(regions)
                      if region["box"][0] <= cx <= region["box"][2]
                      and region["box"][1] <= cy <= region["box"][3]]
        if not containing:
            unassigned.append(i)
            continue
        smallest = min(containing, key=lambda k: (
            (regions[k]["box"][2] - regions[k]["box"][0])
            * (regions[k]["box"][3] - regions[k]["box"][1]), k))
        members[smallest].append(line)
    truth = []
    for k, region in enumerate(regions):
        column = region.get("column")
        section = sum(1 for earlier in regions[:k] if not earlier.get("column"))
        for line in read_rows(members[k]):
            truth.append(TruthLine(len(truth), line["text"], normalize(line["text"]),
                                   region["role"], column, section,
                                   two_column and not column,
                                   tuple(tuple(p) for p in line["polygon"])))
    return truth, unassigned


# ── Matching and metrics ───────────────────────────────────────────────────


def gram_index(text, k=GRAM):
    index = defaultdict(list)
    for i in range(len(text) - k + 1):
        index[text[i:i + k]].append(i)
    return index


def occurrences(needle, index, k=GRAM, min_coverage=MIN_COVERAGE):
    """[(start, coverage)] of approximate occurrences of `needle`, best first.

    Every shared k-gram votes for an offset; a window of offsets within a
    tenth of the needle's length counts the distinct needle k-grams it holds.
    Occurrences closer than half the needle's length are one occurrence.
    """
    total = len(needle) - k + 1
    if total < 1:
        return []
    hits = sorted((p - i, i) for i in range(total) for p in index.get(needle[i:i + k], ()))
    slack = max(3, len(needle) // 10)
    windows, counts, end = [], Counter(), 0
    for start in range(len(hits)):
        while end < len(hits) and hits[end][0] - hits[start][0] <= slack:
            counts[hits[end][1]] += 1
            end += 1
        windows.append((len(counts) / total, hits[(start + end - 1) // 2][0]))
        counts[hits[start][1]] -= 1
        if not counts[hits[start][1]]:
            del counts[hits[start][1]]
    windows.sort(key=lambda w: (-w[0], w[1]))
    found = []
    for coverage, offset in windows:
        if coverage < min_coverage:
            break
        if all(abs(offset - other) > len(needle) // 2 for other, _ in found):
            found.append((offset, coverage))
    return found


def precedence(positions, orders=None):
    """Share of line pairs whose extracted order agrees with the truth order."""
    matched = sorted(positions if orders is None else set(orders) & set(positions))
    pairs = list(itertools.combinations(matched, 2))
    if not pairs:
        return None
    return sum(positions[a] < positions[b] for a, b in pairs) / len(pairs)


def score_page(truth, extracted):
    haystack = normalize(extracted)
    index = gram_index(haystack)
    eligible = [line for line in truth if len(line.key) >= MIN_CHARS]
    groups = defaultdict(list)
    for line in eligible:
        groups[line.key].append(line)
    positions, duplicated, unmatched = {}, [], []
    # Lines placed without ambiguity: the key occurs once in the truth, the
    # text holds one nearly complete copy of it, and the line sits there
    # (issue #115). Copies inside text already claimed by a longer line count
    # too, so a short line whose text a longer line repeats never decides.
    unique = set()
    # Longer lines claim their text first: a short line that also occurs inside
    # a longer line (a citation repeated in a footnote) must not take its place.
    claimed = []
    for key, members in sorted(groups.items(), key=lambda item: -len(item[0])):
        candidates = occurrences(key, index)
        found = [(offset, coverage) for offset, coverage in candidates
                 if all(min(offset + len(key), end) - max(offset, start) <= len(key) // 2
                        for start, end in claimed)]
        if sum(coverage >= DUPLICATE_COVERAGE for _, coverage in found) > len(members):
            duplicated.extend(members)
        used = sorted(found[:len(members)])
        for line, (offset, _) in zip(members, used):
            positions[line.order] = offset
            claimed.append((offset, offset + len(key)))
        unmatched.extend(members[len(used):])
        complete = [offset for offset, coverage in candidates if coverage >= DUPLICATE_COVERAGE]
        if len(members) == 1 and complete == [positions.get(members[0].order)]:
            unique.add(members[0].order)

    by_order = {line.order: line for line in truth}
    sections = defaultdict(list)
    for order, offset in positions.items():
        line = by_order[order]
        if line.column and line.role in ("body", "footnote"):
            sections[line.section].append((offset, line.column, order in unique))
    # A repeated key (the same citation twice, a line fallen apart into words
    # that recur elsewhere) is handed out in text order and can land in the
    # other column; one such line fakes two column switches. Its order still
    # counts for accuracy, but interleaving is decided on the unique lines.
    # When a column has too few of them (a noisy scan below the 80 % bound, a
    # column emitted twice), the unique lines cannot tell, and the section is
    # checked on all its matched lines as before: a false alarm is possible
    # there, a missed interleaving is not.
    interleaved = fallback = interleaved_fallback = 0
    for items in sections.values():
        decided = [item for item in items if item[2]]
        through_fallback = any(
            sum(item[2] for item in items if item[1] == column)
            < MIN_DECIDED * sum(item[1] == column for item in items)
            for column in {item[1] for item in items})
        if through_fallback:
            decided = items
            fallback += 1
        labels = [column for _, column, _ in sorted(decided)]
        runs = 1 + sum(a != b for a, b in zip(labels, labels[1:]))
        if len(set(labels)) == 2 and (runs > 2 or labels[0] == "R"):
            interleaved += 1
            interleaved_fallback += through_fallback

    # A full-width line is misplaced when it swaps places with a column line;
    # the order among header lines is no column assignment.
    full = [line for line in eligible if line.full_width]
    column_positions = [(order, offset) for order, offset in positions.items()
                        if by_order[order].column]
    misplaced = [
        line for line in full if line.order in positions and any(
            (line.order < other) != (positions[line.order] < offset)
            for other, offset in column_positions)
    ]
    return {
        "lines": len(truth),
        "eligible": len(eligible),
        "matched": len(positions),
        "unmatched": len(unmatched),
        "duplicated": len(duplicated),
        "accuracy": precedence(positions),
        "interleaved_sections": interleaved,
        "fallback_sections": fallback,
        # Interleaved sections decided on all lines: possibly a false alarm (#123).
        "interleaved_fallback_sections": interleaved_fallback,
        "full_width": len(full),
        "full_width_unmatched": sum(line.full_width for line in unmatched),
        "full_width_duplicated": sum(line.full_width for line in duplicated),
        "full_width_misplaced": len(misplaced),
        "positions": positions,
    }


def summarize(pages):
    """Aggregate per-page scores of one workflow."""
    accuracies = [p["accuracy"] for p in pages.values() if p["accuracy"] is not None]
    common = [p["common_accuracy"] for p in pages.values()
              if p.get("common_accuracy") is not None]
    total = lambda key: sum(p[key] for p in pages.values())
    return {
        "pages": len(pages),
        "median": statistics.median(accuracies) if accuracies else None,
        "mean": statistics.fmean(accuracies) if accuracies else None,
        "min": min(accuracies) if accuracies else None,
        "median_common": statistics.median(common) if common else None,
        "interleaved_pages": sum(p["interleaved_sections"] > 0 for p in pages.values()),
        # Of those, pages flagged only through the fallback (#123).
        "interleaved_fallback_pages": sum(
            0 < p["interleaved_sections"] == p.get("interleaved_fallback_sections", 0)
            for p in pages.values()),
        "full_width": total("full_width"),
        "full_width_misplaced": total("full_width_misplaced"),
        "full_width_duplicated": total("full_width_duplicated"),
        "full_width_unmatched": total("full_width_unmatched"),
        "eligible": total("eligible"),
        "unmatched": total("unmatched"),
        "duplicated": total("duplicated"),
    }


# ── Commands ───────────────────────────────────────────────────────────────


def _pages_dir(args):
    return args.run_dir / "pages"


def prepare(args):
    """Page images (300 dpi, grey, A4 height) and image-only PDFs of them."""
    import img2pdf

    target = _pages_dir(args)
    target.mkdir(parents=True, exist_ok=True)
    for spec in load_truth(args.truth):
        png, pdf = target / f"{spec['id']}.png", target / f"{spec['id']}.pdf"
        if not png.exists():
            with tempfile.TemporaryDirectory() as tmp:
                subprocess.run(["pdftoppm", "-gray", "-png", "-scale-to", "3508",
                                "-f", str(spec["page"]), "-l", str(spec["page"]), "-singlefile",
                                str(VAULT_ROOT / spec["source"]), f"{tmp}/page"], check=True)
                shutil.move(f"{tmp}/page.png", png)
        if not pdf.exists():
            pdf.write_bytes(img2pdf.convert(
                str(png), layout_fun=img2pdf.get_fixed_dpi_layout_fun((300, 300))))
        print(spec["id"], "ok")


def recognize(args):
    """PP-OCRv5 lines of every page image: the text of the truth lines."""
    sys.path.insert(0, str(PADDLE_SRC))
    from dataclasses import asdict

    from ocrmypdf_paddle import runtime

    problems = runtime.missing_runtime() + runtime.check_models(runtime.model_dir())
    if problems:
        raise SystemExit("PaddleOCR is not ready:\n  " + "\n  ".join(problems))
    recognizer = runtime.Recognizer()
    target = args.run_dir / "truth-lines"
    target.mkdir(parents=True, exist_ok=True)
    for spec in load_truth(args.truth):
        started = time.monotonic()
        page = recognizer.recognize(_pages_dir(args) / f"{spec['id']}.png")
        record = {"width": page.width, "height": page.height,
                  "lines": [asdict(line) for line in page.lines]}
        (target / f"{spec['id']}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{spec['id']} {len(page.lines)} lines {time.monotonic() - started:.1f} s")


def _recognized(args, page_id):
    path = args.run_dir / "truth-lines" / f"{page_id}.json"
    return json.loads(path.read_text(encoding="utf-8"))


COLORS = {"header": (120, 120, 120), "heading": (200, 0, 160), "body": (0, 90, 220),
          "footnote": (0, 150, 150), "note": (230, 120, 0), "footer": (120, 120, 120)}


def overlay(args):
    """Regions and numbered truth lines on the page, in two halves per page."""
    from PIL import Image, ImageDraw

    target = args.run_dir / "overlay"
    target.mkdir(parents=True, exist_ok=True)
    only = set(args.pages or [])
    for spec in load_truth(args.truth):
        if only and spec["id"] not in only:
            continue
        record = _recognized(args, spec["id"])
        width, height = record["width"], record["height"]
        truth, unassigned = truth_lines(spec["regions"], record["lines"], width, height)
        image = Image.open(_pages_dir(args) / f"{spec['id']}.png").convert("RGB")
        draw = ImageDraw.Draw(image)
        # Grid in thousandths, for drawing region boxes by eye.
        for step in range(0, 1001, 25):
            shade = (150, 200, 150) if step % 100 == 0 else (215, 235, 215)
            x, y = step * width / 1000, step * height / 1000
            draw.line((x, 0, x, height), fill=shade, width=3 if step % 100 == 0 else 1)
            draw.line((0, y, width, y), fill=shade, width=3 if step % 100 == 0 else 1)
            if step % 100 == 0:
                draw.text((x + 6, 6), str(step), fill=(0, 120, 0))
                draw.text((6, y + 6), str(step), fill=(0, 120, 0))
        for k, region in enumerate(spec["regions"]):
            x0, y0, x1, y1 = region["box"]
            box = (x0 * width / 1000, y0 * height / 1000, x1 * width / 1000, y1 * height / 1000)
            color = COLORS[region["role"]]
            draw.rectangle(box, outline=color, width=6)
            draw.text((box[0] + 8, box[1] + 4),
                      f"R{k} {region['role']} {region.get('column') or ''}", fill=color)
        for line in truth:
            color = COLORS[line.role]
            draw.polygon(line.polygon, outline=color)
            x, y = min(line.polygon)
            draw.rectangle((x - 70, y, x - 4, y + 26), fill=(255, 255, 255))
            draw.text((x - 68, y + 2), str(line.order), fill=(220, 0, 0))
        for i in unassigned:
            draw.polygon([tuple(p) for p in record["lines"][i]["polygon"]],
                         outline=(255, 0, 0), width=5)
        scaled = image.resize((width // 2, height // 2))
        scaled.crop((0, 0, width // 2, height // 4 + 40)).save(target / f"{spec['id']}-top.png")
        scaled.crop((0, height // 4 - 40, width // 2, height // 2)).save(
            target / f"{spec['id']}-bottom.png")
        print(f"{spec['id']}: {len(truth)} truth lines, {len(unassigned)} outside every region")


def _log(args, name):
    return open(args.run_dir / "runs" / f"{name}.log", "a", encoding="utf-8")


def run(args):
    specs = load_truth(args.truth)
    pages = _pages_dir(args)
    for name in args.workflows or DEFAULT_WORKFLOWS:
        out = args.run_dir / "runs" / name
        out.mkdir(parents=True, exist_ok=True)
        started = time.monotonic()
        if name not in WORKFLOWS:
            raise SystemExit(f"unknown workflow {name}")
        for spec in specs:
            _run_plugin(args, name, WORKFLOWS[name], pages / f"{spec['id']}.pdf", out)
        print(f"{name}: {time.monotonic() - started:.0f} s")


def _run_plugin(args, name, flags, source, out):
    """One page through `reprocess-raw --output --text-only`, as the plugin runs it.

    `--min-chars 0`: `score` checks B5 itself, so a failing page still leaves
    its output for scoring."""
    env = stage1_env(args.run_dir)
    env["OCRMYPDF_PADDLE_DEBUG_DIR"] = str(out / "debug" / source.stem)
    target = out / source.name
    target.unlink(missing_ok=True)
    with _log(args, name) as log:
        log.write(f"== {source.name}\n")
        log.flush()
        started = time.monotonic()
        subprocess.run(["bash", str(REPROCESS_RAW), str(source), "--output", str(target),
                        "--text-only", "--min-chars", "0", *flags],
                       env=env, stdout=log, stderr=subprocess.STDOUT)
        log.write(f"seconds {time.monotonic() - started:.1f}\n")


def _pdftotext(pdf):
    return subprocess.run(["pdftotext", "-raw", str(pdf), "-"], capture_output=True, text=True,
                          check=True).stdout


def page_checks(pdf, python):
    """Problems with one output page: page count and B5 text coverage."""
    problems = []
    info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    pages = re.search(r"^Pages:\s+(\d+)", info, re.M)
    if not pages or pages.group(1) != "1":
        problems.append(f"{pages.group(1) if pages else 'no'} pages instead of 1")
    verify = subprocess.run([python, str(VERIFY_PAGES), str(pdf),
                             "--min-chars", str(MIN_PAGE_CHARS)], capture_output=True, text=True)
    if verify.returncode:
        problems.append(f"B5: fewer than {MIN_PAGE_CHARS} characters")
    return problems


def _text_lines(record):
    from ocrmypdf_paddle.hocr import TextLine
    return [TextLine(line["text"], tuple(tuple(p) for p in line["polygon"]), line["confidence"])
            for line in record["lines"]]


def _ordered_text(record):
    from ocrmypdf_paddle.ordering import order_lines
    ordered = order_lines(_text_lines(record), record["width"], record["height"])
    return "\n".join(line.text for line in ordered)


def _line_orders(record):
    orders = {"rapidocr-order": "\n".join(line["text"] for line in record["lines"])}
    try:
        sys.path.insert(0, str(PADDLE_SRC))
        orders["order_lines"] = _ordered_text(record)
    except ImportError:
        pass
    return orders


def ablations(ordering):
    """The rules of order_lines that `ablate` switches off one at a time (#273).

    Each maps names in ocrmypdf_paddle.ordering to stand-ins that skip the
    rule. Not every rule is separable this way: the gutter search, the
    gutter notes of _sections and the visual rows are the frame the others
    work in and stay on.
    """
    measure, column_bands = ordering._measure, ordering._column_bands
    return {
        "deskew": {"_skew": lambda polygons: 0.0},
        "upright retry": {
            "_measure": lambda lines, width, height, deskew=True: measure(lines, width, height)},
        "header/footer bands": {"_bands": lambda boxes, height, h: ([], list(boxes), [])},
        # Leading footer rows go back to the columns: run without a footer,
        # then hand the footer back as _bands cut it.
        "footer rows to columns": {
            "_column_bands": lambda boxes, header, body, footer, *rest:
                column_bands(boxes, header, body, [], *rest)[:2] + (footer,)},
        "header growth": {"_core_gaps": lambda boxes, h: []},
        "one-column footnotes": {"_footnotes": lambda *args: False},
        "margin notes": {"_column": lambda boxes, h: ordering._rows(boxes, h)},
    }


def ablate(args):
    """Score order_lines on the truth lines with each rule switched off.

    Offline and in seconds: no OCRmyPDF run, only `recognize`'s truth lines.
    A rule whose removal changes no page is a candidate for deletion (#273).
    The truth lines come from the page images `prepare` wrote; the plugin
    path reads the pages as scanned (#269).
    """
    from unittest import mock

    sys.path.insert(0, str(PADDLE_SRC))
    from ocrmypdf_paddle import ordering

    pages = []
    for spec in load_truth(args.truth):
        record = _recognized(args, spec["id"])
        truth, _ = truth_lines(spec["regions"], record["lines"], record["width"],
                               record["height"])
        text = _ordered_text(record)
        pages.append((spec["id"], record, truth, text, score_page(truth, text)))

    print("| Rule switched off | Pages changed | Better | Worse | Median | Interleaved pages |")
    print("|---|---:|---:|---:|---:|---:|")
    baseline = summarize({page_id: scores for page_id, _, _, _, scores in pages})
    print(f"| (none) | – | – | – | {_percent(baseline['median'])} | "
          f"{_interleaved(baseline)} |")
    changes = {}
    for rule, stand_ins in ablations(ordering).items():
        results, changed = {}, []
        with mock.patch.multiple(ordering, **stand_ins):
            for page_id, record, truth, text, scores in pages:
                other = _ordered_text(record)
                results[page_id] = score_page(truth, other) if other != text else scores
                if other != text:
                    new, old = results[page_id]["accuracy"], scores["accuracy"]
                    changed.append((page_id, None if None in (new, old) else new - old))
        s = summarize(results)
        better = sum(delta is not None and delta > 0 for _, delta in changed)
        worse = sum(delta is not None and delta < 0 for _, delta in changed)
        print(f"| {rule} | {len(changed)} | {better} | {worse} | {_percent(s['median'])} | "
              f"{_interleaved(s)} |")
        changes[rule] = changed
    print()
    for rule, changed in changes.items():
        if changed:
            print(f"- {rule}: " + ", ".join(
                f"{page_id} {'changed' if delta is None else f'{delta:+.1%}'}"
                for page_id, delta in changed))


def _percent(value):
    return "–" if value is None else f"{value:.1%}"


def _mark(page):
    """`*` for an interleaved page, `*?` when only the fallback says so (#123)."""
    if not page["interleaved_sections"]:
        return ""
    return "*?" if page["interleaved_sections"] == page["interleaved_fallback_sections"] else "*"


def _interleaved(summary):
    """Interleaved pages, with those flagged only through the fallback, e.g. `3 (1?)`."""
    doubtful = summary["interleaved_fallback_pages"]
    return f"{summary['interleaved_pages']}" + (f" ({doubtful}?)" if doubtful else "")


def score(args):
    specs = load_truth(args.truth)
    names = [name for name in WORKFLOWS if (args.run_dir / "runs" / name).is_dir()]
    results = defaultdict(dict)
    checks = defaultdict(dict)
    sizes = defaultdict(dict)
    for spec in specs:
        page_id = spec["id"]
        record = _recognized(args, page_id)
        truth, unassigned = truth_lines(spec["regions"], record["lines"], record["width"],
                                        record["height"])
        if unassigned:
            raise SystemExit(f"{page_id}: {len(unassigned)} recognized lines lie outside "
                             "every region; fix the truth and check the overlay again")
        texts = {}
        for name in names:
            pdf = args.run_dir / "runs" / name / f"{page_id}.pdf"
            if pdf.exists():
                texts[name] = _pdftotext(pdf)
                checks[name][page_id] = page_checks(pdf, args.python)
                sizes[name][page_id] = pdf.stat().st_size
            else:
                checks[name][page_id] = ["no output"]
        texts.update(_line_orders(record))
        for name, text in texts.items():
            results[name][page_id] = score_page(truth, text)
        common = set.intersection(*(set(results[name][page_id]["positions"])
                                    for name in texts))
        for name in texts:
            page = results[name][page_id]
            page["common_accuracy"] = precedence(page["positions"], common)

    summaries = {name: summarize(pages) for name, pages in results.items()}

    print("| Workflow | Pages | Median | Mean | Min | Median (common lines) | Interleaved "
          "pages | Full-width misplaced / duplicated / not found | Unmatched | Duplicated | "
          "Page checks failed | Output size |")
    print("|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|")
    for name, s in summaries.items():
        failed = sum(bool(p) for p in checks.get(name, {}).values())
        size = sum(sizes[name].values()) / 1024 ** 2 if sizes.get(name) else None
        print(f"| `{name}` | {s['pages']} | {_percent(s['median'])} | {_percent(s['mean'])} | "
              f"{_percent(s['min'])} | {_percent(s['median_common'])} | "
              f"{_interleaved(s)} | {s['full_width_misplaced']} / "
              f"{s['full_width_duplicated']} / {s['full_width_unmatched']} of {s['full_width']} | "
              f"{s['unmatched']} of {s['eligible']} | {s['duplicated']} | "
              f"{failed if name in checks else '–'} | "
              f"{'–' if size is None else f'{size:.1f} MB'} |")
    print()
    print("| Page | Layout | " + " | ".join(f"`{name}`" for name in results) + " |")
    print("|---|---|" + "---:|" * len(results))
    for spec in specs:
        cells = []
        for name in results:
            page = results[name].get(spec["id"])
            if page is None:
                cells.append("–")
                continue
            mark = _mark(page)
            cells.append(f"{_percent(page['accuracy'])}{mark}")
        print(f"| {spec['id']} | {spec['layout']} | " + " | ".join(cells) + " |")

    report = {
        "summaries": summaries,
        "checks": checks, "sizes": sizes,
        "pages": {name: {page: {k: v for k, v in scores.items() if k != "positions"}
                         for page, scores in pages.items()}
                  for name, pages in results.items()},
    }
    (args.run_dir / "score.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--run-dir", type=Path, default=RUN_DIR)
    parser.add_argument("--truth", type=Path, default=TRUTH,
                        help="truth set (default: %(default)s); give each set its own --run-dir")
    parser.add_argument("--python", default=sys.executable,
                        help="Python of the OCRmyPDF environment (default: this one)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare")
    commands.add_parser("recognize")
    overlay_parser = commands.add_parser("overlay")
    overlay_parser.add_argument("pages", nargs="*")
    run_parser = commands.add_parser("run")
    run_parser.add_argument("workflows", nargs="*", metavar="WORKFLOW",
                            help=f"default: {', '.join(DEFAULT_WORKFLOWS)}; also "
                                 f"{', '.join(OPT_IN_WORKFLOWS)} (Apple Vision)")
    commands.add_parser("score")
    commands.add_parser("ablate")
    args = parser.parse_args(argv)
    {"prepare": prepare, "recognize": recognize, "overlay": overlay, "run": run,
     "score": score, "ablate": ablate}[args.command](args)


if __name__ == "__main__":
    main()
