"""The exhibits library: every type draws valid, deterministic SVG in both themes and languages; specs are validated; numbers read well."""

from __future__ import annotations

import copy
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from horus_render import charts
from horus_render.charts import ChartSpecError, TYPES, render_chart, validate
from horus_render.charts.numfmt import localize_digits, make_format
from horus_render.charts.theme import build_theme, get_theme, load_theme, parse_tokens

PKG = Path(charts.__file__).parent
SKILL_ASSET_PATH = Path(__file__).resolve().parents[2] / "plugin" / "skills" / "horus-deliverables" / "assets" / "chart-theme.json"
REPO = Path(__file__).resolve().parents[2]
EXAMPLES = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((PKG / "examples").glob("*.json"))}
SVG = "{http://www.w3.org/2000/svg}"


def _cases():
    for name, both in EXAMPLES.items():
        for lang in ("en", "ar"):
            yield pytest.param(both[lang], lang, id=f"{name}-{lang}")


def test_every_type_has_an_example():
    assert {both["en"]["type"] for both in EXAMPLES.values()} == set(TYPES)


@pytest.mark.parametrize("spec,lang", list(_cases()))
@pytest.mark.parametrize("theme", ["obsidian", "paper"])
def test_renders_valid_standalone_svg(spec, lang, theme):
    svg = render_chart(spec, width=1100, height=560, theme=theme, lang=lang)
    root = ET.fromstring(svg)
    assert root.tag == SVG + "svg"
    assert root.get("viewBox") == "0 0 1100 560" and root.get("width") == "1100" and root.get("height") == "560"
    assert root.get("data-theme") == theme
    assert not list(root.iter(SVG + "script")) and not list(root.iter(SVG + "image")) and not list(root.iter(SVG + "foreignObject"))
    assert not re.search(r"(?:href|src)\s*=\s*[\"'](?!#)", svg) and "url(http" not in svg and "javascript:" not in svg
    assert list(root.iter(SVG + "text")), "an exhibit carries real text"


@pytest.mark.parametrize("spec,lang", list(_cases()))
def test_same_spec_same_bytes(spec, lang):
    a = render_chart(copy.deepcopy(spec), lang=lang)
    b = render_chart(copy.deepcopy(spec), lang=lang)
    assert a == b


@pytest.mark.parametrize("spec,lang", list(_cases()))
def test_theme_changes_colours_not_structure(spec, lang):
    dark = render_chart(spec, lang=lang, theme="obsidian")
    light = render_chart(spec, lang=lang, theme="paper")
    assert dark != light
    assert len(ET.fromstring(dark).findall(f".//{SVG}text")) == len(ET.fromstring(light).findall(f".//{SVG}text"))


def test_arabic_text_is_right_to_left_and_english_is_not():
    for name, both in EXAMPLES.items():
        ar = ET.fromstring(render_chart(both["ar"], lang="ar"))
        texts = [t for t in ar.iter(SVG + "text") if re.search(r"[؀-ۿ]", "".join(t.itertext()))]
        assert texts, name
        assert all(t.get("direction") == "rtl" for t in texts), name
        en = ET.fromstring(render_chart(both["en"], lang="en"))
        assert not [t for t in en.iter(SVG + "text") if t.get("direction") == "rtl"], name


def test_arabic_indic_digits_only_when_asked_and_only_in_arabic():
    spec = EXAMPLES["01-bar-npv-by-option"]
    latin = render_chart(spec["ar"], lang="ar", numerals="latn")
    indic = render_chart(spec["ar"], lang="ar", numerals="arab")
    assert re.search(r"[٠-٩]", indic) and not re.search(r"[٠-٩]", latin)
    assert render_chart(spec["en"], lang="en", numerals="arab") == render_chart(spec["en"], lang="en", numerals="latn")


def test_header_draws_title_unit_and_source_inside_the_svg():
    spec = EXAMPLES["01-bar-npv-by-option"]["en"]
    def words(svg):
        return [("".join(t.itertext())) for t in ET.fromstring(svg).iter(SVG + "text")]

    plain, headed = words(render_chart(spec, lang="en")), words(render_chart(spec, lang="en", header=True))
    assert spec["title"] not in plain and spec["title"] in headed
    assert any("Horus cost-benefit model" in t for t in headed) and not any("Horus cost-benefit model" in t for t in plain)


def test_aliases_draw_like_their_type():
    spec = copy.deepcopy(EXAMPLES["06-waterfall-npv-build"]["en"])
    spec["type"] = "bridge"
    assert render_chart(spec, lang="en") == render_chart({**spec, "type": "waterfall"}, lang="en")


def test_scale_and_panel_surface_options():
    spec = EXAMPLES["02-bar-compliance-cost-by-sector"]["en"]
    assert render_chart(spec, scale=0.8, lang="en") != render_chart(spec, lang="en")
    scatter = EXAMPLES["12-scatter-comparators"]["en"]
    assert render_chart(scatter, surface="panel", lang="en") != render_chart(scatter, lang="en")


def test_unknown_theme_language_and_tiny_box_are_refused():
    spec = EXAMPLES["01-bar-npv-by-option"]["en"]
    with pytest.raises(ValueError):
        render_chart(spec, theme="neon")
    with pytest.raises(ValueError):
        render_chart(spec, lang="fr")
    with pytest.raises(ValueError):
        render_chart(spec, width=100, height=80)


# ---- validation ------------------------------------------------------------------------------

def _bar(**over):
    spec = {"type": "bar", "categories": ["a", "b"], "series": [{"name": "s", "values": [1, 2]}]}
    spec.update(over)
    return spec


def test_examples_validate_clean():
    for name, both in EXAMPLES.items():
        for lang in ("en", "ar"):
            assert validate(both[lang]) == [], (name, lang)


@pytest.mark.parametrize("spec,fragment", [
    ("not a spec", "must be an object"),
    ({}, "no 'type'"),
    ({"type": "pie"}, "not an exhibit type"),
    ({"type": "bar"}, "no 'categories'"),
    ({"type": "bar", "categories": ["a"]}, "no 'series'"),
    (_bar(series=[{"name": "s", "values": [1]}]), "same length"),
    (_bar(series=[{"name": "s", "values": [1, "x"]}]), "not a number"),
    (_bar(series=[{"name": "s"}]), "no 'values'"),
    (_bar(categories=["a", "a"]), "same label"),
    (_bar(highlight="zzz"), "neither a category nor a series"),
    (_bar(categories=[str(i) for i in range(50)], series=[{"name": "s", "values": list(range(50))}]), "too many to label"),
    ({"type": "stacked_bar", "normalize": True, "categories": ["a", "b"], "series": [{"name": "s", "values": [1, -2]}, {"name": "t", "values": [1, 2]}]}, "cannot be negative"),
    ({"type": "waterfall", "categories": ["a", "b"], "series": [{"name": "s", "values": [1, None]}, {"name": "t", "values": [1, 2]}]}, "one series"),
    ({"type": "tornado", "categories": ["a"], "series": [{"name": "s", "values": [1]}]}, "needs 2 series"),
    ({"type": "line", "categories": ["2020"], "series": [{"name": "s", "values": [1]}]}, "at least two points"),
    ({"type": "histogram", "values": [1, 2]}, "at least five numbers"),
    ({"type": "histogram", "values": [3, 3, 3, 3, 3, 3]}, "no distribution"),
    ({"type": "range", "categories": ["a"], "series": [{"name": "s", "values": [1]}, {"name": "t", "values": [2]}, {"name": "u", "values": [3]}, {"name": "v", "values": [4]}]}, "two or three series"),
    ({"type": "scatter", "points": [{"label": "a", "x": 1, "y": 1}]}, "at least 3 points"),
    ({"type": "heatmap", "rows": ["a", "b"], "cols": ["c"], "values": [[1], [1, 2]]}, "2 rows and 1 columns"),
    ({"type": "gantt", "tasks": [{"label": "a", "start": "x", "end": "2027"}]}, "needs a 'start' and an 'end'"),
    ({"type": "gantt", "tasks": [{"label": "a", "start": "2028", "end": "2027"}]}, "ends before it starts"),
])
def test_validation_messages_are_plain_and_specific(spec, fragment):
    problems = validate(spec)
    assert problems, spec
    assert any(fragment in p for p in problems), problems
    with pytest.raises(ChartSpecError) as caught:
        render_chart(spec)
    assert caught.value.problems == problems and isinstance(caught.value, ValueError)


def test_every_type_refuses_an_empty_spec_without_crashing():
    for kind in TYPES:
        if kind == "matrix":
            continue
        assert validate({"type": kind}), kind
        with pytest.raises(ChartSpecError):
            render_chart({"type": kind})


def test_all_problems_are_reported_at_once():
    spec = _bar(categories=["a", "a", "c"], series=[{"name": "s", "values": [1, "x"]}])
    assert len(validate(spec)) >= 2


def test_null_values_are_gaps_not_errors():
    assert validate(_bar(series=[{"name": "s", "values": [1, None]}])) == []
    assert "<svg" in render_chart(_bar(series=[{"name": "s", "values": [1, None]}]), lang="en")


# ---- graceful degradation -------------------------------------------------------------------------

def test_long_labels_turn_columns_into_bars_and_stay_inside():
    cats = ["A very long category name that cannot sit under a column %d" % i for i in range(6)]
    spec = _bar(categories=cats, series=[{"name": "s", "values": [6, 5, 4, 3, 2, 1]}])
    root = ET.fromstring(render_chart(spec, width=700, height=480, lang="en"))
    assert not [t for t in root.iter(SVG + "text") if t.get("transform")], "no rotated text, ever"


def test_negative_bars_draw_and_are_labelled_with_a_real_minus():
    svg = render_chart(_bar(series=[{"name": "s", "values": [-3.5, 2.0]}], highlight=False), lang="en")
    assert "−3.5" in svg


def test_stacked_share_bars_label_segments_as_percentages():
    svg = render_chart(EXAMPLES["05-stacked-share-who-pays"]["en"], lang="en")
    assert len(re.findall(r">\d+%<", svg)) >= 9


# ---- number formatting -----------------------------------------------------------------------------

def fmt(values, spec=None, lang="en", numerals="latn"):
    return make_format(values, spec or {}, lang, numerals)


def test_minus_is_a_real_minus_and_plus_is_opt_in():
    f = fmt([-4.2, 3.0])
    assert f(-4.2) == "−4.2" and f(3.0) == "3.0" and f(3.0, sign=True) == "+3.0"
    assert f(0.0, sign=True) == "0.0"


def test_one_count_of_decimals_for_the_whole_exhibit():
    f = fmt([1.9, 4.25, 3])
    assert f(1.9).count(".") == f(3).count(".") == 1 or f(3) == "3.0"


def test_thousands_separators_and_three_significant_figures():
    f = fmt([12345, 9876])
    assert f(12345) == "12,300" and f(9876) == "9,880"


def test_millions_and_billions_are_words_of_the_language():
    assert fmt([2_000_000, 1_800_000_000])(1_800_000_000).endswith("bn")
    assert fmt([2_500_000, 3_100_000])(2_500_000) == "2.5m"
    ar = fmt([2_500_000, 3_100_000], lang="ar")(2_500_000)
    assert ar.endswith("مليون") and " " in ar
    assert fmt([2.5e9, 3.1e9], lang="ar")(2.5e9).endswith("مليار")


def test_a_small_value_beside_a_large_one_never_prints_as_zero():
    f = fmt([2_500_000, 1_800_000_000])
    assert f(2_500_000) != "0.00bn" and not re.fullmatch(r"0(\.0+)?bn", f(2_500_000))


def test_percent_and_share_kinds():
    assert fmt([0.12, 0.5], {"value_format": "share"})(0.12) == "12%"
    assert fmt([12.5, 20.0], {"value_format": "percent"})(12.5) in ("12.5%", "13%")
    assert fmt([12.5], {"value_format": {"kind": "percent", "decimals": 1}})(12.5) == "12.5%"


def test_arabic_numerals_use_arabic_separators_and_percent_sign():
    f = fmt([12.5], {"value_format": {"kind": "percent", "decimals": 1}}, lang="ar", numerals="arab")
    assert f(12.5) == "١٢٫٥٪"
    assert fmt([1234.0, 56.5], lang="ar", numerals="arab")(1234.0).startswith("١٬")
    assert fmt([12.5], {"value_format": "percent"}, lang="en", numerals="arab")(12.5).endswith("%")


def test_explicit_decimals_and_missing_values():
    f = fmt([1.234, 5.678], {"decimals": 2})
    assert f(1.234) == "1.23" and f(None) == "–" and f(float("nan")) == "–"


def test_free_text_digits_follow_the_numeral_system_but_codes_do_not():
    assert localize_digits("Option 12.5% in 2030, EVD-0142", "arab") == "Option ١٢٫٥٪ in ٢٠٣٠, EVD-0142"
    assert localize_digits("Option 12.5%", "latn") == "Option 12.5%"


# ---- theme -------------------------------------------------------------------------------------------

def test_theme_file_agrees_with_the_brand_tokens():
    tokens = parse_tokens((REPO / "brand" / "assets" / "tokens.css").read_text(encoding="utf-8"))
    built = build_theme(tokens)
    for copy_path in (PKG / "data" / "chart-theme.json", REPO / "plugin" / "skills" / "horus-deliverables" / "assets" / "chart-theme.json"):
        shipped = json.loads(copy_path.read_text(encoding="utf-8"))
        assert shipped == built, f"{copy_path} is out of date: run python -m horus_render.charts.theme --write"


def test_theme_carries_the_brand_colours():
    t = load_theme()["themes"]
    assert t["obsidian"]["surface"].upper() == "#08090B" and t["obsidian"]["accent"].upper() == "#D4AE5A"
    assert t["paper"]["surface"].upper() == "#FFFFFF" and t["paper"]["ink"]["title"].upper() == "#08090B"


def test_theme_contrast_and_colour_vision_checks_hold():
    for name, c in load_theme()["checks"].items():
        assert c["text_contrast"]["title"] >= 7 and c["text_contrast"]["body"] >= 7 and c["text_contrast"]["label"] >= 4.5, name
        assert c["accent_contrast"] >= 3 and c["accent_text_contrast"] >= 4.5, name
        assert c["accent_vs_neutral_min"] >= 8, name
        assert c["sign_pair"] >= 15 and c["sign_pair_cvd"] >= 6, name
        assert c["categorical_first_three_min_cvd"] >= 8 and c["categorical_all_pairs_min_cvd"] >= 8, name
        assert c["sequential_monotone"] and c["sequential_lightness_steps_min"] >= 0.06, name
        # The categorical set is gold plus neutrals, so what it guarantees is: every slot is at least 3:1 on its
        # surface, slots differ in lightness (the real separator in print), and only gold carries a hue.
        assert all(x >= 3 for x in c["categorical_contrast"]), name
        assert c["categorical_lightness_step_min"] >= 0.05 and c["categorical_max_chroma_non_gold"] <= 0.04, name


def test_the_package_needs_only_the_standard_library():
    banned = re.compile(r"^\s*(?:import|from)\s+(?:numpy|PIL|fitz|matplotlib|fontTools|brotli|horus_render\.(?:engine|build|spec|cli))\b", re.M)
    for path in PKG.glob("*.py"):
        if path.name in ("gallery.py", "build_metrics.py"):
            continue  # review and build tools, not the runtime
        assert not banned.search(path.read_text(encoding="utf-8")), path.name


def test_every_example_in_the_reference_file_draws():
    text = (REPO / "plugin" / "skills" / "horus-deliverables" / "references" / "exhibits.md").read_text(encoding="utf-8")
    blocks = re.findall(r"\n    (\{.*?\})\n\n", text, re.S)
    specs = [json.loads(re.sub(r"\n    ", "\n", b)) for b in blocks]
    assert {s["type"] for s in specs} == set(TYPES)
    for spec in specs:
        assert validate(spec) == [], spec["type"]
        for lang in ("en", "ar"):
            render_chart(spec, lang=lang)


# ---- gold is the only accent; neutrals carry the rest -------------------------------------------

def _hue_free(hex_colour: str, limit: float = 0.04) -> bool:
    from horus_render.charts import color as C

    return C.to_oklch(hex_colour)[1] <= limit


@pytest.mark.parametrize("theme_name", ["obsidian", "paper"])
def test_categorical_set_is_gold_then_neutrals_of_different_lightness(theme_name):
    from horus_render.charts import color as C

    th = load_theme()["themes"][theme_name]
    cat = th["categorical"]
    assert cat[0].upper() == th["accent"].upper() and len(cat) == 4
    assert all(_hue_free(c) for c in cat[1:]), "only gold may carry a hue"
    lightness = [C.to_oklch(c)[0] for c in cat]
    assert min(abs(a - b) for i, a in enumerate(lightness) for b in lightness[i + 1:]) >= 0.05
    assert load_theme()["checks"][theme_name]["categorical_max_chroma_non_gold"] <= 0.04


def test_no_blue_teal_or_purple_survives_in_the_theme_files():
    for path in (PKG / "data" / "chart-theme.json", SKILL_ASSET_PATH):
        text = path.read_text(encoding="utf-8").upper()
        for hexval in ("#7AACF6", "#23716A", "#8D6EB9", "#5E8ECE", "#004943", "#684D92"):
            assert hexval not in text, (path, hexval)


def test_the_two_theme_copies_are_identical():
    assert (PKG / "data" / "chart-theme.json").read_bytes() == SKILL_ASSET_PATH.read_bytes()


@pytest.mark.parametrize("theme_name", ["obsidian", "paper"])
def test_second_line_is_neutral_and_dashed_and_labelled_at_its_end(theme_name):
    spec = {"type": "line", "categories": ["2026", "2027", "2028"],
            "series": [{"name": "Option A", "values": [1, 2, 3]}, {"name": "Option B", "values": [1, 1.5, 2]}]}
    svg = render_chart(spec, theme=theme_name, lang="en")
    th = load_theme()["themes"][theme_name]
    assert th["categorical"][1].upper() in svg.upper()
    assert "stroke-dasharray" in svg
    assert "Option A" in svg and "Option B" in svg


def test_highlight_by_category_colours_the_marks_gold_even_with_several_series():
    th = load_theme()["themes"]["obsidian"]
    gold = th["accent"].upper()
    cats = ["North", "South", "East"]
    for spec in ({"type": "bar", "categories": cats, "series": [{"name": "s", "values": [3, 2, 1]}], "highlight": {"category": "South"}},
                 {"type": "bar", "categories": cats, "series": [{"name": "s", "values": [3, 2, 1]}, {"name": "t", "values": [1, 2, 3]}],
                  "highlight": {"category": "South"}, "orientation": "vertical"},
                 {"type": "bar", "categories": cats, "series": [{"name": "s", "values": [3, 2, 1]}, {"name": "t", "values": [1, 2, 3]}],
                  "highlight": {"category": "South"}, "orientation": "horizontal"}):
        rects = re.findall(r"<rect[^>]*fill=\"(#[0-9A-Fa-f]{6})\"", render_chart(spec, theme="obsidian", lang="en"))
        golds = [r for r in rects if r.upper() == gold]
        assert len(golds) == len(spec["series"]), spec["series"]
    # and with highlight off, no bar is gold
    plain = {"type": "bar", "categories": cats, "series": [{"name": "s", "values": [3, 2, 1]}], "highlight": False}
    assert gold not in re.findall(r"<rect[^>]*fill=\"(#[0-9A-Fa-f]{6})\"", render_chart(plain, theme="obsidian", lang="en").upper())


def test_range_validator_accepts_the_central_series_the_renderer_draws():
    spec = {"type": "range", "categories": ["a", "b"], "series": [{"name": "low", "values": [1, 2]}, {"name": "high", "values": [5, 6]},
                                                                  {"name": "central", "values": [3, 4]}]}
    assert validate(spec) == []
    assert "<svg" in render_chart(spec, lang="en")


def test_unknown_and_misspelt_keys_are_reported_with_a_suggestion():
    spec = {"type": "bar", "categores": ["a"], "series": [{"name": "s", "values": [1]}]}
    assert "unknown key 'categores'; did you mean 'categories'?" in validate(spec)
    assert any("unknown key 'zzzzqq'" in p for p in validate({"type": "bar", "categories": ["a"], "series": [{"name": "s", "values": [1]}], "zzzzqq": 1}))
    with pytest.raises(ChartSpecError):
        render_chart(spec)


def test_every_shipped_example_and_the_slide_engine_examples_use_known_keys():
    import yaml

    def walk(o):
        if isinstance(o, dict):
            if o.get("type") in TYPES and any(k in o for k in ("series", "points", "rows", "phases", "tasks", "values")):
                assert not [p for p in validate(o) if "unknown key" in p], (o.get("title"), validate(o))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    engine = PKG.parent / "examples"
    for path in sorted(engine.glob("*.yaml")):
        walk(yaml.safe_load(path.read_text(encoding="utf-8")))
    for path in sorted((PKG / "examples").glob("*.json")):
        walk(json.loads(path.read_text(encoding="utf-8")))
