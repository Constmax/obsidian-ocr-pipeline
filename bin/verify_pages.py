#!/usr/bin/env python3
"""verify_pages.py — the B5 gate: a per-page character floor.

    verify_pages.py <pdf> [--min-chars N] [--allow-pages LIST]

Exits 1 and names every page below the floor on stderr
(docs/cli-contract.md, "B5 short pages"), else 0. reprocess-raw runs it on a
result before it replaces or publishes anything, and with --min-chars 1 on
the source to tell whether every page already has text.

A document-wide average can hide one textless page inside an otherwise fine
document; that corrupted fourteen files on 2026-07-06
(docs/BUGREPORT-2026-07-06-split-merge.md, B5). Dependencies: pikepdf (the
page count for --allow-pages) and pdftotext.
"""
import argparse
import subprocess
import sys

import pikepdf


def verify_all_pages(pdf_path: str, min_chars: int = 50, allow_pages: set = None) -> list:
    """(page_num, char_count) of every page below min_chars, except allow_pages.

    allow_pages is the exemption for known pages without body text (cover
    sheets, diagrams). An empty list means the whole document passes.
    """
    allow_pages = allow_pages or set()
    result = subprocess.run(
        ["pdftotext", "-raw", pdf_path, "-"],
        # Without its text, every page would pass for one with text.
        capture_output=True, text=True, timeout=60, check=True
    )
    pages_text = result.stdout.split("\x0c")
    if pages_text and not pages_text[-1].strip():
        pages_text.pop()

    failing = []
    for i, txt in enumerate(pages_text, start=1):
        if i in allow_pages:
            continue
        n = len(txt.strip())
        if n < min_chars:
            failing.append((i, n))
    return failing


def parse_pages(s: str, mx: int) -> set:
    """Parse '3,5-9,12' into a set of page numbers between 1 and mx."""
    r = set()
    for part in s.split(","):
        part = part.strip()
        if "-" in part:
            lo, hi = part.split("-", 1)
            r.update(p for p in range(int(lo), int(hi) + 1) if 1 <= p <= mx)
        elif 1 <= int(part) <= mx:
            r.add(int(part))
    return r


def main():
    p = argparse.ArgumentParser(description="Per-page character floor (B5 gate)")
    p.add_argument("input")
    p.add_argument("--min-chars", type=int, default=50)
    p.add_argument("--allow-pages", type=str, default="",
                   help="Pages exempt from the floor, e.g. '1,5-7' (known cover/diagram pages)")
    args = p.parse_args()

    mx = len(pikepdf.Pdf.open(args.input).pages)
    allow = parse_pages(args.allow_pages, mx) if args.allow_pages else set()
    failing = verify_all_pages(args.input, min_chars=args.min_chars, allow_pages=allow)
    for pn, n in failing:
        print(f"   🗑️  Page {pn}: only {n} characters (min: {args.min_chars})", file=sys.stderr)
    sys.exit(1 if failing else 0)


if __name__ == "__main__":
    main()
