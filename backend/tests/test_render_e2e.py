"""horus_render end to end: spec to PDF through headless Chrome. Skipped cleanly without Chrome."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from horus_render.chrome import find_chrome

pytestmark = pytest.mark.skipif(find_chrome() is None, reason="Chrome is not installed (set HORUS_CHROME to its binary)")

BAR = {"type": "bar", "title": "Registered firms issuing e-invoices, by size", "unit": "%", "categories": ["Micro", "Small", "Medium", "Large"],
       "series": [{"name": "2025", "values": [16, 23, 71, 96]}], "highlight": ["Micro", "Small"], "sort": "none",
       "source": "Tax authority register, December 2025. Illustrative figures."}


def _deck(lang: str, points: list[str]) -> dict:
    return {"kind": "deck", "lang": lang, "meta": {"title": "Sample", "date": "2026-12-13", "illustrative": True},
            "slides": [{"type": "cover", "notes": "Opening."},
                       {"type": "exhibit", "title": "Only one small firm in five issues e-invoices after four years",
                        "exhibit": BAR, "panel": {"points": points}, "notes": "The gap is at the base."}]}


def test_a_small_deck_renders_with_brand_fonts_and_notes(tmp_path):
    from horus_render.engine import render

    result = render(_deck("en", ["Coverage has stalled since early 2025."]), tmp_path / "en")
    assert result.ok, result.summary()
    assert result.pages == 2 and Path(result.outputs["pdf"]).is_file() and Path(result.outputs["html"]).is_file()
    notes = json.loads(Path(result.outputs["notes"]).read_text(encoding="utf-8"))
    assert "The gap is at the base." in json.dumps(notes)
    assert any("IBMPlexMono" in f for f in result.fonts)
    assert len(result.previews) == 2


def test_an_overflowing_slide_fails_and_keeps_nothing_under_the_real_name(tmp_path):
    from horus_render.engine import render

    crowded = ["نقطة طويلة تحتاج إلى أسطر كثيرة في اللوحة الجانبية للشريحة، وتزيد على ما تتسع له اللوحة. " * 4] * 4
    result = render(_deck("ar", crowded), tmp_path / "ar")
    assert not result.ok
    assert any(p["kind"] in ("overflow", "clipping", "density") for p in result.errors)
    assert result.outputs.get("failed_pdf") and not (tmp_path / "ar" / "deck.pdf").exists()


def test_a_note_is_laid_out_on_a4(tmp_path):
    from horus_render.engine import render

    examples = Path(__file__).resolve().parents[1] / "src" / "horus_render" / "examples"
    result = render(examples / "note-en.yaml", tmp_path / "note")
    assert result.ok, result.summary()
    assert 1 <= result.pages <= 2
