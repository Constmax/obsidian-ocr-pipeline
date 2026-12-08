"""Truth construction, matching, metrics and gate of bench/reading_order.py.

Pure: no OCR, no vault, no OCRmyPDF.
"""

import json
import math
import sys
import types
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import reading_order as ro  # noqa: E402


def region(role, box, column=None):
    spec = {"role": role, "box": box}
    if column:
        spec["column"] = column
    return spec


def line(text, x0, y0, x1, y1):
    return {"text": text, "polygon": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


def truth(*texts, role="body", column=None, section=0, full_width=False):
    return [ro.TruthLine(i, text, ro.normalize(text), role, column, section, full_width, ())
            for i, text in enumerate(texts)]


# ── Normalization and matching ─────────────────────────────────────────────


def test_normalize_keeps_letters_digits_and_section_sign():
    assert ro.normalize("§ 823 Abs. 1 BGB – Straße, ÄÖÜ!") == "§823abs1bgbstraßeäöü"
    assert ro.normalize("ﬁnden") == "finden"  # NFKC ligature


def test_exact_and_noisy_occurrences_are_found():
    haystack = ro.normalize("Vorher steht etwas. Der Anspruch aus § 280 Abs. 1 BGB besteht. Ende")
    index = ro.gram_index(haystack)
    exact = ro.occurrences(ro.normalize("Der Anspruch aus § 280 Abs. 1 BGB"), index)
    noisy = ro.occurrences(ro.normalize("Der Ansprnch aus § 280 Abs. l BGB"), index)
    assert [start for start, _ in exact] == [haystack.index("deranspruch")]
    assert exact[0][1] == 1.0
    assert len(noisy) == 1 and abs(noisy[0][0] - exact[0][0]) <= 2
    assert ro.occurrences(ro.normalize("Völlig anderer Satz ohne Treffer"), index) == []


def test_repeated_text_yields_one_occurrence_per_copy():
    haystack = ro.normalize("Diese Zeile kommt doppelt vor. " * 2)
    found = ro.occurrences(ro.normalize("Diese Zeile kommt doppelt vor."), ro.gram_index(haystack))
    assert sorted(start for start, _ in found) == [0, len(haystack) // 2]


def test_too_short_needles_match_nothing():
    assert ro.occurrences("abc", ro.gram_index("abcabc")) == []


# ── Page scores ────────────────────────────────────────────────────────────


LEFT = ["erste Zeile links oben", "zweite Zeile links unten"]
RIGHT = ["dritte Zeile rechts oben", "vierte Zeile rechts unten"]


def two_columns():
    return [replace(t, column="L" if t.order < 2 else "R") for t in truth(*LEFT, *RIGHT)]


def test_column_order_scores_perfectly():
    scores = ro.score_page(two_columns(), "\n".join(LEFT + RIGHT))
    assert scores["accuracy"] == 1.0
    assert (scores["matched"], scores["unmatched"], scores["duplicated"]) == (4, 0, 0)
    assert scores["interleaved_sections"] == 0


def test_interleaved_columns_are_detected_and_cost_pairs():
    scores = ro.score_page(two_columns(), "\n".join([LEFT[0], RIGHT[0], LEFT[1], RIGHT[1]]))
    assert scores["accuracy"] == pytest.approx(5 / 6)
    assert scores["interleaved_sections"] == 1


def test_right_column_first_counts_as_wrong_order():
    scores = ro.score_page(two_columns(), "\n".join(RIGHT + LEFT))
    assert scores["accuracy"] == pytest.approx(2 / 6)
    assert scores["interleaved_sections"] == 1


def test_columns_are_checked_per_section():
    # Two sections, each reading its left column first: L R | L R.
    lines = [replace(t, column=column, section=section) for t, (column, section)
             in zip(truth(*LEFT, *RIGHT), [("L", 0), ("R", 0), ("L", 1), ("R", 1)])]
    assert ro.score_page(lines, "\n".join(LEFT + RIGHT))["interleaved_sections"] == 0


def test_unmatched_and_duplicated_lines_are_reported_apart_from_order():
    lines = truth("eine lange erste Zeile", "eine lange zweite Zeile", "fehlt im Ergebnis ganz")
    extracted = "eine lange erste Zeile\neine lange zweite Zeile\neine lange erste Zeile"
    scores = ro.score_page(lines, extracted)
    assert (scores["matched"], scores["unmatched"], scores["duplicated"]) == (2, 1, 1)
    assert scores["accuracy"] == 1.0


def test_identical_truth_lines_are_not_duplicates():
    lines = truth("Wiederholte Randzeile", "Wiederholte Randzeile")
    scores = ro.score_page(lines, "Wiederholte Randzeile\nWiederholte Randzeile")
    assert (scores["matched"], scores["duplicated"], scores["accuracy"]) == (2, 0, 1.0)


def test_short_line_inside_a_longer_line_keeps_its_own_copy():
    body, footnote = truth("BVerwG, NVwZ 2017, 489: Sinn des § 44a VwGO", "BVerwG, NVwZ 2017, 489.")
    lines = [replace(body, column="L"), replace(footnote, column="R")]
    scores = ro.score_page(lines, "BVerwG, NVwZ 2017, 489: Sinn des § 44a VwGO\nBVerwG, NVwZ 2017, 489.")
    assert (scores["accuracy"], scores["interleaved_sections"], scores["duplicated"]) == (1.0, 0, 0)


def columns(left, right):
    return [replace(t, column="L" if t.order < len(left) else "R")
            for t in truth(*left, *right)]


# The right column opens with a phrase that the left column also holds, split
# over two of its lines (issue #115, page m10).
SPLIT_LEFT = ["Lebensgemeinschaft und", "damit auch der Schenker", "dritte Zeile links unten"]
SPLIT_RIGHT = ["Lebensgemeinschaft und damit auch", "vierte Zeile rechts unten"]


def test_repeated_phrase_in_correct_column_order_is_not_interleaving():
    scores = ro.score_page(columns(SPLIT_LEFT, SPLIT_RIGHT), "\n".join(SPLIT_LEFT + SPLIT_RIGHT))
    # The repeated keys are still handed out in text order and cost accuracy ...
    assert scores["accuracy"] < 1.0
    # ... but do not decide interleaving.
    assert scores["interleaved_sections"] == 0


def test_misread_line_leaving_its_words_free_is_not_interleaving():
    # The left line is misread (a scan whose lines fall apart), so it is not
    # matched and does not claim its words; the right line's words occur twice.
    left = ["erste Zeile links oben", "Fixgeschäft liegt vor, sagt die herrschende Meinung zum Termin",
            "letzte Zeile links unten"]
    right = ["Fixgeschäft liegt vor", "vierte Zeile rechts unten"]
    extracted = [left[0], "Fixgeschäft liegt vor, 5a9t d1e h3rr5ch3nd3 M31nun9 2um T3rm1n",
                 left[2], *right]
    scores = ro.score_page(columns(left, right), "\n".join(extracted))
    assert scores["unmatched"] == 1
    assert scores["interleaved_sections"] == 0


def test_real_interleaving_is_found_next_to_repeated_keys():
    lines = columns(SPLIT_LEFT, SPLIT_RIGHT)
    # Read row by row across both columns.
    rows = [SPLIT_LEFT[0], SPLIT_RIGHT[0], SPLIT_LEFT[1], SPLIT_RIGHT[1], SPLIT_LEFT[2]]
    scores = ro.score_page(lines, "\n".join(rows))
    assert scores["interleaved_sections"] == 1
    assert scores["interleaved_fallback_sections"] == 0 and ro._mark(scores) == "*"
    # Right column first.
    assert ro.score_page(lines, "\n".join(SPLIT_RIGHT + SPLIT_LEFT))["interleaved_sections"] == 1


NOISY_LEFT = [
    "Der Anspruch aus Vertrag setzt voraus, dass",
    "ein wirksamer Vertrag geschlossen wurde und",
    "keine rechtshindernden Einwendungen bestehen.",
    "Hier fehlt es an einer Willenserklärung des",
    "Beklagten, weil er die Erklärung nicht kannte",
    "und sie ihm auch nicht zugerechnet werden kann.",
]
NOISY_RIGHT = [
    "Fraglich ist, ob die Anfechtung wegen Irrtums",
    "rechtzeitig erklärt wurde, also unverzüglich",
    "nach Kenntnis vom Anfechtungsgrund im Sinne",
    "der gesetzlichen Frist. Das Gericht hat dies",
    "zutreffend verneint, weil zwischen Kenntnis",
    "und Erklärung mehr als drei Wochen vergingen.",
]


def noisy(text, every=10):
    # About two misread characters in a 40-character line: below the 80 % bound.
    return "".join("x" if i % every == every // 2 and c.isalpha() else c
                   for i, c in enumerate(text))


def test_noisy_column_read_row_by_row_stays_interleaved():
    lines = columns(NOISY_LEFT, NOISY_RIGHT)
    right = [noisy(text) for text in NOISY_RIGHT]
    rows = [text for pair in zip(NOISY_LEFT, right) for text in pair]
    scores = ro.score_page(lines, "\n".join(rows))
    assert scores["matched"] == 12
    assert scores["fallback_sections"] == 1
    assert scores["interleaved_sections"] == 1
    # Decided on all lines only: the report shows the flag as doubtful (#123).
    assert scores["interleaved_fallback_sections"] == 1
    assert ro._mark(scores) == "*?"
    # The same noisy text in column order is not interleaved.
    scores = ro.score_page(lines, "\n".join(NOISY_LEFT + right))
    assert (scores["fallback_sections"], scores["interleaved_sections"]) == (1, 0)


def test_duplicated_column_read_row_by_row_stays_interleaved():
    lines = columns(NOISY_LEFT, NOISY_RIGHT)
    rows = [text for pair in zip(NOISY_LEFT, NOISY_RIGHT) for text in pair]
    scores = ro.score_page(lines, "\n".join(rows + NOISY_RIGHT))
    assert scores["duplicated"] == 6
    assert scores["interleaved_sections"] == 1


def test_short_lines_are_not_scored():
    scores = ro.score_page(truth("§ 1", "eine lange Zeile Text"), "eine lange Zeile Text § 1")
    assert (scores["lines"], scores["eligible"], scores["matched"]) == (2, 1, 1)


def test_misplaced_full_width_line_is_counted():
    lines = [
        *truth("linke Spalte oben", column="L"),
        replace(truth("Zwischenüberschrift", role="heading", full_width=True)[0], order=1),
        replace(truth("linke Spalte unten", column="L", section=1)[0], order=2),
    ]
    good = ro.score_page(lines, "linke Spalte oben\nZwischenüberschrift\nlinke Spalte unten")
    bad = ro.score_page(lines, "Zwischenüberschrift\nlinke Spalte oben\nlinke Spalte unten")
    assert (good["full_width"], good["full_width_misplaced"]) == (1, 0)
    assert bad["full_width_misplaced"] == 1


def test_precedence_on_common_lines_only():
    positions = {0: 10, 1: 5, 2: 20}
    assert ro.precedence(positions) == pytest.approx(2 / 3)
    assert ro.precedence(positions, {0, 2}) == 1.0
    assert ro.precedence({0: 1}) is None


# ── Truth construction ─────────────────────────────────────────────────────


def test_lines_go_to_the_smallest_region_and_regions_keep_their_order():
    regions = [
        region("body", [0, 0, 500, 1000], "L"),
        region("note", [0, 400, 100, 500], "L"),
        region("heading", [0, 0, 1000, 100]),
        region("body", [500, 0, 1000, 1000], "R"),
    ]
    lines = [
        line("rechts", 600, 500, 900, 540),
        line("Titel", 300, 20, 700, 60),
        line("links unten", 150, 800, 450, 840),
        line("Notiz", 10, 850, 90, 870),
        line("links oben", 150, 300, 450, 340),
        line("draussen", 10, 2100, 90, 2140),
    ]
    result, unassigned = ro.truth_lines(regions, lines, 1000, 2000)
    assert [t.text for t in result] == ["links oben", "links unten", "Notiz", "Titel", "rechts"]
    # Sections count the full-width regions before a column region.
    assert [(t.column, t.section, t.full_width) for t in result] == [
        ("L", 0, False), ("L", 0, False), ("L", 0, False), (None, 0, True), ("R", 1, False)]
    assert unassigned == [5]


def test_rows_follow_the_left_end_of_skewed_lines():
    slope = math.tan(math.radians(4))

    def skewed(text, x0, y0, x1, height=40):
        return {"text": text, "polygon": [[x0, y0], [x1, y0 + (x1 - x0) * slope],
                                          [x1, y0 + (x1 - x0) * slope + height], [x0, y0 + height]]}

    lines = [skewed(f"Zeile {i}", 260, 400 + i * 60, 2260) for i in range(4)]
    lines.append(skewed("2.", 200, 520 + 4, 245))
    ordered = [entry["text"] for entry in ro.read_rows(list(reversed(lines)))]
    assert ordered == ["Zeile 0", "Zeile 1", "2.", "Zeile 2", "Zeile 3"]


def test_truth_file_validation(tmp_path):
    def write(regions):
        path = tmp_path / "truth.json"
        path.write_text(json.dumps({"pages": [
            {"id": "t", "source": "raw/x.pdf", "page": 1, "layout": "", "regions": regions}]}))
        return path

    assert ro.load_truth(write([region("body", [0, 0, 500, 1000], "L"),
                                region("footer", [0, 900, 1000, 1000])]))
    with pytest.raises(ValueError, match="need column"):
        ro.load_truth(write([region("body", [0, 0, 500, 1000], "L"),
                             region("note", [0, 0, 50, 50])]))
    with pytest.raises(ValueError, match="take no column"):
        ro.load_truth(write([region("heading", [0, 0, 1000, 100], "L")]))
    with pytest.raises(ValueError, match="unknown role"):
        ro.load_truth(write([region("sidebar", [0, 0, 1000, 100])]))


# ── Gate ───────────────────────────────────────────────────────────────────


def test_default_run_leaves_out_the_apple_vision_workflow(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(ro, "load_truth", lambda path: [{"id": "p1"}])
    monkeypatch.setattr(ro, "_pages_dir", lambda args: tmp_path)
    monkeypatch.setattr(ro, "_run_plugin", lambda args, name, *rest: started.append(name))
    args = ro.argparse.Namespace(truth=None, run_dir=tmp_path, workflows=[])

    ro.run(args)
    assert set(ro.DEFAULT_WORKFLOWS) == set(ro.WORKFLOWS) - {"paddle-fast"}
    assert started == ["apple", "tesseract", "paddle"]
    assert not (tmp_path / "runs" / "paddle-fast").exists()


def test_workflows_run_the_plugin_command_line(tmp_path, monkeypatch):
    """#269: what the plugin runs, so no rotation or deskew."""
    calls = []
    monkeypatch.setattr(ro.subprocess, "run", lambda command, **kwargs: calls.append(command))
    args = ro.argparse.Namespace(run_dir=tmp_path)
    (tmp_path / "runs").mkdir()
    source = tmp_path / "t01.pdf"

    ro._run_plugin(args, "paddle-fast", ro.WORKFLOWS["paddle-fast"], source, tmp_path / "runs")

    [command] = calls
    assert command[1:] == [str(ro.REPROCESS_RAW), str(source), "--output",
                           str(tmp_path / "runs" / "t01.pdf"), "--text-only", "--min-chars", "0",
                           "--engine", "paddle", "--paddle-mode", "fast"]


# ── Ablation ───────────────────────────────────────────────────────────────


def _words(i):
    return " ".join("".join(chr(97 + (i * 7 + j * 11 + k * 3) % 26) for k in range(6))
                    for j in range(5))


@pytest.fixture
def pure_paddle(monkeypatch):
    """ocrmypdf_paddle's pure modules without its __init__, which needs OCRmyPDF."""
    package = types.ModuleType("ocrmypdf_paddle")
    package.__path__ = [str(ro.PADDLE_SRC / "ocrmypdf_paddle")]
    names = ["ocrmypdf_paddle"] + [f"ocrmypdf_paddle.{name}" for name in ("hocr", "ordering")]
    saved = {name: sys.modules.pop(name) for name in names if name in sys.modules}
    sys.modules["ocrmypdf_paddle"] = package
    yield
    for name in names:
        sys.modules.pop(name, None)
    sys.modules.update(saved)


def test_ablate_reports_the_rules_whose_removal_changes_a_page(tmp_path, capsys, pure_paddle):
    """#273: a margin note is read after its column only because of one rule."""
    lines = [dict(line(f"{i:02d} {_words(i)}", 100, 100 + 60 * i, 800, 140 + 60 * i),
                  confidence=0.9) for i in range(12)]
    lines.insert(6, dict(line(f"note {_words(40)}", 900, 400, 990, 440), confidence=0.9))
    (tmp_path / "truth-lines").mkdir()
    (tmp_path / "truth-lines" / "p1.json").write_text(
        json.dumps({"width": 1000, "height": 1000, "lines": lines}))
    truth_file = tmp_path / "truth.json"
    truth_file.write_text(json.dumps({"pages": [
        {"id": "p1", "source": "raw/x.pdf", "page": 1, "layout": "margin note",
         "regions": [region("body", [0, 0, 850, 1000]), region("note", [850, 0, 1000, 1000])]}]}))

    ro.ablate(ro.argparse.Namespace(run_dir=tmp_path, truth=truth_file))

    rows = {cells[0]: cells[1:] for cells in (
        [cell.strip() for cell in row.strip("|").split("|")]
        for row in capsys.readouterr().out.splitlines() if row.startswith("| "))}
    assert rows["(none)"][3] == "100.0%"
    assert rows["margin notes"][:3] == ["1", "0", "1"]
    for rule in ro.ablations(sys.modules["ocrmypdf_paddle.ordering"]):
        if rule != "margin notes":
            assert rows[rule][0] == "0", (rule, rows[rule])


def test_every_stand_in_runs_on_a_two_column_page(tmp_path, capsys, monkeypatch,
                                                   pure_paddle):
    """Header, two columns with footnotes, footer: each stand-in is called."""
    lines = [line(f"head {_words(90)}", 100, 20, 900, 50)]
    for i in range(10):
        lines.append(line(f"l{i:02d} {_words(i)}", 100, 120 + 50 * i, 470, 150 + 50 * i))
        lines.append(line(f"r{i:02d} {_words(i + 20)}", 530, 120 + 50 * i, 900, 150 + 50 * i))
    lines.append(line(f"note {_words(60)}", 120, 800, 470, 825))
    lines.append(line(f"foot {_words(70)}", 300, 950, 700, 980))
    for record in lines:
        record["confidence"] = 0.9
    (tmp_path / "truth-lines").mkdir()
    (tmp_path / "truth-lines" / "p1.json").write_text(
        json.dumps({"width": 1000, "height": 1000, "lines": lines}))
    truth_file = tmp_path / "truth.json"
    truth_file.write_text(json.dumps({"pages": [
        {"id": "p1", "source": "raw/x.pdf", "page": 1, "layout": "two columns",
         "regions": [region("header", [0, 0, 1000, 100]),
                     region("body", [0, 100, 500, 780], "L"),
                     region("footnote", [0, 780, 500, 900], "L"),
                     region("body", [500, 100, 1000, 900], "R"),
                     region("footer", [0, 900, 1000, 1000])]}]}))
    real, called = ro.ablations, set()

    def spied(module):
        def spy(rule, stand_in):
            def call(*args, **kwargs):
                called.add(rule)
                return stand_in(*args, **kwargs)
            return call
        return {rule: {name: spy(rule, f) for name, f in stand_ins.items()}
                for rule, stand_ins in real(module).items()}

    monkeypatch.setattr(ro, "ablations", spied)

    ro.ablate(ro.argparse.Namespace(run_dir=tmp_path, truth=truth_file))

    rules = set(real(sys.modules["ocrmypdf_paddle.ordering"]))
    assert called == rules
    out = capsys.readouterr().out
    assert all(f"| {rule} |" in out for rule in rules)


def test_summary_counts_pages_flagged_only_through_the_fallback():
    def page(interleaved, fallback):
        return {"accuracy": 1.0, "interleaved_sections": interleaved,
                "interleaved_fallback_sections": fallback, "full_width": 0,
                "full_width_misplaced": 0, "full_width_duplicated": 0,
                "full_width_unmatched": 0, "eligible": 1, "unmatched": 0, "duplicated": 0}

    summary = ro.summarize({"a": page(1, 1), "b": page(2, 1), "c": page(0, 0)})
    assert (summary["interleaved_pages"], summary["interleaved_fallback_pages"]) == (2, 1)
    assert ro._interleaved(summary) == "2 (1?)"
    assert ro._interleaved(ro.summarize({"c": page(0, 0)})) == "0"
