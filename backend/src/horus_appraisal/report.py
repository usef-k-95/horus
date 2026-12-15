"""Plain outputs from a results file: CSV tables, Markdown tables and the run summary.

Charts are not drawn here. Exhibits are data, built by `exhibits.py` and drawn by the rendering
engine (`horus_render.charts`); this module writes the files an analyst reads and attaches to the
appraisal record: results.json, the resolved spec.yaml, exhibits.ar.json and exhibits.en.json,
summary.md and tables/*.csv.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Sequence


def write_csv(path: Path, rows: list[dict]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return path
    columns: list[str] = []
    for r in rows:
        for k in r:
            if k not in columns:
                columns.append(k)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: _cell(r.get(k)) for k in columns})
    return path


def _cell(v):
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return v


def markdown_table(rows: list[dict], columns: Sequence[str] | None = None) -> str:
    if not rows:
        return ""
    columns = list(columns or rows[0].keys())
    lines = ["| " + " | ".join(columns) + " |", "|" + "|".join("---" for _ in columns) + "|"]
    for r in rows:
        lines.append("| " + " | ".join(_fmt(r.get(c)) for c in columns) + " |")
    return "\n".join(lines)


def sig(x, figures: int = 3):
    if x is None or not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x):
        return None
    if x == 0:
        return 0.0
    digits = figures - int(math.floor(math.log10(abs(x)))) - 1
    v = round(x, digits)
    return float(v) if digits > 0 else float(int(v))


def _fmt(v, figures: int = 3) -> str:
    if v is None:
        return "–"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, float)):
        x = sig(float(v), figures)
        if x is None:
            return "–"
        if abs(x) >= 1000 or x == int(x):
            return f"{x:,.0f}"
        decimals = max(0, figures - 1 - int(math.floor(math.log10(abs(x))))) if x else 0
        return f"{x:,.{decimals}f}"
    if isinstance(v, dict):
        return " / ".join(f"{k} {_fmt(x, figures)}" for k, x in v.items())
    if isinstance(v, list):
        return ", ".join(_fmt(x, figures) for x in v)
    return str(v).replace("|", "/")


def pct(x, decimals: int = 0) -> str:
    return "–" if x is None else f"{x * 100:.{decimals}f}%"


def prob(x) -> str:
    """A probability from simulations: never 0 or 100 per cent unless every run agrees."""
    if x is None:
        return "–"
    if 0 < x < 0.01:
        return "<1%"
    if 0.99 < x < 1:
        return ">99%"
    return f"{x * 100:.0f}%"


# ---------------------------------------------------------------------------------------------- tables
def tables(results: dict) -> dict[str, list[dict]]:
    """The CSV tables of a results file, by file name."""
    out: dict[str, list[dict]] = {}
    years = list(range(results["conventions"]["horizon"]["start_year"], results["conventions"]["horizon"]["end_year"] + 1))
    rows, lines, flows, incidence = [], [], [], []
    for code, o in results["options"].items():
        u = o.get("uncertainty") or {}
        rows.append({"option": code, "name": o["name"], "pv_costs": o["social"]["pv_costs"], "pv_benefits": o["social"]["pv_benefits"],
                     "npsv": o["social"]["npsv"], "bcr": o["social"]["bcr"], "irr": o["social"]["irr"], "eav": o["social"]["eav"],
                     "discounted_payback_year": o["social"]["discounted_payback_year"], "rank": o["social"]["rank"],
                     "p10": u.get("p10"), "p50": u.get("p50"), "p90": u.get("p90"), "probability_positive": u.get("probability_positive"),
                     "probability_best": u.get("probability_best"), **{f"npv_{p}": v for p, v in o["parties"].items()}})
        for ln in o["lines"]:
            lines.append({"option": code, "line": ln["name"], "label": ln["label"], "kind": ln["kind"], "bearer": ln["bearer"], "transfer_with": ln["transfer_with"],
                          "in_social_total": ln["in_social_total"], "pv": ln["pv"], "signed_pv": ln["signed_pv"], "impact_dimension": ln["impact_dimension"]})
        fiscal = o.get("fiscal") or {}
        for i, y in enumerate(years):
            flows.append({"option": code, "year": y, "net_social_flow": o["social"]["net_flow"][i], "discount_factor": results["conventions"]["discount_factors"][i],
                          "government_real": (fiscal.get("annual_real") or [None] * len(years))[i],
                          "government_nominal": (fiscal.get("annual_nominal") or [None] * len(years))[i]})
        for r in (o.get("distribution") or {}).get("rows", []):
            incidence.append({"option": code, **r})
    out["options.csv"] = rows
    out["lines.csv"] = lines
    out["flows.csv"] = flows
    if incidence:
        out["incidence.csv"] = incidence
    tornado = [{"option": c, **{k: v for k, v in r.items() if k not in ("label_ar",)}} for c, rs in (results.get("tornado") or {}).items() for r in rs]
    if tornado:
        out["tornado.csv"] = tornado
    sv = results.get("switching_values") or {}
    rows = [{"option": c, **{k: v for k, v in r.items() if k != "label_ar"}} for c, rs in sv.items() if c not in ("break_even", "lines") for r in rs]
    if rows:
        out["switching_values.csv"] = rows
    if sv.get("break_even"):
        out["break_even.csv"] = [{k: v for k, v in r.items() if k != "label_ar"} for r in sv["break_even"]]
    if results.get("scenarios"):
        out["scenarios.csv"] = [{"scenario": s["name"], **{f"npsv_{c}": v for c, v in s["npsv"].items()}, "ranking": " > ".join(s["ranking"])} for s in results["scenarios"]]
    out["assumptions.csv"] = [{k: v for k, v in a.items() if k != "label_ar"} for a in results["assumptions"]]
    out["checks.csv"] = results["checks"]
    return out


# ---------------------------------------------------------------------------------------------- summary
def summary_markdown(results: dict) -> str:
    c = results["conventions"]
    unit = c["unit"]
    opts = results["options"]
    mc = results.get("monte_carlo")
    out = [f"# {results['title']}", ""]
    if results.get("illustrative"):
        out += ["> **Illustrative.** The numbers are invented to show the method. They are not estimates for any country and must not be quoted as evidence.", ""]
    if results.get("question"):
        out += [f"**Question.** {results['question']}", ""]
    d = c["discounting"]
    rate = d.get("rate_assumption")
    rate_text = d.get("name")
    if rate:
        r = next((a for a in results["assumptions"] if a["name"] == rate), {})
        rate_text = f"a flat real rate of {pct(r.get('value'), 1)} ({_show_id(r.get('id'))}; {r.get('source_note') or 'engagement assumption'})"
    out += ["## Conventions", "",
            f"- Money: {unit}, real, constant {c['price_base_year']} prices; present values at {c['present_value_year']}.",
            f"- Horizon: {c['horizon']['start_year']} to {c['horizon']['end_year']} ({c['horizon']['years']} years); end-of-year flows.",
            f"- Discounting: {rate_text}" + (f"; {d.get('source')}" if d.get("source") and not rate else "") + ".",
            f"- Counterfactual: {results['counterfactual'].get('description') or results['counterfactual']['name']}",
            f"- Run: horus_appraisal {results['horus_appraisal']}, specification hash {results['inputs_hash'][:12]}, seed {results['seed']}"
            + (f", {mc['runs']:,} Monte Carlo runs" if mc else "") + ".", ""]
    # headline table
    out += ["## Results by option against the counterfactual", ""]
    rows = []
    for code, o in opts.items():
        u = o.get("uncertainty") or {}
        fig = o.get("display_figures", 3)
        rows.append({"Option": o["name"], f"PV costs ({unit})": _fmt(o["social"]["pv_costs"], fig), f"PV benefits ({unit})": _fmt(o["social"]["pv_benefits"], fig),
                     f"NPSV ({unit})": _fmt(o["social"]["npsv"], fig), "BCR": _fmt(o["social"]["bcr"], 2),
                     "P10 to P90": f"{_fmt(u.get('p10'), fig)} to {_fmt(u.get('p90'), fig)}" if u else "–",
                     "P(NPSV > 0)": prob(u.get("probability_positive")), "P(best)": prob(u.get("probability_best")), "Rank": o["social"]["rank"]})
    out += [markdown_table(rows), ""]
    out += ["NPSV is the net present social value: transfers between parties (taxes, subsidies, incentive payments) are left out of it and shown in the view of each party below. "
            "Figures are rounded to the precision the ranges justify (two or three significant figures).", ""]
    # parties and fiscal
    out += ["## Who gains and who pays (present value)", ""]
    parties = sorted({p for o in opts.values() for p in o["parties"]})
    out += [markdown_table([{"Option": o["name"], **{p: _fmt(o["parties"].get(p), o.get("display_figures", 3)) for p in parties},
                             "Sum (= NPSV)": _fmt(sum(o["parties"].values()), o.get("display_figures", 3))} for o in opts.values()]), ""]
    fiscal_rows = []
    for code, o in opts.items():
        f = o.get("fiscal")
        if not f:
            continue
        row = {"Option": o["name"], "Budget NPV": _fmt(f["npv"]), "Cumulative, real": _fmt(f["cumulative_real"][-1])}
        if f.get("cumulative_nominal"):
            row["Cumulative, current prices"] = _fmt(f["cumulative_nominal"][-1])
        fiscal_rows.append(row)
    if fiscal_rows:
        out += ["Budget view (government, " + unit + "; undiscounted cumulative to " + str(c["horizon"]["end_year"]) + "):", "", markdown_table(fiscal_rows), ""]
    # distribution
    dist_rows = []
    for code, o in opts.items():
        dist = o.get("distribution")
        if not dist:
            continue
        for r in dist["rows"]:
            dist_rows.append({"Option": code, "Group": r["group"], f"Net ({unit})": _fmt(r["net"]), "Net per unit": _fmt(r.get("net_per_unit")),
                              "Cost per unit": _fmt(r.get("cost_per_unit")), "Cost / income": pct(r.get("cost_to_income"), 2) if r.get("cost_to_income") is not None else "–"})
    if dist_rows:
        first = next(o for o in opts.values() if o.get("distribution"))
        out += ["## Distribution by " + (c.get("groups") or {}).get("name", "group"), "",
                f"Party: {first['distribution'].get('party')}; per-unit figures in {first['distribution'].get('per_unit_unit') or 'currency per unit'}, present value; "
                f"income basis: {first['distribution'].get('income_basis') or 'none given'}.", "", markdown_table(dist_rows), ""]
        for code, o in opts.items():
            if o.get("distribution") and o["distribution"].get("verdict"):
                out.append(f"- Option {code}: {o['distribution']['verdict']}")
        out.append("")
    # sensitivity
    best = results["ranking"][0]
    out += ["## What moves the answer", ""]
    tor = (results.get("tornado") or {}).get(best) or []
    if tor:
        out += [f"One-way sensitivity for option {best} (net present value at the low and high value of each assumption, others central):", "",
                markdown_table([{"Assumption": r["label"], "At low": _fmt(r["npsv_at_low"]), "At high": _fmt(r["npsv_at_high"]), "Swing": _fmt(r["swing"])} for r in tor[:8]]), ""]
    sv = results.get("switching_values") or {}
    sw_rows = []
    for code in opts:
        for r in sv.get(code, []):
            if r.get("switching_value") is None:
                continue
            sw_rows.append({"Option": code, "Assumption": r["label"], "Switching value": (f"×{_fmt(r['switching_value'], 2)}" if str(r.get("as", "")).startswith("multiplier") else _fmt(r["switching_value"])),
                            "Within stated range": "yes" if r.get("within_stated_range") else "no"})
    if sw_rows:
        out += ["Switching values (the value at which the option's net present value changes sign; a multiplier applies to every group's value):", "", markdown_table(sw_rows), ""]
    if sv.get("break_even"):
        out += ["Break-even between the two leading options:", "",
                markdown_table([{"Assumption": r["label"], "Between": " and ".join(r["between"]), "Value": (f"×{_fmt(r['value'], 2)}" if str(r.get("as", "")).startswith("multiplier") else _fmt(r["value"])),
                                 "Within stated range": "yes" if r.get("within_stated_range") else "no"} for r in sv["break_even"]]), ""]
    if results.get("scenarios"):
        out += ["Scenarios (net present social value):", "",
                markdown_table([{"Scenario": s["label"], **{code: _fmt(v) for code, v in s["npsv"].items()}, "Ranking": " > ".join(s["ranking"])} for s in results["scenarios"]]), ""]
    if results.get("mca"):
        m = results["mca"]
        ra = m.get("rank_acceptability") or {}
        out += ["## Multi-criteria assessment", "", f"Weights: {(m.get('weights_source') or 'stated in the specification').rstrip('.')}.", "",
                markdown_table([{"Option": code, "Score": _fmt(m["scores"][code], 2), "Rank": m["ranking"].index(code) + 1,
                                 "Ranked first when weights vary": prob(((ra.get("rank_probabilities") or {}).get(code) or [None])[0])} for code in m["scores"]]), "",
                f"Weights varied around the stated ones ({ra.get('runs', 0):,} draws, Dirichlet concentration {ra.get('concentration')}).", ""]
        for row in m.get("weight_sensitivity") or []:
            if row.get("switches"):
                out.append(f"- {row['criterion']}: the first-ranked option changes when its weight share moves from {pct(row['stated_share'])} to "
                           + "; ".join(f"{pct(sw.get('share'))} ({sw.get('from')} to {sw.get('to')})" for sw in row["switches"]) + ".")
        out.append("")
    if results.get("cea"):
        cea = results["cea"]
        out += ["## Cost-effectiveness", "", f"Outcome: {(cea.get('outcome') or {}).get('label') or cea.get('outcome_unit')}; ratio in {cea.get('ratio_unit')}.", "",
                markdown_table([{"Option": r["option"], "Cost per unit of outcome": _fmt(r.get("cost_per_outcome")), "Status": r.get("status"),
                                 "Incremental ratio": _fmt(r.get("icer")), "Against": r.get("icer_against") or "–"} for r in cea["rows"]]), ""]
    if results.get("risks"):
        rk = results["risks"]
        rows = []
        for code, q in rk["options"].items():
            if not q:
                continue
            for r in q["rows"]:
                rows.append({"Option": code, "Risk": r["name"], "Probability": prob(r["probability"]), "Expected cost": _fmt(r["expected"]), "P90 cost": _fmt(r["p90"])})
        if rows:
            out += ["## Quantified risks", "", f"In {rk['unit']}; the expected cost is in the central case and each risk is drawn as an event in the Monte Carlo.", "", markdown_table(rows), ""]
    # simulations
    if results.get("simulations"):
        out += ["## Impact simulations", ""]
        for name, sim in results["simulations"].items():
            dsc = sim["describe"]
            out += [f"### {sim.get('label') or name} ({sim['model']})", "", "Equations:", ""] + [f"- {e}" for e in dsc.get("equations", [])] + [""]
            if dsc.get("limits"):
                out += ["Limits:", ""] + [f"- {e}" for e in dsc["limits"]] + [""]
            if dsc.get("validation"):
                out += ["Validation before use:", ""] + [f"- {e}" for e in dsc["validation"]] + [""]
    # checks and warnings
    out += ["## Checks and warnings", "", f"Status: **{results['status']}**.", ""]
    failing = [ch for ch in results["checks"] if ch["status"] != "pass"]
    out += [f"- {len(results['checks']) - len(failing)} of {len(results['checks'])} checks passed."]
    out += [f"- {ch['status'].upper()}: {ch['check']}: {ch['detail']}" for ch in failing]
    out += [f"- Warning: {w}" for w in results["warnings"]]
    out += ["", "## Caveats", ""] + [f"- {cv}" for cv in results.get("caveats", [])] + [""]
    out += ["## Assumptions", "", markdown_table([{"Record": _show_id(a.get("id")), "Assumption": a.get("label") or a["name"], "Value": _fmt(a.get("value")),
                                                   "Low": _fmt(a.get("low")), "High": _fmt(a.get("high")), "Distribution": a.get("distribution") or "point",
                                                   "Unit": a.get("unit") or "", "Basis": a.get("basis") or "–", "Status": a.get("status") or "–"} for a in results["assumptions"]]), ""]
    return "\n".join(out)


def _show_id(i) -> str:
    if isinstance(i, dict):
        vals = [v for v in i.values() if v]
        return f"{vals[0]} to {vals[-1]}" if len(vals) > 1 else (vals[0] if vals else "–")
    return i or "–"


def write_all(results: dict, out_dir: Path, spec: dict | None = None, langs: Sequence[str] = ("ar", "en")) -> dict[str, Path]:
    """Write every output of a run into out_dir and return the paths by kind."""
    from . import exhibits

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    paths["results"] = out_dir / "results.json"
    paths["results"].write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if spec is not None:
        import yaml

        paths["spec"] = out_dir / "spec.yaml"
        paths["spec"].write_text("# Resolved specification of this run (all parts merged).\n" + yaml.safe_dump(spec, allow_unicode=True, sort_keys=False, width=160), encoding="utf-8")
    problems = {}
    for lang in langs:
        items = exhibits.build(results, lang=lang)
        probs = exhibits.validate_all(items)
        if probs:
            problems[lang] = probs
        p = out_dir / f"exhibits.{lang}.json"
        p.write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        paths[f"exhibits_{lang}"] = p
    paths["summary"] = out_dir / "summary.md"
    paths["summary"].write_text(summary_markdown(results), encoding="utf-8")
    for name, rows in tables(results).items():
        paths[name] = write_csv(out_dir / "tables" / name, rows)
    if problems:
        raise ValueError("Exhibit specs failed validation: " + json.dumps(problems, ensure_ascii=False))
    return paths
