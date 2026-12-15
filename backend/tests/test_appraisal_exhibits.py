"""Exhibits as data: every spec the emitter produces passes horus_render.charts.validate() and
draws, in English and Arabic, and follows the schema points that matter: waterfall subtotals as
nulls, tornado with two series (low, then high) and a base, histogram bins with probability and
threshold, fan charts as lines with bands, and the agreed Arabic vocabulary."""

from pathlib import Path

import pytest

from horus_appraisal import exhibits, model
from horus_render.charts import render_chart, validate

EXAMPLE = Path(model.__file__).parent / "examples" / "e_invoicing.yaml"


@pytest.fixture(scope="module")
def results():
    return model.Model(model.load(EXAMPLE)).run(runs=4000)


@pytest.fixture(scope="module", params=["en", "ar"])
def items(request, results):
    return request.param, exhibits.build(results, lang=request.param)


def test_every_chart_spec_validates_and_draws(items):
    lang, its = items
    charts = [i for i in its if i["spec"]["type"] != "table"]
    assert len(charts) >= 15
    for it in charts:
        assert validate(it["spec"]) == [], it["id"]
        assert it["spec"].get("source"), it["id"]
        svg = render_chart(it["spec"], width=1100, height=560, lang=lang)
        assert svg.startswith("<svg") or "<svg" in svg[:200], it["id"]
    assert exhibits.validate_all(its) == {}


def test_tables_are_complete(items):
    _, its = items
    tables = {i["id"]: i["spec"] for i in its if i["spec"]["type"] == "table"}
    assert {"appraisal_summary", "key_assumptions", "switching_values"} <= set(tables)
    for spec in tables.values():
        assert all(len(r["cells"]) + 1 == len(spec["columns"]) for r in spec["rows"])


def test_schema_points(items, results):
    _, its = items
    by_id = {i["id"]: i["spec"] for i in its}
    wf = by_id["npv_build_B"]
    assert wf["type"] == "waterfall" and len(wf["series"]) == 1 and wf["series"][0]["values"][-1] is None
    assert wf["series"][0]["values"].count(None) == 2                     # total benefits, then the net present value
    assert any("Transfers" in n or "التحويلات" in n for n in wf.get("notes", []))
    tor = by_id["tornado_B"]
    assert len(tor["series"]) == 2 and isinstance(tor["base"], float)
    rows = results["tornado"]["B"]
    assert tor["series"][0]["values"][0] == pytest.approx(rows[0]["npsv_at_low"], rel=0.01)   # low first, then high
    assert tor["series"][1]["values"][0] == pytest.approx(rows[0]["npsv_at_high"], rel=0.01)
    hist = by_id["npv_distribution_B"]
    assert hist["threshold"] == 0 and 0 <= hist["probability"] <= 1 and len(hist["bins"]["edges"]) == len(hist["bins"]["counts"]) + 1
    assert [m.get("emphasis", False) for m in hist["markers"]] == [False, True, False]
    fan = by_id["cumulative_npv_fan_B"]
    assert fan["type"] == "line" and [len(b["low"]) for b in fan["bands"]] == [10, 10]
    assert all(lo <= hi for b in fan["bands"] for lo, hi in zip(b["low"], b["high"]))
    assert len(by_id["npv_range"]["series"]) == 2
    line = by_id["simulation_uptake"]
    assert any(s.get("dash") for s in line["series"]) and line["value_format"] == "percent"


def test_arabic_labels_use_the_agreed_vocabulary(results):
    ar = exhibits.build(results, lang="ar")
    by_id = {i["id"]: i["spec"] for i in ar}
    assert "الوضع المرجعي" in by_id["npv_by_option"]["title"]
    line = by_id["simulation_uptake"]
    cf = next(s for s in line["series"] if s.get("dash"))
    assert cf["name"] == "الوضع المرجعي"
    text = repr(ar)
    assert "خط الأساس" not in text.replace("(خط الأساس)", "")              # only for the measured starting value
    assert "(أ) انضمام طوعي مع حوافز" in text and not ar[0].get("warnings")
    assert "Illustrative" not in text and "أرقام توضيحية" in text


def test_missing_arabic_labels_are_reported_not_invented(results):
    import copy

    r = copy.deepcopy(results)
    r["options"]["A"]["name_ar"] = None
    items = exhibits.build(r, lang="ar")
    assert any("No Arabic label" in w for w in items[0].get("warnings", []))


def test_extreme_probabilities_are_bounds_never_100_per_cent(results):
    """A tile shows whole per cents, so a probability above 0.99 is drawn as "99% or more" (in Arabic
    "على الأقل") rather than rounding to 100%; text uses words in Arabic, where < and > are mirrored."""
    assert exhibits.share_text(0.9996, "en") == ">99%" and exhibits.share_text(0.9996, "ar") == "أكثر من 99%"
    assert exhibits.share_text(0.004, "ar") == "أقل من 1%" and exhibits.share_text(1.0, "en") == "100%"
    for lang, word in (("en", "or more"), ("ar", "على الأقل")):
        by_id = {i["id"]: i["spec"] for i in exhibits.build(results, lang=lang)}
        for code, o in results["options"].items():
            hist, p = by_id[f"npv_distribution_{code}"], o["uncertainty"]["probability_positive"]
            if 0.99 < p < 1:
                assert hist["probability"] == 0.99 and word in hist["probability_label"]
            else:
                assert hist["probability"] == round(p, 3) and word not in hist["probability_label"]
