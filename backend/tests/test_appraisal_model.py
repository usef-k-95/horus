"""The model runner: specification checks in plain language, known answers through the whole
pipeline, transfers, reproducibility, switching values that really switch, incidence that adds up,
the register cross-check, and the illustrative worked example end to end."""

import copy
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from horus_appraisal import model

EXAMPLE = Path(model.__file__).parent / "examples" / "e_invoicing.yaml"
ANNUITY_5Y_5PCT = sum(1.05 ** -t for t in range(5))  # 4.545951


def small_spec(**over) -> dict:
    """Two options against a counterfactual with hand-checkable answers: option A scales a benefit
    of 10 a year and a one-off cost of 30 by 1, option B by 2; a tax of 5 a year is a transfer."""
    spec = {
        "title": "Test model", "currency": "EGP", "unit": "EGP million", "price_base_year": 2026, "start_year": 2027, "years": 5, "seed": 1,
        "discounting": {"schedule": "flat", "rate": "rate"},
        "counterfactual": {"label": "Counterfactual", "description": "nothing changes"},
        "options": [{"code": "A", "label": "Option A", "set": {"scale": 1}}, {"code": "B", "label": "Option B", "set": {"scale": 2}}],
        "assumptions": [
            {"id": "ASM-001", "name": "rate", "value": 0.05, "low": 0.03, "high": 0.07, "distribution": "point", "unit": "fraction a year", "basis": "convention", "source_note": "test"},
            {"id": "ASM-002", "name": "scale", "value": 0, "unit": "number", "basis": "convention", "source_note": "test"},
            {"id": "ASM-003", "name": "benefit", "value": 10, "low": 8, "high": 12, "distribution": "triangular", "unit": "EGP million a year", "basis": "expert_judgement", "source_note": "test"},
            {"id": "ASM-004", "name": "cost", "value": 30, "low": 25, "high": 40, "distribution": "pert", "unit": "EGP million", "basis": "expert_judgement", "source_note": "test"},
            {"id": "ASM-005", "name": "tax", "value": 5, "unit": "EGP million a year", "basis": "client", "source_note": "test"},
        ],
        "lines": [
            {"name": "benefit", "kind": "benefit", "bearer": "households", "formula": "scale * benefit"},
            {"name": "cost", "kind": "cost", "bearer": "government", "formula": "once(2027) * scale * cost"},
            {"name": "tax", "kind": "benefit", "bearer": "government", "transfer_from": "households", "formula": "scale * tax"},
        ],
        "method": {"monte_carlo": {"runs": 4000}},
    }
    spec.update(over)
    return spec


def run(spec, **kw):
    return model.Model(spec, **kw).run()


# ------------------------------------------------------------------------------------------- known answers
def test_known_answer_through_the_pipeline():
    r = run(small_spec())
    a, b = r["options"]["A"]["social"], r["options"]["B"]["social"]
    assert math.isclose(a["npsv"], 10 * ANNUITY_5Y_5PCT - 30, rel_tol=1e-5)          # 15.4595
    assert math.isclose(b["npsv"], 2 * (10 * ANNUITY_5Y_5PCT - 30), rel_tol=1e-5)
    assert math.isclose(a["bcr"], 10 * ANNUITY_5Y_5PCT / 30, rel_tol=1e-5)
    assert math.isclose(a["eav"], (10 * ANNUITY_5Y_5PCT - 30) / ANNUITY_5Y_5PCT, rel_tol=1e-5)
    assert r["ranking"] == ["B", "A"] and r["status"] in ("pass", "warn")
    assert r["conventions"]["discount_factors"][1] == pytest.approx(1 / 1.05, rel=1e-6)


def test_transfers_leave_the_social_total_and_parties_add_up():
    r = run(small_spec())
    o = r["options"]["A"]
    pv_tax = 5 * ANNUITY_5Y_5PCT
    assert math.isclose(o["parties"]["government"], pv_tax - 30, rel_tol=1e-5)
    assert math.isclose(o["parties"]["households"], 10 * ANNUITY_5Y_5PCT - pv_tax, rel_tol=1e-5)
    assert math.isclose(sum(o["parties"].values()), o["social"]["npsv"], rel_tol=1e-5)   # results carry six significant figures
    tax_line = next(ln for ln in o["lines"] if ln["name"] == "tax")
    assert tax_line["in_social_total"] is False and tax_line["transfer_with"] == "households"
    assert all(c["status"] == "pass" for c in r["checks"] if c["check"].startswith("parties add up"))


def test_same_spec_and_seed_give_identical_results():
    a = json.dumps(run(small_spec()), sort_keys=True)
    b = json.dumps(run(small_spec()), sort_keys=True)
    c = json.dumps(run(small_spec(seed=2)), sort_keys=True)
    assert a == b and a != c


def test_monte_carlo_ranges_and_probabilities():
    r = run(small_spec(method={"monte_carlo": {"runs": 20000}}))
    u = r["options"]["A"]["uncertainty"]
    assert u["p10"] < r["options"]["A"]["social"]["npsv"] < u["p90"] and u["probability_positive"] > 0.9
    assert math.isclose(r["options"]["A"]["uncertainty"]["probability_best"] + r["options"]["B"]["uncertainty"]["probability_best"], 1.0)
    assert r["monte_carlo"]["options"]["A"]["convergence"]["converged"]
    h = r["monte_carlo"]["options"]["A"]["histogram"]
    assert len(h["edges"]) == len(h["counts"]) + 1 and sum(h["counts"]) == 20000


def test_tornado_is_ordered_by_swing():
    r = run(small_spec())
    rows = r["tornado"]["A"]
    assert [x["assumption"] for x in rows] == ["benefit", "cost", "rate"]
    assert all(rows[i]["swing"] >= rows[i + 1]["swing"] for i in range(len(rows) - 1))
    # benefit at its low of 8: 8 x annuity - 30
    assert math.isclose(rows[0]["npsv_at_low"], 8 * ANNUITY_5Y_5PCT - 30, rel_tol=1e-5)


def test_switching_values_really_switch_the_sign():
    m = model.Model(small_spec())
    r = m.run()
    found = {row["assumption"]: row for row in r["switching_values"]["A"] if row.get("switching_value") is not None}
    # benefit switches at 30 / annuity = 6.599 a year
    assert math.isclose(found["benefit"]["switching_value"], 30 / ANNUITY_5Y_5PCT, rel_tol=1e-3)
    for name, row in found.items():
        sv = row["switching_value"] * m.units[name].scale
        below, above = m._batch([{name: sv * 0.99}, {name: sv * 1.01}])["A"]["npsv"]
        assert below * above < 0, name
    # the discount rate that sets NPV to zero is the internal rate of return
    spec = small_spec(years=10, assumptions=[*small_spec()["assumptions"][1:], {"id": "ASM-001", "name": "rate", "value": 0.05, "low": 0.01, "high": 0.3,
                                                                                  "distribution": "point", "unit": "fraction a year", "basis": "convention", "source_note": "t"}])
    r10 = run(spec)
    sv_rate = next(x for x in r10["switching_values"]["A"] if x["assumption"] == "rate")["switching_value"]
    assert math.isclose(sv_rate, r10["options"]["A"]["social"]["irr"], rel_tol=1e-3)


def test_scenarios_and_break_even():
    spec = small_spec(scenarios=[{"name": "low", "set": {"benefit": 5}}])
    r = run(spec)
    s = r["scenarios"][0]
    assert math.isclose(s["npsv"]["A"], 5 * ANNUITY_5Y_5PCT - 30, rel_tol=1e-5) and s["ranking"] == ["A", "B"]
    be = {x["assumption"]: x for x in r["switching_values"]["break_even"]}
    assert math.isclose(be["benefit"]["value"], 30 / ANNUITY_5Y_5PCT, rel_tol=1e-3)   # A and B tie where both are zero


def test_group_vectors_and_incidence_add_up():
    spec = small_spec(groups={"name": "income decile", "members": ["low", "high"]}, distribution={"party": "households", "population": "households", "income": "income"})
    spec["assumptions"] += [{"id": {"low": "ASM-006", "high": "ASM-007"}, "name": "households", "value": {"low": 1000, "high": 1000}, "unit": "household", "basis": "client", "source_note": "t"},
                            {"id": {"low": "ASM-008", "high": "ASM-009"}, "name": "income", "value": {"low": 20000, "high": 80000}, "unit": "EGP per household a year", "basis": "client", "source_note": "t"},
                            {"id": {"low": "ASM-010", "high": "ASM-011"}, "name": "fee", "value": {"low": 100, "high": 100}, "unit": "EGP per household a year", "basis": "client", "source_note": "t"}]
    spec["lines"].append({"name": "fee", "kind": "cost", "bearer": "households", "formula": "scale * fee * households"})
    spec["lines"] = [ln for ln in spec["lines"] if ln["name"] != "tax"]
    spec["lines"][0]["formula"] = "scale * benefit * households / sum_groups(households)"
    r = run(spec)
    dist = r["options"]["A"]["distribution"]
    assert math.isclose(sum(row["net"] for row in dist["rows"]), r["options"]["A"]["parties"]["households"], rel_tol=1e-5)
    assert dist["verdict"].startswith("regressive")         # the same fee is a larger share of a low income


# ------------------------------------------------------------------------------------------- honesty checks
def test_problems_are_listed_in_plain_language():
    bad = small_spec()
    del bad["counterfactual"]
    bad["assumptions"][2]["unit"] = "USD million a year"
    bad["lines"][1]["bearer"] = None
    with pytest.raises(model.SpecError) as err:
        model.Model(bad)
    text = "\n".join(err.value.problems)
    assert "counterfactual" in text and "USD" in text and "bearer" in text and len(err.value.problems) >= 3


def test_mixed_price_bases_and_nominal_rates_are_refused():
    spec = small_spec()
    spec["assumptions"][3]["price_year"] = 2024
    with pytest.raises(model.SpecError, match="2024 prices"):
        model.Model(spec)
    spec = small_spec()
    spec["assumptions"][3].update({"prices": "nominal"})
    with pytest.raises(model.SpecError, match="nominal"):
        model.Model(spec)
    spec = small_spec()
    spec["assumptions"][0]["unit"] = "fraction a year, nominal"
    with pytest.raises(model.SpecError, match="nominal"):
        model.Model(spec)
    # with an index the older price year is rebased, and the run says so
    spec = small_spec(inflation={"index": {"2024": 90.0, "2025": 95.0, "2026": 100.0, "2027": 105.0, "2028": 110.0, "2029": 115.0, "2030": 120.0, "2031": 125.0}})
    spec["assumptions"][3]["price_year"] = 2024
    m = model.Model(spec)
    assert any("rebased from 2024 to 2026" in w for w in m.warnings)
    assert math.isclose(float(np.asarray(m.dists["cost"].central())), 30e6 * 100 / 90, rel_tol=1e-9)


def test_unit_errors_in_formulas_are_refused():
    spec = small_spec()
    spec["lines"][0]["formula"] = "scale * benefit + scale"
    with pytest.raises(model.FormulaError, match="units do not match"):
        model.Model(spec).run()
    spec = small_spec()
    spec["lines"][0]["formula"] = "rate"
    with pytest.raises(model.SpecError, match="not an amount of EGP"):
        model.Model(spec).run()


def test_spec_parts_merge_and_conflicts_stop():
    base = small_spec()
    opts = base.pop("options")
    merged = model.merge([base, {"options": [opts[0]]}, {"options": [opts[1]]}])
    assert [o["code"] for o in merged["options"]] == ["A", "B"]
    with pytest.raises(model.SpecError, match="set differently"):
        model.merge([base, {"seed": 99}])


def test_register_cross_check():
    register = {a["id"]: {"id": a["id"], "value": a["value"], "unit": a["unit"], "status": "agreed", "basis": a["basis"]} for a in small_spec()["assumptions"]}
    model.Model(small_spec(), register=register)                       # consistent: no error
    register["ASM-003"]["value"] = 11
    with pytest.raises(model.SpecError, match="register"):
        model.Model(small_spec(), register=register)
    m = model.Model(small_spec(), register=register, allow_register_mismatch=True)
    assert any("ASM-003" in w for w in m.warnings)
    spec = small_spec()
    del spec["assumptions"][4]["value"]                                 # a value missing from the spec comes from the register
    register["ASM-003"]["value"] = 10
    m = model.Model(spec, register=register)
    assert float(np.asarray(m.dists["tax"].central())) == 5e6


def test_horizon_beyond_the_schedule_and_superseded_schedules_warn():
    m = model.Model(small_spec(years=140, discounting={"schedule": "green_book_2026"}))
    assert any("not meaningful" in w for w in m.warnings)
    m = model.Model(small_spec(discounting={"schedule": "omb_a4_2023"}))
    assert any("revoked" in w for w in m.warnings)


def test_optimism_bias_on_a_cost_line():
    spec = small_spec()
    spec["lines"][1]["optimism_bias"] = {"type": "equipment_development", "mitigation": 0.75}   # uplift 50 per cent
    r = run(spec)
    assert math.isclose(r["options"]["A"]["social"]["npsv"], 10 * ANNUITY_5Y_5PCT - 45, rel_tol=1e-5)


def test_optimism_bias_reduces_a_benefit_and_refuses_the_cost_table_on_benefits():
    spec = small_spec()
    spec["assumptions"].append({"id": "ASM-006", "name": "benefit_shortfall", "value": 0.2, "unit": "fraction", "basis": "evidence", "source_note": "test"})
    spec["lines"][0]["optimism_bias"] = "benefit_shortfall"   # benefits 20 per cent lower
    r = run(spec)
    assert math.isclose(r["options"]["A"]["social"]["npsv"], 8 * ANNUITY_5Y_5PCT - 30, rel_tol=1e-5)
    bad = small_spec()
    bad["lines"][0]["optimism_bias"] = {"type": "equipment_development", "mitigation": 0.5}
    with pytest.raises(model.SpecError, match="costs and durations only"):
        model.Model(bad)


# ------------------------------------------------------------------------------------------- the worked example
@pytest.fixture(scope="module")
def example(tmp_path_factory):
    out = tmp_path_factory.mktemp("example")
    results = model.run_spec(EXAMPLE, out)
    return results, out


def test_worked_example_runs_end_to_end(example):
    r, out = example
    assert r["illustrative"] and r["caveats"][0].startswith("Illustrative")
    assert set(r["options"]) == {"A", "B", "C"} and r["ranking"][0] == "B"
    assert r["status"] != "fail" and all(c["status"] != "fail" for c in r["checks"])
    for name in ("results.json", "spec.yaml", "exhibits.ar.json", "exhibits.en.json", "summary.md", "tables/options.csv", "tables/incidence.csv"):
        assert (out / name).exists(), name
    assert "Illustrative" in (out / "summary.md").read_text(encoding="utf-8")


def test_worked_example_incidence_by_firm_size_adds_up(example):
    r, _ = example
    for code, o in r["options"].items():
        rows = o["distribution"]["rows"]
        assert [x["group"] for x in rows] == ["micro", "small", "medium"]
        tol = 1e-5 * max(abs(v) for v in o["parties"].values())   # six significant figures in the file
        assert math.isclose(sum(x["net"] for x in rows), o["parties"]["firms"], abs_tol=tol)
        assert math.isclose(sum(o["parties"].values()), o["social"]["npsv"], abs_tol=tol)


def test_worked_example_adoption_simulation(example):
    r, _ = example
    share = r["simulations"]["uptake"]["series"]["share"]
    assert share["C"]["micro"][0] == pytest.approx(0.8)                  # immediate mandate at 80 per cent compliance
    assert share["B"]["micro"][3] == pytest.approx(0.45) and share["B"]["micro"][4] == pytest.approx(0.9)   # 2030 ramp, then 90 per cent
    assert all(share["CF"]["micro"][i] < share["A"]["micro"][i] for i in range(10))
    assert r["simulations"]["uptake"]["describe"]["limits"] and r["simulations"]["uptake"]["describe"]["validation"]


def test_worked_example_blocks_match_the_state_schema(example):
    r, _ = example
    b = r["appraisal_blocks"]["B"]
    assert b["proportionality_level"] == "full" and b["methodology"] == "mixed" and b["discount_rate"] == "ASM-001"
    assert b["summary"]["npv"]["low"] < b["summary"]["npv"]["central"] < b["summary"]["npv"]["high"]
    assert b["sensitivity"]["method"] == "monte_carlo" and b["distributional"]["groups"] == ["micro", "small", "medium"]
    dims = {i["dimension"] for i in b["impacts"]}
    assert {"administrative_burden", "business_compliance_cost", "fiscal_revenue"} <= dims
    assert all(i["estimate"]["unit"] == "EGP million" for i in b["impacts"])
    assert all(i["assumptions"] for i in b["impacts"] if not i["method"].startswith("quantified risk"))


def test_worked_example_results_are_byte_identical(example, tmp_path):
    _, out = example
    again = model.run_spec(EXAMPLE, tmp_path)
    assert (tmp_path / "results.json").read_bytes() == (out / "results.json").read_bytes()
    assert (tmp_path / "exhibits.ar.json").read_bytes() == (out / "exhibits.ar.json").read_bytes()


def test_command_line(tmp_path):
    env_py = sys.executable
    res = subprocess.run([env_py, "-m", "horus_appraisal", "schedules"], capture_output=True, text=True, check=True)
    assert "green_book_2026  [current]" in res.stdout and "omb_a4_2023  [revoked]" in res.stdout
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"title": "x"}), encoding="utf-8")
    res = subprocess.run([env_py, "-m", "horus_appraisal", "check", str(bad)], capture_output=True, text=True)
    assert res.returncode == 2 and "is missing" in res.stderr
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps(small_spec()), encoding="utf-8")
    res = subprocess.run([env_py, "-m", "horus_appraisal", "run", str(spec), "--out", str(tmp_path / "out")], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    assert (tmp_path / "out" / "results.json").exists() and "NPSV" in res.stdout


def test_null_option_identical_to_the_counterfactual_is_exactly_zero():
    """The analyst's null test (plugin/agents/analyst.md): an option that changes nothing has a net
    present value of zero in every draw, so the worlds share their random numbers and nothing leaks."""
    import yaml
    spec = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    spec["options"] = [{"code": "Z", "label": "Null test", "description": "Identical to the counterfactual", "set": {}}]
    spec["lines"] = [ln for ln in spec["lines"] if not ln.get("worlds")]
    for key in ("mca", "scenarios", "risks"):
        spec.pop(key, None)
    r = model.Model(spec).run(runs=300)
    z = r["options"]["Z"]
    assert z["social"]["npsv"] == 0 and z["social"]["pv_costs"] == 0 and z["social"]["pv_benefits"] == 0
    assert z["uncertainty"]["p10"] == 0 and z["uncertainty"]["p90"] == 0
    assert all(c["status"] != "fail" for c in r["checks"])


def test_relative_paths_follow_the_engagement_and_the_backend_is_refused(tmp_path, monkeypatch, capsys):
    """The uvw wrapper runs Python from the backend folder: relative paths are read against
    HORUS_WORKSPACE, and an output folder inside the backend (a public repository) is refused."""
    from horus_appraisal.__main__ import main
    (tmp_path / "spec.json").write_text(json.dumps(small_spec()), encoding="utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setenv("HORUS_WORKSPACE", str(tmp_path))
    assert main(["run", "spec.json", "--out", "analysis/models/test"]) == 0
    assert (tmp_path / "analysis" / "models" / "test" / "results.json").exists()
    backend = Path(model.__file__).resolve().parents[2]
    target = backend / "analysis-should-not-exist"
    assert main(["run", "spec.json", "--out", str(target)]) == 2
    assert not target.exists() and "Refusing to write inside the Horus backend" in capsys.readouterr().err


def test_stored_worked_example_is_current(example):
    """The outputs kept beside the example specification are what the toolkit produces today."""
    _, out = example
    stored = EXAMPLE.parent / "e_invoicing"
    for name in ("results.json", "summary.md", "exhibits.ar.json", "exhibits.en.json"):
        assert (stored / name).read_bytes() == (out / name).read_bytes(), f"{name} is stale: rerun python -m horus_appraisal example and copy it"
