"""The histogram's probability tile prints whole per cents, so a probability of 99.5% or more would read as a
certainty the model does not claim. The tile gives the bound instead, in words in Arabic."""

import json
from pathlib import Path

from horus_render.charts import render_chart

EXAMPLE = Path(__file__).resolve().parents[1] / "src" / "horus_render" / "charts" / "examples" / "10-histogram-npv-distribution.json"


def _spec(lang: str, probability: float) -> dict:
    spec = dict(json.loads(EXAMPLE.read_text(encoding="utf-8"))[lang])
    spec["probability"] = probability
    return spec


def test_near_certain_probability_shows_a_bound_not_100_percent():
    en = render_chart(_spec("en", 0.997), lang="en")
    assert "&gt;99%" in en or ">99%" in en
    assert "100%" not in en
    ar = render_chart(_spec("ar" if "ar" in json.loads(EXAMPLE.read_text(encoding="utf-8")) else "en", 0.997), lang="ar")
    assert "أكثر من" in ar


def test_near_zero_probability_shows_a_bound_not_0_percent():
    en = render_chart(_spec("en", 0.002), lang="en")
    assert "&lt;1%" in en or "<1%" in en


def test_ordinary_probability_is_unchanged():
    en = render_chart(_spec("en", 0.97), lang="en")
    assert "97%" in en and "&gt;99%" not in en
