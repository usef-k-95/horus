"""Exhibits as data: chart and table specifications built from a results file.

This is the only place the appraisal toolkit describes a chart. It emits specs in the schema of the
rendering engine's exhibits library (`horus_render.charts`, documented in
plugin/skills/horus-deliverables/references/exhibits.md) and table specs for the engine's HTML
tables; it never draws. Every chart spec is checked with `horus_render.charts.validate()` when the
library is importable. Labels come in English or Arabic (`lang`): names from the specification's
`label_ar` fields and standard terms from the glossary below; a missing Arabic label is reported,
never invented.

    from horus_appraisal import exhibits
    items = exhibits.build(results, lang="ar")      # [{"id", "purpose", "spec"}]
    problems = exhibits.validate_all(items)         # {id: [problems]}; empty when every spec is drawable
"""

from __future__ import annotations

import math

TERMS = {
    "npv": ("Net present social value", "صافي القيمة الاجتماعية الحالية"),
    "pv_costs": ("Present value of costs", "القيمة الحالية للتكاليف"),
    "pv_benefits": ("Present value of benefits", "القيمة الحالية للمنافع"),
    "costs": ("Costs", "التكاليف"),
    "benefits": ("Benefits", "المنافع"),
    "total_benefits": ("Total benefits", "إجمالي المنافع"),
    "bcr": ("Benefit-cost ratio", "نسبة المنافع إلى التكاليف"),
    "rank": ("Rank", "الترتيب"),
    "option": ("Option", "البديل"),
    "counterfactual": ("Counterfactual", "الوضع المرجعي"),
    "prob_positive": ("Chance the net present social value is positive", "احتمال أن يكون صافي القيمة الاجتماعية الحالية موجبًا"),
    "prob_label": ("of simulations return more than they cost", "من المحاكاة تفوق منافعها تكاليفها"),
    "prob_at_least": ("or more of simulations return more than they cost", "على الأقل من المحاكاة تفوق منافعها تكاليفها"),
    "prob_at_most": ("or fewer of simulations return more than they cost", "على الأكثر من المحاكاة تفوق منافعها تكاليفها"),
    "range": ("Range, 8 in 10 simulations", "النطاق في 8 من كل 10 محاكاة"),
    "p10": ("Low (P10)", "الحد الأدنى (المئين 10)"),
    "p90": ("High (P90)", "الحد الأعلى (المئين 90)"),
    "median": ("Median", "الوسيط"),
    "band80": ("8 in 10 simulations", "8 من كل 10 محاكاة"),
    "band50": ("Half of simulations", "نصف المحاكاة"),
    "low_value": ("Low value of the assumption", "القيمة الدنيا للافتراض"),
    "high_value": ("High value of the assumption", "القيمة العليا للافتراض"),
    "break_even": ("Break-even", "نقطة التعادل"),
    "source_model": ("Horus cost-benefit model", "نموذج حورس لتحليل التكلفة والعائد"),
    "source_mc": ("Horus Monte Carlo simulation", "محاكاة مونت كارلو في نموذج حورس"),
    "source_sim": ("Horus impact simulation", "محاكاة الأثر في نموذج حورس"),
    "source_dist": ("Horus distributional analysis", "التحليل التوزيعي في نموذج حورس"),
    "source_mca": ("Horus multi-criteria assessment", "التقييم متعدد المعايير في نموذج حورس"),
    "illustrative": ("Illustrative figures.", "أرقام توضيحية."),
    "central": ("central case", "الحالة الأساسية"),
    "seed": ("seed", "البذرة العشوائية"),
    "simulations": ("simulations", "محاكاة"),
    "present_value": ("present value", "القيمة الحالية"),
    "prices": ("prices", "بأسعار"),
    "to": ("to", "إلى"),
    "per": ("per", "لكل"),
    "discounted_at": ("Discounted at", "بمعدل خصم"),
    "rounded": ("Figures are rounded, so they may not add up.", "الأرقام مقربة، لذا قد لا يتطابق مجموعها."),
    "a_year_real": ("a year in real terms", "سنويًا بالأسعار الثابتة"),
    "schedule": ("Discounted with the", "مخصومة وفق جدول"),
    "transfers_note": ("Transfers between parties are left out of the social total:", "التحويلات بين الأطراف مستبعدة من الإجمالي الاجتماعي:"),
    "scenario": ("Scenario", "السيناريو"),
    "assumption": ("Assumption", "الافتراض"),
    "value": ("Value", "القيمة"),
    "range_col": ("Range", "النطاق"),
    "basis": ("Basis", "الأساس"),
    "record": ("Record", "السجل"),
    "switching_value": ("Switching value", "قيمة التحول"),
    "within_range": ("Within the stated range", "داخل النطاق المحدد"),
    "yes": ("Yes", "نعم"),
    "no": ("No", "لا"),
    "none_found": ("None in the range searched", "لا توجد ضمن النطاق الذي بُحث فيه"),
    "net_per_unit": ("Net effect", "الأثر الصافي"),
    "cost_to_income": ("Cost as a share of turnover", "التكلفة كنسبة من حجم الأعمال"),
    "fiscal": ("Cumulative net effect on the public budget", "الأثر الصافي التراكمي على الموازنة العامة"),
    "real_terms": ("real terms", "بالأسعار الثابتة"),
    "score": ("Score from 0 (weakest) to 1 (strongest)", "الدرجة من 0 (الأضعف) إلى 1 (الأقوى)"),
    "fan_title": ("Cumulative net present social value over time", "صافي القيمة الاجتماعية الحالية التراكمي عبر الزمن"),
    "cost_benefit_title": ("Costs and benefits by option against the counterfactual", "التكاليف والمنافع لكل بديل مقارنةً بالوضع المرجعي"),
    "npv_title": ("Net present social value by option against the counterfactual", "صافي القيمة الاجتماعية الحالية لكل بديل مقارنةً بالوضع المرجعي"),
    "waterfall_title": ("How the net present social value builds up", "مكونات صافي القيمة الاجتماعية الحالية"),
    "range_title": ("Range of net present social value in the simulations", "نطاق صافي القيمة الاجتماعية الحالية في المحاكاة"),
    "hist_title": ("Distribution of net present social value", "توزيع صافي القيمة الاجتماعية الحالية"),
    "tornado_title": ("Net present social value when one assumption moves to its low or high value", "صافي القيمة الاجتماعية الحالية عند تحريك افتراض واحد إلى قيمته الدنيا أو العليا"),
    "incidence_title": ("Net effect by group", "الأثر الصافي حسب الفئة"),
    "burden_title": ("Cost as a share of turnover by group", "التكلفة كنسبة من حجم الأعمال حسب الفئة"),
    "scenario_title": ("Net present social value under each scenario", "صافي القيمة الاجتماعية الحالية في كل سيناريو"),
    "mca_title": ("Options against the criteria", "البدائل مقابل المعايير"),
    "summary_title": ("Appraisal summary", "ملخص التقييم"),
    "assumptions_title": ("Assumptions that move the result most", "الافتراضات الأكثر تأثيرًا في النتيجة"),
    "switching_title": ("Values at which the answer changes", "القيم التي تتغير عندها النتيجة"),
    "one_way": ("one-way sensitivity", "تحليل الحساسية أحادي المتغير"),
}
CURRENCY_AR = {"EGP": "جنيه", "SAR": "ريال سعودي", "AED": "درهم إماراتي", "QAR": "ريال قطري", "KWD": "دينار كويتي", "BHD": "دينار بحريني", "OMR": "ريال عماني",
               "USD": "دولار أمريكي", "EUR": "يورو", "GBP": "جنيه إسترليني", "JOD": "دينار أردني", "MAD": "درهم مغربي"}
SCALE_AR = {"thousand": "ألف", "million": "مليون", "billion": "مليار"}


def share_text(p: float, lang: str) -> str:
    """A probability from simulations: never 0 or 100 per cent unless every run agrees; in Arabic in words,
    because a mirrored < or > in right-to-left text is easily misread."""
    if 0 < p < 0.01:
        return "أقل من 1%" if lang == "ar" else "<1%"
    if 0.99 < p < 1:
        return "أكثر من 99%" if lang == "ar" else ">99%"
    return f"{p * 100:.0f}%"


def term(key: str, lang: str) -> str:
    en, ar = TERMS[key]
    return ar if lang == "ar" else en


def money_unit(results: dict, lang: str) -> str:
    unit = results["conventions"]["unit"]
    if lang != "ar":
        return unit
    cur = results["conventions"]["currency"]
    scale = next((SCALE_AR[w] for w in SCALE_AR if w in unit.lower()), "")
    return f"{scale} {CURRENCY_AR.get(cur, cur)}".strip()


def horizon(results: dict, lang: str) -> str:
    h, base = results["conventions"]["horizon"], results["conventions"]["price_base_year"]
    if lang == "ar":
        return f"{h['start_year']} إلى {h['end_year']}، بأسعار {base}"
    return f"{h['start_year']} to {h['end_year']}, {base} prices"


def _sig(x, figures=3):
    if x is None or not isinstance(x, (int, float)) or not math.isfinite(x):
        return None
    if x == 0:
        return 0.0
    digits = figures - int(math.floor(math.log10(abs(x)))) - 1
    v = round(x, digits)
    return float(v) if digits > 0 else float(int(v))


def _fmt(x, figures=3, pct=False, lang="en") -> str:
    if x is None:
        return "–" if lang != "ar" else "–"
    if pct:
        return f"{x * 100:.0f}%"
    v = _sig(x, figures)
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    if v == int(v) and abs(v) >= 10:
        return f"{int(v)}"
    return f"{v:,.{max(0, figures - 1 - int(math.floor(math.log10(abs(v)))) if v else 0)}f}".rstrip("0").rstrip(".") if v != 0 else "0"


class _Labels:
    def __init__(self, results: dict, lang: str):
        self.results, self.lang, self.missing = results, lang, set()

    def name(self, obj: dict, en_key="name", ar_key="name_ar") -> str:
        if self.lang == "ar":
            v = obj.get(ar_key) or obj.get("label_ar")
            if not v:
                self.missing.add(obj.get(en_key) or obj.get("label") or "?")
                return obj.get(en_key) or obj.get("label") or "?"
            return v
        return obj.get(en_key) or obj.get("label") or "?"

    def option(self, code: str) -> str:
        if code == "CF":
            cf = self.results["counterfactual"]
            return self.name({"name": cf["name"], "name_ar": cf.get("name_ar")})
        o = self.results["options"][code]
        return self.name({"name": o["name"], "name_ar": o.get("name_ar")})

    def line(self, line: dict) -> str:
        return self.name({"name": line.get("label") or line["name"], "name_ar": line.get("label_ar")})

    def assumption(self, row: dict) -> str:
        return self.name({"name": row.get("label") or row["assumption"], "name_ar": row.get("label_ar")})


def _source(results: dict, lang: str, kind: str = "source_model", method: str | None = None) -> str:
    head = term(kind, lang) + ((("، " if lang == "ar" else ", ") + term(method, lang)) if method else "")
    seed = f"{term('seed', lang)} {results['seed']}"
    h = results["inputs_hash"][:8]
    tail = (" " + term("illustrative", lang)) if results.get("illustrative") else ""
    if lang == "ar":
        return f"{head} (horus_appraisal {results['horus_appraisal']}، المواصفة {h}، {seed}).{tail}"
    return f"{head} (horus_appraisal {results['horus_appraisal']}, spec {h}, {seed}).{tail}"


def _discount_note(results: dict, lang: str) -> str:
    d = results["conventions"]["discounting"]
    if d.get("name") == "flat":
        rate = next((a for a in results["assumptions"] if a["name"] == d.get("rate_assumption")), {}).get("value")
        if isinstance(rate, (int, float)):
            return f"{term('discounted_at', lang)} {rate * 100:g}% {term('a_year_real', lang)}."
    return f"{term('schedule', lang)} {d.get('name')}."


def build(results: dict, lang: str = "en", options: list[str] | None = None, top: int = 8) -> list[dict]:
    """Every standard exhibit for a results file, in one language."""
    L = _Labels(results, lang)
    codes = options or list(results["options"])
    money = money_unit(results, lang)
    hz = horizon(results, lang)
    pv_unit = f"{money}، {term('present_value', lang)}، {hz}" if lang == "ar" else f"{money}, {term('present_value', lang)}, {hz}"
    items: list[dict] = []
    opts = results["options"]
    best = min(codes, key=lambda c: opts[c]["social"]["rank"])
    names = {c: L.option(c) for c in codes}

    # 1. NPV by option
    notes = [_discount_note(results, lang)]
    mc = results.get("monte_carlo")
    if mc:
        p = opts[best].get("uncertainty", {}).get("probability_positive")
        if p is not None:
            shown = share_text(p, lang)
            notes.append(f"{names[best]}: {shown} {term('prob_label', lang)}.")
    items.append({"id": "npv_by_option", "purpose": "which option is worth most to society",
                  "spec": {"type": "bar", "title": term("npv_title", lang), "unit": pv_unit, "categories": [names[c] for c in codes],
                           "series": [{"name": term("npv", lang), "values": [_sig(opts[c]["social"]["npsv"]) for c in codes]}],
                           "highlight": names[best], "sort": "none", "source": _source(results, lang), "notes": notes}})
    # 2. Costs and benefits
    items.append({"id": "costs_and_benefits", "purpose": "the scale of costs against benefits",
                  "spec": {"type": "bar", "title": term("cost_benefit_title", lang), "unit": pv_unit, "categories": [names[c] for c in codes],
                           "series": [{"name": term("costs", lang), "values": [_sig(opts[c]["social"]["pv_costs"]) for c in codes]},
                                      {"name": term("benefits", lang), "values": [_sig(opts[c]["social"]["pv_benefits"]) for c in codes]}],
                           "highlight": {"series": term("benefits", lang), "category": names[best]}, "sort": "none", "source": _source(results, lang)}})
    # 3. Waterfall per option
    for c in codes:
        lines = [ln for ln in opts[c]["lines"] if ln["in_social_total"] and abs(ln["signed_pv"]) > 0]
        ben = [ln for ln in lines if ln["kind"] == "benefit"]
        cost = [ln for ln in lines if ln["kind"] == "cost"]
        if not lines:
            continue
        cats = [L.line(ln) for ln in ben] + [term("total_benefits", lang)] + [L.line(ln) for ln in cost] + [term("npv", lang)]
        vals = [_sig(ln["signed_pv"]) for ln in ben] + [None] + [_sig(ln["signed_pv"]) for ln in cost] + [None]
        if len(set(cats)) != len(cats):
            cats = [f"{x} ({i + 1})" if cats.count(x) > 1 else x for i, x in enumerate(cats)]
        transfers = [L.line(ln) for ln in opts[c]["lines"] if not ln["in_social_total"] and abs(ln["signed_pv"]) > 0]
        spec = {"type": "waterfall", "title": f"{term('waterfall_title', lang)}: {names[c]}", "unit": pv_unit, "categories": cats,
                "series": [{"name": term("present_value", lang), "values": vals}], "source": _source(results, lang)}
        if transfers:
            spec["notes"] = [term("transfers_note", lang) + " " + ("، " if lang == "ar" else ", ").join(transfers) + "."]
        items.append({"id": f"npv_build_{c}", "purpose": "what the net present value is made of", "spec": spec})
    if mc:
        # 4. Range by option (two series: P10 and P90; the medians go in a note)
        med = ("، " if lang == "ar" else ", ").join(f"{names[c]} {_fmt(opts[c]['uncertainty']['p50'])}" for c in codes)
        items.append({"id": "npv_range", "purpose": "how sure the ranking is",
                      "spec": {"type": "range", "title": term("range_title", lang), "unit": pv_unit, "categories": [names[c] for c in codes],
                               "series": [{"name": term("p10", lang), "values": [_sig(opts[c]["uncertainty"]["p10"]) for c in codes]},
                                          {"name": term("p90", lang), "values": [_sig(opts[c]["uncertainty"]["p90"]) for c in codes]}],
                               "sort": "none", "notes": [f"{term('median', lang)}: {med}."], "source": _source(results, lang, "source_mc")}})
        # 5. Histogram per option: binned counts from every run, exact percentiles and probability
        for c in codes:
            m = mc["options"][c]
            title = f"{term('hist_title', lang)}: {names[c]}، {mc['runs']:,} {term('simulations', lang)}" if lang == "ar" else f"{term('hist_title', lang)}: {names[c]}, {mc['runs']:,} {term('simulations', lang)}"
            markers = [{"value": _sig(m["p10"], 4), "label": "المئين 10" if lang == "ar" else "P10"},
                       {"value": _sig(m["p50"], 4), "label": term("median", lang), "emphasis": True},
                       {"value": _sig(m["p90"], 4), "label": "المئين 90" if lang == "ar" else "P90"}]
            p = m["probability_positive"]
            shown_p, label = round(p, 3), term("prob_label", lang)
            if 0.99 < p < 1 or 0 < p < 0.01:   # the tile shows whole per cents: give the bound, never 100% or 0%
                shown_p, label = (0.99, term("prob_at_least", lang)) if p > 0.5 else (0.01, term("prob_at_most", lang))
            items.append({"id": f"npv_distribution_{c}", "purpose": "the spread of outcomes and the chance of a positive return",
                          "spec": {"type": "histogram", "title": title, "unit": pv_unit,
                                   "bins": {"edges": m["histogram"]["edges"], "counts": m["histogram"]["counts"]},
                                   "threshold": 0, "probability": shown_p, "markers": markers, "probability_label": label,
                                   "source": _source(results, lang, "source_mc")}})
        # 6. Fan chart of cumulative NPV for the best option
        bands = mc["options"][best]["cumulative_bands"]
        years = [str(y) for y in range(results["conventions"]["horizon"]["start_year"], results["conventions"]["horizon"]["end_year"] + 1)]
        items.append({"id": f"cumulative_npv_fan_{best}", "purpose": "when the leading option pays back, with its uncertainty",
                      "spec": {"type": "line", "title": f"{term('fan_title', lang)}: {names[best]}", "unit": pv_unit, "categories": years,
                               "series": [{"name": term("median", lang), "values": [_sig(v) for v in bands["p50"]]}],
                               "bands": [{"name": term("band80", lang), "low": [_sig(v) for v in bands["p10"]], "high": [_sig(v) for v in bands["p90"]]},
                                         {"name": term("band50", lang), "low": [_sig(v) for v in bands["p25"]], "high": [_sig(v) for v in bands["p75"]]}],
                               "annotations": [{"type": "line", "value": 0, "label": term("break_even", lang)}], "source": _source(results, lang, "source_mc")}})
    # 7. Tornado per option
    for c in codes:
        rows = (results.get("tornado") or {}).get(c) or []
        rows = [r for r in rows if r["swing"] > 0][:top]
        if len(rows) < 1:
            continue
        cats = [L.assumption(r) for r in rows]
        spec = {"type": "tornado", "title": f"{term('tornado_title', lang)}: {names[c]}", "unit": pv_unit, "base": _sig(rows[0]["base"]), "categories": cats,
                "series": [{"name": term("low_value", lang), "values": [_sig(r["npsv_at_low"]) for r in rows], "labels": [_input_label(r["low_input"], r.get("central_input")) for r in rows]},
                           {"name": term("high_value", lang), "values": [_sig(r["npsv_at_high"]) for r in rows], "labels": [_input_label(r["high_input"], r.get("central_input")) for r in rows]}],
                "source": _source(results, lang, method="one_way")}
        lo = min(min(r["npsv_at_low"], r["npsv_at_high"]) for r in rows)
        hi = max(max(r["npsv_at_low"], r["npsv_at_high"]) for r in rows)
        if lo < 0 < hi:
            spec["annotations"] = [{"type": "line", "value": 0, "label": term("break_even", lang)}]
        items.append({"id": f"tornado_{c}", "purpose": "which assumptions drive the answer", "spec": spec})
    # 8. Simulation paths: adoption shares (weighted by population when it is given) and stock-flow backlogs
    years = [str(y) for y in range(results["conventions"]["horizon"]["start_year"], results["conventions"]["horizon"]["end_year"] + 1)]
    for name, sim in (results.get("simulations") or {}).items():
        series = sim.get("series") or {}
        if sim.get("model") == "adoption" and "share" in series:
            percent = True
        elif sim.get("model") == "stock_flow" and "end" in series:
            percent = False
        else:
            continue
        lines = []
        for w in ["CF"] + codes:
            if percent:
                if "adopters" in series and "population" in series and w in series["adopters"]:
                    ad, pop = series["adopters"][w], series["population"][w]
                    vals = [100.0 * sum(ad[g][i] for g in ad) / sum(pop[g][i] for g in pop) for i in range(len(years))]
                elif w in series["share"]:
                    data = series["share"][w]
                    vals = [100.0 * sum(v[i] for v in data.values()) / len(data) for i in range(len(years))]
                else:
                    continue
            else:
                if w not in series["end"]:
                    continue
                data = series["end"][w]
                vals = [sum(v[i] for v in data.values()) for i in range(len(years))]
            entry = {"name": L.option(w), "values": [_sig(v) for v in vals]}
            if w == "CF":
                entry["dash"] = True
            lines.append(entry)
        if len(lines) < 2:
            continue
        title = L.name({"name": sim.get("label") or name, "name_ar": sim.get("label_ar")})
        spec = {"type": "line", "title": title, "categories": years, "series": lines, "highlight": names[best], "source": _source(results, lang, "source_sim")}
        if percent:
            spec.update({"unit": "٪ من المنشآت" if lang == "ar" else "Per cent", "value_format": "percent"})
        else:
            spec["unit"] = sim.get("unit") or ""
        items.append({"id": f"simulation_{name}", "purpose": "how the outcome moves over time under each option and the counterfactual", "spec": spec})
    # 9. Incidence by group
    dist_codes = [c for c in codes if opts[c].get("distribution")]
    if dist_codes:
        groups = [r["group"] for r in opts[dist_codes[0]]["distribution"]["rows"]]
        group_labels = _group_labels(results, groups, lang, L)
        per_unit = opts[dist_codes[0]]["distribution"].get("per_unit_unit")
        if per_unit and all(r.get("net_per_unit") is not None for c in dist_codes for r in opts[c]["distribution"]["rows"]):
            unit = _per_unit_label(results, per_unit, lang) + ("، " if lang == "ar" else ", ") + term("present_value", lang)
            items.append({"id": "incidence_by_group", "purpose": "who gains and who pays, per member of each group",
                          "spec": {"type": "bar", "title": term("incidence_title", lang), "unit": unit, "categories": group_labels,
                                   "series": [{"name": names[c], "values": [_sig(r["net_per_unit"]) for r in opts[c]["distribution"]["rows"]]} for c in dist_codes[:5]],
                                   "highlight": {"series": names[best]} if best in dist_codes else False, "sort": "none", "source": _source(results, lang, "source_dist")}})
        if all(r.get("cost_to_income") is not None for c in dist_codes for r in opts[c]["distribution"]["rows"]):
            items.append({"id": "burden_by_group", "purpose": "whether the burden is proportionate across groups (the SME test)",
                          "spec": {"type": "bar", "title": term("burden_title", lang), "unit": "٪" if lang == "ar" else "Per cent", "value_format": {"kind": "share", "decimals": 2},
                                   "categories": group_labels,
                                   "series": [{"name": names[c], "values": [_sig(r["cost_to_income"]) for r in opts[c]["distribution"]["rows"]]} for c in dist_codes[:5]],
                                   "highlight": {"series": names[best]} if best in dist_codes else False, "sort": "none", "source": _source(results, lang, "source_dist")}})
    # 10. Fiscal view
    fiscal_codes = [c for c in codes if opts[c].get("fiscal")]
    if fiscal_codes:
        years = [str(y) for y in range(results["conventions"]["horizon"]["start_year"], results["conventions"]["horizon"]["end_year"] + 1)]
        unit = f"{money}، {term('real_terms', lang)}، {hz}" if lang == "ar" else f"{money}, {term('real_terms', lang)}, {hz}"
        items.append({"id": "fiscal_cumulative", "purpose": "what each option does to the public budget over time",
                      "spec": {"type": "line", "title": term("fiscal", lang), "unit": unit, "categories": years,
                               "series": [{"name": names[c], "values": [_sig(v) for v in opts[c]["fiscal"]["cumulative_real"]]} for c in fiscal_codes[:8]],
                               "highlight": names[best] if best in fiscal_codes else False, "annotations": [{"type": "line", "value": 0, "label": term("break_even", lang)}],
                               "source": _source(results, lang)}})
    # 11. Scenarios
    scs = results.get("scenarios") or []
    if scs:
        rows = [L.name({"name": s.get("label") or s["name"], "name_ar": s.get("label_ar")}) for s in scs]
        items.append({"id": "scenarios", "purpose": "whether the ranking survives other futures",
                      "spec": {"type": "heatmap", "title": term("scenario_title", lang), "unit": pv_unit, "rows": rows, "cols": [names[c] for c in codes],
                               "values": [[_sig(s["npsv"][c]) for c in codes] for s in scs], "scale": "diverging", "midpoint": 0, "source": _source(results, lang)}})
    # 12. MCA
    m = results.get("mca")
    if m:
        crit = m["criteria"]
        cols = [L.name({"name": c.get("label") or c["name"], "name_ar": c.get("label_ar")}) for c in crit]
        items.append({"id": "mca_scores", "purpose": "how the options compare on what cannot all be monetised",
                      "spec": {"type": "heatmap", "title": term("mca_title", lang), "unit": term("score", lang), "rows": [names[c] for c in codes], "cols": cols,
                               "values": [[round(m["normalised"][c][x["name"]], 2) for x in crit] for c in codes], "highlight": names[best], "decimals": 2,
                               "source": _source(results, lang, "source_mca")}})
    # 13. Tables
    items.append(_summary_table(results, codes, names, lang))
    items.append(_assumption_table(results, best, lang, L))
    sw = _switching_table(results, best, lang, L)
    if sw:
        items.append(sw)
    if L.missing and lang == "ar":
        for it in items:
            it.setdefault("warnings", [])
        items[0]["warnings"] = [f"No Arabic label for: {', '.join(sorted(L.missing))}; add label_ar in the specification."]
    return items


def _input_label(v, central=None) -> str:
    """The assumption value shown at the end of a tornado bar: a share as a percentage, a number as
    it is, and a value by group as a multiplier of the central values (x0.5) or a range of them."""
    if isinstance(v, dict):
        if not isinstance(central, dict):
            return ""
        ratios = [v[k] / central[k] for k in v if isinstance(v.get(k), (int, float)) and isinstance(central.get(k), (int, float)) and central[k]]
        if not ratios:
            return ""
        lo, hi = min(ratios), max(ratios)
        return f"×{_fmt(lo, 2)}" if hi - lo <= 0.01 * max(abs(lo), 1e-9) else f"×{_fmt(lo, 2)}–{_fmt(hi, 2)}"
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if 0 < abs(v) < 1:
            return f"{v * 100:g}%"
        return _fmt(v)
    return ""


def _group_labels(results: dict, groups: list[str], lang: str, L: _Labels) -> list[str]:
    labels = (results.get("group_labels") or {}).get(lang) or {}
    out = []
    for g in groups:
        if g in labels:
            out.append(labels[g])
        else:
            if lang == "ar":
                L.missing.add(g)
            out.append(g)
    return out


def _per_unit_label(results: dict, per_unit: str, lang: str) -> str:
    if lang != "ar":
        return per_unit
    noun = per_unit.split(" per ", 1)[-1]
    nouns = {"firm": "منشأة", "household": "أسرة", "person": "فرد"}
    return f"{CURRENCY_AR.get(results['conventions']['currency'], results['conventions']['currency'])} لكل {nouns.get(noun, noun)}"


def _summary_table(results: dict, codes: list[str], names: dict, lang: str) -> dict:
    opts = results["options"]
    money = money_unit(results, lang)
    cols = [term("option", lang), f"{term('pv_costs', lang)} ({money})", f"{term('pv_benefits', lang)} ({money})", f"{term('npv', lang)} ({money})", term("bcr", lang)]
    has_mc = bool(results.get("monte_carlo"))
    if has_mc:
        cols.append(term("range", lang))
    rows = []
    for c in codes:
        o = opts[c]
        fig = o.get("display_figures", 3)
        cells = [_fmt(o["social"]["pv_costs"], fig), _fmt(o["social"]["pv_benefits"], fig), _fmt(o["social"]["npsv"], fig), _fmt(o["social"]["bcr"], 2) if o["social"]["bcr"] is not None else "–"]
        if has_mc:
            u = o["uncertainty"]
            cells.append(f"{_fmt(u['p10'], fig)} {term('to', lang)} {_fmt(u['p90'], fig)}")
        rows.append({"label": names[c], "cells": cells})
    best = min(codes, key=lambda c: opts[c]["social"]["rank"])
    return {"id": "appraisal_summary", "purpose": "the comparison in one table",
            "spec": {"type": "table", "title": term("summary_title", lang), "columns": cols, "rows": rows, "highlight_row": codes.index(best) + 1,
                     "source": _source(results, lang), "notes": [_discount_note(results, lang), term("rounded", lang)]}}


def _assumption_table(results: dict, best: str, lang: str, L: _Labels) -> dict:
    rows = (results.get("tornado") or {}).get(best) or []
    by_name = {a["name"]: a for a in results["assumptions"]}
    chosen = [by_name[r["assumption"]] for r in rows[:8]] or results["assumptions"][:8]
    cols = [term("assumption", lang), term("value", lang), term("range_col", lang), term("basis", lang), term("record", lang)]
    out = []
    for a in chosen:
        val = a["value"]
        rng = "–" if a.get("low") is None else f"{_show(a.get('low'))} {term('to', lang)} {_show(a.get('high'))}"
        out.append({"label": L.name({"name": a.get("label") or a["name"], "name_ar": a.get("label_ar")}), "cells": [f"{_show(val)} {a.get('unit') or ''}".strip(), rng, a.get("basis") or "–", _show_id(a.get("id"))]})
    return {"id": "key_assumptions", "purpose": "the assumptions behind the numbers, traced to the register",
            "spec": {"type": "table", "title": term("assumptions_title", lang), "columns": cols, "rows": out, "source": _source(results, lang)}}


def _show(v) -> str:
    if isinstance(v, dict):
        return " / ".join(_fmt(x) if isinstance(x, (int, float)) else str(x) for x in v.values())
    if isinstance(v, (int, float)):
        return _fmt(v)
    return "–" if v is None else str(v)


def _show_id(i) -> str:
    if isinstance(i, dict):
        vals = [v for v in i.values() if v]
        return f"{vals[0]}…{vals[-1]}" if len(vals) > 1 else (vals[0] if vals else "–")
    return i or "–"


def _switching_table(results: dict, best: str, lang: str, L: _Labels) -> dict | None:
    rows = ((results.get("switching_values") or {}).get(best)) or []
    if not rows:
        return None
    cols = [term("assumption", lang), term("value", lang), term("switching_value", lang), term("within_range", lang)]
    by_name = {a["name"]: a for a in results["assumptions"]}
    out = []
    for r in rows[:10]:
        a = by_name.get(r["assumption"], {})
        sv = r.get("switching_value")
        if sv is None:
            sv_txt = term("none_found", lang)
        elif r.get("as", "").startswith("multiplier"):
            sv_txt = f"×{_fmt(sv, 2)}"
        else:
            sv_txt = _fmt(sv)
        out.append({"label": L.assumption(r), "cells": [_show(a.get("value")), sv_txt, (term("yes", lang) if r.get("within_stated_range") else term("no", lang)) if sv is not None else "–"]})
    return {"id": "switching_values", "purpose": "what would have to be true for the answer to change",
            "spec": {"type": "table", "title": term("switching_title", lang), "columns": cols, "rows": out, "source": _source(results, lang)}}


# ---------------------------------------------------------------------------------------------- validation
def _check_table(spec: dict) -> list[str]:
    problems = []
    cols = spec.get("columns") or []
    rows = spec.get("rows") or []
    if len(cols) < 2:
        problems.append("A table needs at least two columns.")
    if not rows:
        problems.append("A table needs rows.")
    for i, r in enumerate(rows, 1):
        cells = ([r["label"]] + list(r.get("cells") or [])) if isinstance(r, dict) else list(r)
        if len(cells) != len(cols):
            problems.append(f"Table row {i} has {len(cells)} cells for {len(cols)} columns.")
    if not spec.get("source"):
        problems.append("A table needs a source.")
    return problems


def validate_all(items: list[dict]) -> dict[str, list[str]]:
    """Problems per exhibit id; charts through horus_render.charts.validate() when it is importable."""
    try:
        from horus_render.charts import validate as chart_validate
    except Exception:  # pragma: no cover - the renderer is part of the backend
        chart_validate = None
    out = {}
    for it in items:
        spec = it["spec"]
        if spec.get("type") == "table":
            probs = _check_table(spec)
        elif chart_validate is None:
            probs = ["horus_render.charts is not importable, so this chart spec was not validated."]
        else:
            probs = list(chart_validate(spec))
            if not spec.get("source"):
                probs.append("Every exhibit needs a source.")
        if probs:
            out[it["id"]] = probs
    return out
