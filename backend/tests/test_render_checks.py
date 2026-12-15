"""horus_render: the checks that fail a deliverable loudly. Static checks on specs, measured checks
on a browser report, PDF checks on a file. No Chrome needed."""

from __future__ import annotations

from pathlib import Path

import pytest

from horus_render import checks
from horus_render.spec import load_spec

EXAMPLES = Path(__file__).resolve().parents[1] / "src" / "horus_render" / "examples"
BAR = {"type": "bar", "title": "Coverage by firm size", "unit": "%", "categories": ["Micro", "Small"],
       "series": [{"name": "2025", "values": [16, 23]}], "source": "Register 2025. Illustrative."}


def _deck(*slides, lang="en"):
    return load_spec({"kind": "deck", "lang": lang, "meta": {"title": "Sample", "date": "2026-12-13"},
                      "slides": [{"type": "cover", "notes": "n"}, *slides]})


def _errors(problems, kind=None):
    return [p for p in problems if p["level"] == "error" and (kind is None or p["kind"] == kind)]


@pytest.mark.parametrize("name", ["deck-ar.yaml", "deck-en.yaml", "doc-ar.yaml", "note-ar.yaml", "note-en.yaml"])
def test_the_examples_pass_the_static_checks(name):
    found = checks.static_checks(load_spec(EXAMPLES / name))
    assert not _errors(found), _errors(found)


def test_a_document_section_of_prose_alone_is_flagged():
    doc = load_spec({"kind": "doc", "lang": "en", "meta": {"title": "Sample"},
                     "summary": {"headline": "The answer", "blocks": ["p"]},
                     "sections": [{"title": "Shown", "blocks": ["p", {"type": "exhibit", "exhibit": BAR}]},
                                  {"title": "Told", "blocks": ["p", "q"]}]})
    flagged = [p for p in checks.static_checks(doc) if p["kind"] == "exhibits"]
    assert len(flagged) == 1 and "section 2" in flagged[0]["message"] and flagged[0]["level"] == "warning", flagged


def test_an_exhibit_without_a_source_fails():
    bare = {k: v for k, v in BAR.items() if k != "source"}
    found = checks.static_checks(_deck({"type": "exhibit", "title": "Only one firm in five issues e-invoices", "exhibit": bare, "notes": "n"}))
    assert _errors(found, "source"), found


def test_a_long_title_fails():
    title = " ".join(["word"] * 40)
    found = checks.static_checks(_deck({"type": "exhibit", "title": title, "exhibit": BAR, "notes": "n"}))
    assert _errors(found, "title"), found


def test_placeholder_text_fails():
    found = checks.static_checks(_deck({"type": "exhibit", "title": "Coverage is TBD", "exhibit": BAR, "notes": "n"}))
    assert _errors(found, "placeholder"), found


def test_an_open_evidence_gap_blocks_the_render_but_the_word_gap_does_not():
    gap = checks.static_checks(_deck({"type": "exhibit", "title": "The VAT gap is 11.4 bn a year", "tag": "GAP", "exhibit": BAR, "notes": "n"}))
    assert _errors(gap, "placeholder"), gap
    prose = checks.static_checks(_deck({"type": "exhibit", "title": "The VAT gap is 11.4 bn a year", "exhibit": BAR, "notes": "n"}))
    assert not _errors(prose, "placeholder"), prose


def test_a_page_of_prose_is_refused():
    prose = " ".join(["text"] * 200)
    slide = {"type": "two_column", "title": "Two sides of the argument",
             "left": {"label": "A", "items": [prose]}, "right": {"label": "B", "items": [prose]}, "notes": "n"}
    found = checks.static_checks(_deck(slide))
    assert _errors(found, "density"), found


def test_three_text_layouts_in_a_row_are_flagged():
    text = {"type": "two_column", "title": "One side and the other", "left": {"label": "A", "items": ["x"]},
            "right": {"label": "B", "items": ["y"]}, "notes": "n"}
    chart = {"type": "exhibit", "title": "Coverage stalled at 18% among small firms", "exhibit": BAR, "notes": "n"}
    found = checks.static_checks(_deck(chart, text, text, text, chart, chart))
    assert any(p["kind"] == "exhibits" and "in a row" in p["message"] for p in found), found


def test_a_deck_mostly_of_text_is_refused_and_titles_do_not_repeat():
    def text(title):
        return {"type": "two_column", "title": title, "left": {"label": "A", "items": ["x"]},
                "right": {"label": "B", "items": ["y"]}, "notes": "n"}
    chart = {"type": "exhibit", "title": "Coverage stalled at 18% among small firms", "exhibit": BAR, "notes": "n"}
    other = {**chart, "title": "Large firms are almost all inside the system already"}
    wordy = checks.static_checks(_deck(text("What we heard from the chambers"), chart, text("What the tax authority asked"),
                                       other, text("How the design answers both"), text("What remains open for the committee")))
    assert any("text layouts" in p["message"] for p in _errors(wordy, "exhibits")), wordy
    repeated = checks.static_checks(_deck(chart, {**chart}))
    assert any("repeats the title" in p["message"] for p in _errors(repeated, "storyline")), repeated


def test_word_budget_follows_the_exhibit_and_backup():
    table = {"type": "table", "columns": ["a", "b"], "rows": [["1", "2"]], "source": "s"}
    spec = _deck({"type": "exhibit", "title": "A chart slide with a message", "exhibit": BAR, "notes": "n"},
                 {"type": "exhibit", "title": "A table slide with a message", "exhibit": table, "notes": "n"},
                 {"type": "exhibit", "title": "A backup table with a message", "exhibit": table, "backup": True, "notes": "n"})
    chart, tab, backup = spec.slides[1:]
    assert checks.word_budget(chart) == checks.WORD_BUDGET["exhibit"]
    assert checks.word_budget(tab) == checks.WORD_BUDGET["table"]
    assert checks.word_budget(backup) == int(checks.WORD_BUDGET["table"] * checks.BACKUP_ALLOWANCE)


def _report(pages, **extra):
    return {"ok": True, "pages": pages, "fonts": {}, **extra}


def test_an_overflowing_slide_fails():
    spec = _deck({"type": "exhibit", "title": "Coverage stalled at 18% among small firms", "exhibit": BAR, "notes": "n"})
    page = {"page": 2, "type": "exhibit", "dir": "ltr", "overflow": [{"what": "the content zone", "by_v": 64, "by_h": 0, "text": "x"}],
            "outside": [{"what": "the content zone", "text": "a point that runs off"}], "small": [], "collide": [], "images": [], "slots": []}
    found = checks.measured_checks(spec, _report([page]))
    assert any("overflows by 64 px" in p["message"] for p in _errors(found, "overflow"))
    assert _errors(found, "clipping")


def test_wrong_direction_and_three_line_titles_fail():
    spec = _deck({"type": "exhibit", "title": "Coverage stalled at 18% among small firms", "exhibit": BAR, "notes": "n"}, lang="ar")
    page = {"page": 2, "type": "exhibit", "dir": "ltr", "title_lines": 3, "overflow": [], "outside": [], "small": [], "collide": [], "images": [], "slots": []}
    found = checks.measured_checks(spec, _report([page]))
    assert _errors(found, "direction") and _errors(found, "title")


def test_a_cover_that_cannot_hold_its_title_fails_with_advice():
    spec = load_spec(EXAMPLES / "doc-ar.yaml")
    page = {"page": 1, "dir": "rtl", "overflow": [{"what": "the cover", "by_v": 49, "by_h": 0, "text": ""}], "outside": [], "small": [], "images": []}
    found = checks.measured_checks(spec, _report([page], layout={"pages": 8}))
    assert any("Shorten the title" in p["message"] for p in _errors(found, "overflow"))


@pytest.mark.parametrize("layout, needle", [
    (None, "not laid out"),
    ({"pages": 3, "error": "TypeError: x"}, "pagination script failed"),
    ({"pages": 3, "unplaced": 2}, "not placed"),
    ({"pages": 3, "toolarge": 1}, "taller than a page"),
])
def test_document_layout_failures_are_errors(layout, needle):
    spec = load_spec(EXAMPLES / "note-en.yaml")
    report = _report([{"page": 1, "dir": "ltr", "overflow": [], "outside": [], "small": [], "images": []}])
    if layout is not None:
        report["layout"] = layout
    found = checks.measured_checks(spec, report)
    assert any(needle in p["message"] for p in _errors(found)), found


def test_fonts_outside_the_brand_fail(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    pdf = tmp_path / "foreign.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595.3, height=841.9)
    page.insert_text((72, 72), "Set in Helvetica", fontname="helv", fontsize=11)
    doc.save(str(pdf))
    found = checks.pdf_checks(load_spec(EXAMPLES / "note-en.yaml"), pdf, pages_expected=2, pages_max=2)
    assert _errors(found, "fonts"), found
    assert any("for 2 pages laid out" in p["message"] for p in _errors(found, "pages"))


def test_a_slide_of_the_wrong_size_fails(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    pdf = tmp_path / "a4.pdf"
    doc = pymupdf.open()
    doc.new_page(width=595.3, height=841.9)
    doc.save(str(pdf))
    found = checks.pdf_checks(load_spec(EXAMPLES / "deck-en.yaml"), pdf)
    assert any("not 1440 by 810" in p["message"] for p in _errors(found, "pages"))
    assert _errors(found, "pdf"), "a blank page must fail"
