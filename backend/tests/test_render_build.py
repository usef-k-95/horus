"""horus_render: HTML built from specs, without Chrome: every archetype in both languages, the
presenting contract, speaker notes kept out of the page, documents and notes on A4 sheets."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from horus_render import brand
from horus_render.build import build
from horus_render.spec import SLIDE_TYPES, load_spec

EXAMPLES = Path(__file__).resolve().parents[1] / "src" / "horus_render" / "examples"


@pytest.fixture(scope="module", params=["ar", "en"])
def deck(request):
    spec = load_spec(EXAMPLES / f"deck-{request.param}.yaml")
    return spec, build(spec, base_dir=EXAMPLES)


def test_every_archetype_builds_in_both_languages(deck):
    spec, built = deck
    assert not built.problems, built.problems
    assert built.pages == len(spec.slides)
    html = built.html
    assert f'<html lang="{spec.lang}" dir="{"rtl" if spec.lang == "ar" else "ltr"}"' in html
    for kind in SLIDE_TYPES:
        assert f'data-type="{kind}"' in html, f"no {kind} slide in the HTML"
    assert len(re.findall(r'<section class="slide s-', html)) == len(spec.slides)


def test_charts_wait_for_a_measured_slot(deck):
    spec, built = deck
    charts = sum(1 for s in spec.slides for ex in [getattr(s, "exhibit", None), *(getattr(s, "exhibits", None) or [])]
                 if isinstance(ex, dict) and ex.get("type") not in ("table", "image"))
    assert len(built.slots) == charts > 0
    sized = build(spec, base_dir=EXAMPLES, sizes={slot: (1100, 560) for slot in built.slots})
    assert "<svg" in sized.html and not sized.slots


def test_presenting_contract_is_in_the_page(deck):
    _, built = deck
    html = built.html
    for needle in ("window.horusDeck", "goto", "next", "prev", "horus:goto", "horus:next", "horus:prev",
                   "present", "hashchange", "horus:slide"):
        assert needle in html, needle
    assert 'width="1920"' in html or "1920px" in html


def test_speaker_notes_are_kept_out_of_the_page(deck):
    spec, built = deck
    noted = [(n, s.notes) for n, s in enumerate(spec.slides, 1) if s.notes]
    assert noted and set(built.notes) == {str(n) for n, _ in noted} | set(built.notes)
    for n, text in noted:
        assert built.notes[str(n)] == text
        assert text not in built.html
    assert [o["n"] for o in built.outline] == list(range(1, len(spec.slides) + 1))


def test_outline_carries_the_evidence_for_traceability(deck):
    spec, built = deck
    for entry, slide in zip(built.outline, spec.slides):
        assert entry["evidence"] == list(getattr(slide, "evidence", None) or [])
        assert entry["draws_on"] == list(getattr(slide, "draws_on", None) or [])
    assert any(entry["evidence"] for entry in built.outline)


def test_arabic_digits_on_request():
    data = yaml.safe_load((EXAMPLES / "deck-ar.yaml").read_text(encoding="utf-8"))
    latin = build(load_spec(data), base_dir=EXAMPLES).html
    arabic = build(load_spec({**data, "numerals": "arab"}), base_dir=EXAMPLES).html
    assert "470" in latin and "٤٧٠" not in latin
    assert "٤٧٠" in arabic


def test_paper_theme_deck_builds():
    spec = load_spec(EXAMPLES / "deck-en.yaml", theme="paper")
    built = build(spec, base_dir=EXAMPLES)
    assert not built.problems and "h-theme-paper" in built.html


@pytest.mark.parametrize("name", ["doc-ar.yaml", "note-ar.yaml", "note-en.yaml"])
def test_documents_and_notes_are_laid_out_on_a4_sheets(name):
    spec = load_spec(EXAMPLES / name)
    built = build(spec, base_dir=EXAMPLES)
    html = built.html
    assert not built.problems, built.problems
    assert '<template id="sheet-tpl">' in html and '<div id="flow">' in html
    assert "window.horusLayout" in html, "the paginator must be inlined"
    assert "@page{size:210mm 297mm;margin:0}" in html
    assert 'data-fmt="' in html
    if spec.kind == "doc":
        assert 'class="sheet cover' in html and 'data-fit="the cover"' in html
        assert len(re.findall(r'<header class="sec-head[ "]', html)) == len(spec.sections) + len(spec.annexes)


def test_numbered_paragraphs_run_through_the_document():
    spec = load_spec(EXAMPLES / "doc-ar.yaml")
    html = build(spec, base_dir=EXAMPLES).html
    numbers = [int(n) for n in re.findall(r'class="np" data-no="(\d+)"', html)]
    assert numbers == list(range(1, len(numbers) + 1)) and len(numbers) >= 15


def test_exhibits_are_numbered_with_captions_and_sources():
    spec = load_spec(EXAMPLES / "doc-ar.yaml")
    html = build(spec, base_dir=EXAMPLES).html
    assert html.count('class="exh-no"') >= 6
    assert "شكل" in html and "جدول" in html
    assert html.count('class="exh-src"') == html.count('class="exh-no"')


def test_the_engine_copy_of_the_brand_kit_matches_brand():
    if brand.repo_brand_dir() is None:
        pytest.skip("no brand/ folder beside the package (installed copy)")
    assert brand.brand_drift() == [], "run: python -m horus_render brand sync"
