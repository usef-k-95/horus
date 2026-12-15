"""horus_render: the render spec (schema, shorthand, plain-language errors). No Chrome needed."""

from __future__ import annotations

from pathlib import Path

import pytest

from horus_render.spec import (
    SLIDE_TYPES,
    STRUCTURAL_TYPES,
    DeckSpec,
    DocSpec,
    NoteSpec,
    SpecError,
    load_spec,
)

EXAMPLES = Path(__file__).resolve().parents[1] / "src" / "horus_render" / "examples"


def _deck(*slides, **meta):
    return {"kind": "deck", "meta": {"title": "Sample", **meta}, "slides": list(slides)}


def _error(data) -> str:
    with pytest.raises(SpecError) as caught:
        load_spec(data)
    return str(caught.value)


@pytest.mark.parametrize("name, model", [
    ("deck-ar.yaml", DeckSpec), ("deck-en.yaml", DeckSpec), ("doc-ar.yaml", DocSpec),
    ("note-ar.yaml", NoteSpec), ("note-en.yaml", NoteSpec),
])
def test_every_example_spec_validates(name, model):
    spec = load_spec(EXAMPLES / name)
    assert isinstance(spec, model)
    assert spec.meta.illustrative is True, "sample content must say it is illustrative"


def test_the_example_decks_use_every_slide_type_and_are_twins():
    ar, en = load_spec(EXAMPLES / "deck-ar.yaml"), load_spec(EXAMPLES / "deck-en.yaml")
    assert {s.type for s in ar.slides} == set(SLIDE_TYPES)
    assert [s.type for s in ar.slides] == [s.type for s in en.slides]
    assert len(ar.slides) >= 16
    assert ar.lang == "ar" and en.lang == "en"


def test_arabic_and_obsidian_are_the_defaults():
    spec = load_spec(_deck({"type": "cover"}))
    assert spec.lang == "ar" and spec.theme == "obsidian" and spec.numerals == "latn"
    note = load_spec(EXAMPLES / "note-en.yaml")
    assert note.theme == "paper"


def test_cli_style_overrides_win_over_the_file():
    spec = load_spec(EXAMPLES / "deck-ar.yaml", lang="en", theme="paper")
    assert spec.lang == "en" and spec.theme == "paper"


def test_a_body_slide_without_its_exhibit_does_not_validate():
    message = _error(_deck({"type": "cover"}, {"type": "exhibit", "title": "Coverage stalled at 18% among small firms"}))
    assert "Slide 2" in message and "`exhibit`" in message and "required" in message


def test_two_exhibits_needs_exactly_two():
    one = {"type": "bar", "title": "t", "categories": ["a"], "series": [{"name": "s", "values": [1]}], "source": "s"}
    message = _error(_deck({"type": "two_exhibits", "title": "Two charts side by side", "exhibits": [one]}))
    assert "at least 2" in message


def test_unknown_slide_type_suggests_the_closest():
    message = _error(_deck({"type": "exibit", "title": "x"}))
    assert "unknown type 'exibit'" in message and "Did you mean 'exhibit'?" in message


def test_unknown_fields_are_named_with_a_hint():
    assert "Did you mean `subtitle`?" in _error(_deck({"type": "cover"}, subtitel="x"))
    assert "Did you mean `slides`?" in _error({"kind": "deck", "meta": {"title": "T"}, "slide": []})


def test_kind_is_required_and_explained():
    message = _error({"meta": {"title": "T"}, "slides": []})
    assert "kind: deck" in message and "kind: note" in message


def test_document_blocks_accept_plain_text_shorthand():
    spec = load_spec({
        "kind": "doc", "meta": {"title": "T"},
        "summary": {"headline": "The answer", "blocks": ["a plain paragraph", {"text": "another"}]},
        "sections": [{"title": "A section", "blocks": [{"text": "body"}, {"type": "page_break"}]}],
    })
    assert [b.type for b in spec.summary.blocks] == ["text", "text"]
    assert spec.sections[0].blocks[1].type == "page_break"


def test_document_type_is_a_deliverable_type_or_a_label():
    doc = {"kind": "doc", "meta": {"title": "T"}, "summary": {"headline": "H", "blocks": ["p"]},
           "sections": [{"title": "S", "blocks": ["p"]}]}
    assert load_spec({**doc, "doc_type": "ria_report"}).doc_type == "ria_report"
    assert load_spec({**doc, "doc_type": "Interim report"}).doc_type == "Interim report"
    message = _error({**doc, "doc_type": "ria_reprot"})
    assert "Did you mean 'ria_report'" in message, message
    from horus_render import i18n
    assert i18n.doc_type_label("ar", "ria_report") == "تقرير تقييم الأثر التنظيمي"


def test_note_needs_an_exhibit_two_blocks_and_an_ask():
    base = {"kind": "note", "meta": {"title": "We need a decision by 20 December"}, "lede": "The answer.",
            "blocks": [{"heading": "Why", "text": "Because."}, {"heading": "What", "items": ["One", "Two"]}],
            "exhibit": {"type": "table", "columns": ["a", "b"], "rows": [["1", "2"]], "source": "s"},
            "ask": {"items": [{"what": "Decide", "who": "Committee", "by": "20 December"}], "if_late": "It slips."}}
    spec = load_spec(base)
    assert spec.max_pages == 3 and spec.ask.items[0].who == "Committee"
    assert "at least 2" in _error({**base, "blocks": base["blocks"][:1]})
    assert "`exhibit`" in _error({k: v for k, v in base.items() if k != "exhibit"})
    too_many = {**base, "ask": {"items": [f"item {i}" for i in range(7)]}}
    assert "at most 6" in _error(too_many)
    assert "at most 3" in _error({**base, "max_pages": 4})


def test_structural_types_are_the_frame():
    assert set(STRUCTURAL_TYPES) == {"cover", "section", "closing"}
