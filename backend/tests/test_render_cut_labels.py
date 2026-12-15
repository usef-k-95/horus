"""A chart label cut with an ellipsis to fit its box is reported, so a producer sees it before a reader does."""

from horus_render.build import cut_labels
from horus_render.charts import render_chart

LONG = "Option C: a full mandate for every registered firm from the first day, with no transition period and no free tool"


def _bar(label: str) -> dict:
    return {"type": "bar", "title": "Value by option", "unit": "EGP billion",
            "categories": ["Option A", label], "series": [{"name": "Value", "values": [2.1, -1.5]}]}


def test_a_label_the_chart_had_to_cut_is_reported():
    ex = _bar(LONG)
    svg = render_chart(ex, width=420, height=300, theme="paper", lang="en")
    cut = cut_labels(svg, ex)
    assert cut and all("…" in t for t in cut)


def test_labels_that_fit_are_not_reported():
    ex = _bar("Option C")
    assert cut_labels(render_chart(ex, width=900, height=420, theme="paper", lang="en"), ex) == []


def test_an_ellipsis_the_author_wrote_is_not_mistaken_for_a_cut():
    ex = _bar("Option C…")
    assert cut_labels('<svg><text>Option C…</text></svg>', ex) == []
