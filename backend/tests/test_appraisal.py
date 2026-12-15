"""Known-answer tests for the appraisal toolkit's building blocks: discounting, cost-benefit metrics,
units and price bases, the formula language, uncertainty, distribution, simulations, CEA, MCA, risk
and the Five Case helpers. Textbook answers are worked by hand in the comments."""

import math

import numpy as np
import pytest

from horus_appraisal import (adoption, behaviour, cba, cea, compliance, discounting, distribution, expr, fivecase, mca, montecarlo,
                             multipliers, report, risk, scenarios, scm, stockflow, taxsim, uncertainty, units)


# ------------------------------------------------------------------------------------------- discounting
def test_green_book_2026_schedule_known_factors():
    f = discounting.factors(130, "green_book_2026")
    assert f[0] == 1.0
    assert math.isclose(f[1], 1 / 1.03, rel_tol=1e-12)
    assert math.isclose(f[10], 1.03 ** -10, rel_tol=1e-12)            # 0.7441
    assert math.isclose(f[30], 1.03 ** -30, rel_tol=1e-12)            # 0.4120
    assert math.isclose(f[31], 1.03 ** -30 / 1.025, rel_tol=1e-12)    # forward rate: 2.5% from year 31
    assert math.isclose(f[76], 1.03 ** -30 * 1.025 ** -45 / 1.0225, rel_tol=1e-12)
    assert round(f[10], 4) == 0.7441 and round(f[30], 4) == 0.4120 and round(f[31], 4) == 0.4019


def test_named_schedules_carry_status_and_aliases():
    sch, warns = discounting.resolve("green_book")
    assert sch.name == "green_book_2026" and sch.status == "current" and sch.max_year == 125 and warns
    revoked, warns = discounting.resolve("omb_a4_2023")
    assert revoked.status == "revoked" and any("revoked" in w for w in warns)
    assert discounting.resolve("green_book_2022")[0].status == "superseded"
    assert discounting.SCHEDULES["omb_a4_2003_7pct"].rate(5) == 0.07 and discounting.SCHEDULES["eu_br_toolbox_2025"].rate(40) == 0.03
    with pytest.raises(ValueError):
        discounting.resolve("no_such_schedule")


def test_flat_stepped_and_callable_schedules_agree():
    flat = discounting.factors(6, 0.05)
    assert np.allclose(flat, 1.05 ** -np.arange(6))
    stepped = discounting.factors(6, discounting.stepped_schedule([{"from_year": 1, "rate": 0.05}, {"from_year": 3, "rate": 0.02}]))
    assert math.isclose(stepped[4], 1.05 ** -2 * 1.02 ** -2)
    assert np.allclose(discounting.factors(6, lambda y: 0.05), flat)
    per_run = discounting.factors_from_rates(np.array([[0.05] * 6, [0.10] * 6]))
    assert np.allclose(per_run[0], flat) and math.isclose(per_run[1, 2], 1.1 ** -2)


def test_annuity_and_equivalent_annual_value():
    af = discounting.annuity_factor(5, 0.05)       # 1 + 1/1.05 + ... + 1/1.05^4 = 4.54595
    assert math.isclose(af, 4.545951, rel_tol=1e-6)
    assert math.isclose(discounting.equivalent_annual_value(af * 7.0, 5, 0.05), 7.0)


# ------------------------------------------------------------------------------------------- CBA metrics
def test_textbook_npv_bcr_irr_payback():
    # -100 now, +60 in each of the next two years, at 10%: NPV = -100 + 54.545 + 49.587 = 4.132
    r = cba.cba([0, 60, 60], [100, 0, 0], schedule=0.10)
    assert math.isclose(r.npv, 4.1322314, rel_tol=1e-6) and math.isclose(r.bcr, 104.1322314 / 100, rel_tol=1e-6)
    # IRR: 60x^2 + 60x - 100 = 0 with x = 1/(1+r) gives r = 13.066%
    out = cba.irr([-100, 60, 60])
    assert math.isclose(out["irr"], 0.130662, abs_tol=1e-5) and out["note"] is None
    assert cba.payback([-100, 60, 60]) == 2 and cba.payback([-100, 60, 60], 0.10) == 2 and cba.payback([-100, 10]) is None


def test_irr_reports_multiple_roots_and_no_root():
    # -1 + 5/(1+r) - 6/(1+r)^2 = 0 has roots r = 100% and r = 200%
    out = cba.irr([-1, 5, -6])
    assert out["irr"] is None and len(out["roots"]) == 2 and "quote the net present value" in out["note"]
    assert math.isclose(out["roots"][0], 1.0, abs_tol=1e-6) and math.isclose(out["roots"][1], 2.0, abs_tol=1e-6)
    assert cba.irr([1, 2, 3])["irr"] is None


def test_switching_value_of_a_line_switches_the_sign():
    # NPV 30 made of benefits +100 and costs -70: costs must rise by 30/70 = 42.9% to reach zero
    sv = cba.switching_value_of_line(30.0, -70.0)
    assert math.isclose(sv, 30 / 70) and math.isclose(100 - 70 * (1 + sv), 0.0, abs_tol=1e-12)
    sv_b = cba.switching_value_of_line(30.0, 100.0)
    assert math.isclose(100 * (1 + sv_b) - 70, 0.0, abs_tol=1e-12)


def test_residual_value_real_conversion_and_uplift():
    assert np.allclose(cba.real_from_nominal([100.0, 110.0, 121.0], 0.10), [100.0, 100.0, 100.0])   # first year is the price base
    assert cba.apply_uplift([100.0, 50.0], 0.2) == [120.0, 60.0]
    # an outlay of 100 in the last of 2 years with a 4-year life has served 1 year: 75 remains; the first-year outlay has 50 left
    assert math.isclose(cba.residual_value([100.0, 100.0], 4), 50.0 + 75.0)


# ------------------------------------------------------------------------------------------- units, prices
def test_units_parse_convert_and_refuse():
    m, k = units.parse_unit("EGP million"), units.parse_unit("EGP thousand")
    assert units.conversion_factor(m, k) == 1000.0
    assert units.parse_unit("EGP per firm a year").dims == units.parse_unit("EGP per firm").dims
    assert units.parse_unit("share of firms").dimensionless and units.parse_unit("per cent").scale == 0.01
    assert units.parse_unit("EGP per month").scale == 12.0
    with pytest.raises(units.UnitError):
        units.parse_unit("EGP per day")
    with pytest.raises(units.UnitError):
        units.conversion_factor(units.parse_unit("EGP"), units.parse_unit("USD"))


def test_price_index_rebase_and_refusal_to_extrapolate():
    idx = units.price_index(2026, [2026, 2027, 2028], rate=0.10)
    assert math.isclose(idx[2028], 1.21) and math.isclose(units.rebase(121.0, 2028, 2026, idx), 100.0)
    assert np.allclose(units.to_real([110.0, 121.0], [2027, 2028], idx), [100.0, 100.0])
    with pytest.raises(units.PriceBasisError):
        units.price_index(2026, [2026, 2030], index={2026: 100.0, 2027: 105.0})


def test_formula_language_checks_units():
    t = np.arange(3, dtype=float).reshape(1, 1, -1)
    env = {"cost": expr.Q(np.array(5.0), units.Unit((("EGP", 1), ("firm", -1)), 1.0)), "firms": expr.Q(np.array(10.0), units.Unit((("firm", 1),), 1.0))}
    ev = expr.Evaluator(env, {}, t, t + 2027)
    total = ev.evaluate("cost * firms * between(2027, 2028)")
    assert np.allclose(total.arr()[0, 0], [50.0, 50.0, 0.0]) and units.is_money_flow(total.unit, "EGP")
    with pytest.raises(expr.FormulaError, match="units do not match"):
        ev.evaluate("cost + firms")
    with pytest.raises(expr.FormulaError, match="did you mean"):
        ev.evaluate("cots * firms")
    with pytest.raises(expr.FormulaError, match="not an allowed function"):
        ev.evaluate("__import__('os')")


# ------------------------------------------------------------------------------------------- uncertainty
def test_distribution_means_and_intervals():
    rng = np.random.default_rng(3)
    tri = uncertainty.Dist("triangular", 5.0, 2.0, 11.0).sample(200000, rng)
    assert abs(tri.mean() - 6.0) < 0.03                                  # (2 + 5 + 11) / 3
    pert = uncertainty.Dist("pert", 5.0, 2.0, 11.0).sample(200000, rng)
    assert abs(pert.mean() - 5.5) < 0.03                                 # (2 + 4 x 5 + 11) / 6
    normal = uncertainty.Dist("normal", 10.0, 8.355, 11.645).sample(200000, rng)
    assert abs(normal.std() - 1.0) < 0.01                                # 90% interval of +-1.645 sd
    disc = uncertainty.Dist("discrete", values=[0.0, 1.0], probabilities=[0.25, 0.75]).sample(100000, rng)
    assert abs(disc.mean() - 0.75) < 0.01
    assert uncertainty.Dist("triangular", 12.0, 2.0, 11.0).problems("x")
    assert uncertainty.Dist("discrete", values=[1, 2], probabilities=[0.5, 0.6]).problems("x")


def test_seeded_draws_are_reproducible_and_composition_independent():
    a = {"x": uncertainty.Dist("triangular", 1.0, 0.0, 2.0)}
    b = {"x": uncertainty.Dist("triangular", 1.0, 0.0, 2.0), "y": uncertainty.Dist("uniform", 0.0, -1.0, 1.0)}
    d1, _ = uncertainty.draw_inputs(a, 5000, seed=7)
    d2, _ = uncertainty.draw_inputs(a, 5000, seed=7)
    d3, _ = uncertainty.draw_inputs(b, 5000, seed=7)
    d4, _ = uncertainty.draw_inputs(a, 5000, seed=8)
    assert np.array_equal(d1["x"], d2["x"]) and np.array_equal(d1["x"], d3["x"]) and not np.array_equal(d1["x"], d4["x"])


def test_rank_correlation_is_recovered():
    dists = {"a": uncertainty.Dist("pert", 1.0, 0.5, 3.0), "b": uncertainty.Dist("lognormal", 2.0, 1.0, 4.0), "c": uncertainty.Dist("uniform", 0.0, 0.0, 1.0)}
    target = np.array([[1.0, 0.6, -0.3], [0.6, 1.0, 0.0], [-0.3, 0.0, 1.0]])
    draws, rep = uncertainty.draw_inputs(dists, 20000, seed=11, correlations={"names": ["a", "b", "c"], "matrix": target.tolist()})
    got = np.asarray(rep["achieved_rank_correlation"])
    assert np.max(np.abs(got - target)) < 0.03
    # marginals are untouched by the reordering
    alone, _ = uncertainty.draw_inputs({"a": dists["a"]}, 20000, seed=11)
    assert np.allclose(np.sort(draws["a"]), np.sort(alone["a"]))
    assert uncertainty.check_correlation(np.array([[1, 0.9, 0.9], [0.9, 1, -0.9], [0.9, -0.9, 1]]), ["a", "b", "c"])


def test_convergence_check():
    rng = np.random.default_rng(5)
    big = uncertainty.convergence(rng.normal(size=40000))
    small = uncertainty.convergence(rng.normal(size=1000))
    assert big["converged"] and not small["converged"] and small["suggested_runs"] > 1000
    assert "too few" in uncertainty.convergence(rng.normal(size=200))["reason"]
    s = uncertainty.summarise(np.array([-1.0, 1.0, 2.0, 3.0]))
    assert s["probability_positive"] == 0.75


def test_legacy_montecarlo_interface():
    params = [montecarlo.Param("x", 1.0, 0.5, 1.5, "uniform"), montecarlo.Param("y", 2.0)]
    sim = montecarlo.simulate(lambda p: p["x"] * p["y"], params, runs=4000, seed=1)
    assert 1.0 < sim["p5"] < sim["p50"] < sim["p95"] < 3.0 and sim["probability_positive"] == 1.0
    rows = montecarlo.tornado(lambda p: p["x"] * p["y"], params)
    assert rows[0]["param"] == "x" and math.isclose(rows[0]["swing"], 2.0)
    sv = montecarlo.switching_value(lambda p: p["x"] * p["y"] - 1.5, params, "x", 0.0, 3.0)
    assert math.isclose(sv, 0.75, abs_tol=1e-6)


# ------------------------------------------------------------------------------------------- distribution
def test_inequality_measures_known_values():
    assert math.isclose(distribution.gini([1, 1, 1, 1]), 0.0, abs_tol=1e-12)
    assert math.isclose(distribution.gini([0, 0, 0, 1]), 0.75, abs_tol=1e-12)
    income = np.array([10.0, 20.0, 30.0, 40.0])
    assert math.isclose(distribution.kakwani(0.1 * income, income), 0.0, abs_tol=1e-12)   # proportional tax
    assert distribution.kakwani(np.array([0.0, 0.0, 3.0, 8.0]), income) > 0                   # progressive tax
    assert math.isclose(distribution.reynolds_smolensky(income, income), 0.0, abs_tol=1e-12)
    w = distribution.welfare_weights(np.array([10.0, 5.0]), 10.0)
    assert math.isclose(w[0], 1.0) and math.isclose(w[1], 2 ** 1.25)


def test_incidence_table_adds_up_and_flags_the_burden():
    tab = distribution.incidence_table(["micro", "medium"], [-10.0, 5.0], population=[100.0, 10.0], income=[1.0, 50.0], cost=[20.0, 30.0],
                                       income_word="turnover", households=False, labels={"micro": "micro firms", "medium": "medium firms"})
    assert math.isclose(sum(r["net"] for r in tab["rows"]), -5.0)
    assert tab["losers"] == ["micro"] and tab["winners"] == ["medium"]
    assert tab["verdict"].startswith("disproportionate: the cost falls hardest on micro firms")
    legacy = distribution.incidence([distribution.Group("poor", 100, 0.2, cost_per_unit=5), distribution.Group("rich", 100, 0.8, cost_per_unit=5)])
    assert legacy["verdict"].startswith("regressive")


def test_tax_transfer_incidence_adds_to_total():
    pop = taxsim.synthetic_population([1000.0 * (i + 1) for i in range(10)], [100.0] * 10, seed=2)
    out = taxsim.simulate(pop, taxed_share=0.5, tax_rate_change=0.02, transfer_by_decile=[50.0] * 3 + [0.0] * 7)
    assert math.isclose(sum(r["net"] for r in out["rows"]), out["totals"]["net"], rel_tol=1e-9)
    assert math.isclose(out["totals"]["transfer"], 50.0 * 300.0, rel_tol=1e-9)                 # 3 deciles x 100 households x 50
    assert out["gini_after"] < out["gini_before"]


# ------------------------------------------------------------------------------------------- simulations
def test_bass_and_mandate_paths():
    t = np.arange(10, dtype=float)
    share = adoption.bass_share(t, 0.03, 0.38, ceiling=1.0)
    tau = t + 1.0
    expected = (1 - np.exp(-0.41 * tau)) / (1 + (0.38 / 0.03) * np.exp(-0.41 * tau))
    assert np.allclose(share, expected) and np.all(np.diff(share) > 0)
    floor = adoption.mandate_floor(np.arange(2027, 2033, dtype=float), 2029, 0.9, ramp_years=2)
    assert np.allclose(floor, [0, 0, 0.45, 0.9, 0.9, 0.9])
    p, q, rmse = adoption.fit_bass(t, share)
    assert abs(p - 0.03) < 0.005 and abs(q - 0.38) < 0.03 and rmse < 1e-3


def test_compliance_cost_arithmetic():
    t = np.arange(2, dtype=float).reshape(1, 1, -1)
    params = {"firms": 100.0, "share": np.array([[[0.5, 1.0]]]), "new": np.array([[[0.5, 0.5]]]), "one_off_per_firm": 10.0, "recurring_per_firm": 2.0,
              "actions_per_firm": 50.0, "hours_saved_per_action": 0.1, "tariff": 4.0, "overhead": 0.0, "turnover_per_firm": 1000.0}
    out, checks = compliance.component(params, t, t + 2027, {})
    assert np.allclose(out["one_off"][0][0, 0], [500.0, 500.0]) and np.allclose(out["recurring"][0][0, 0], [100.0, 200.0])
    assert np.allclose(out["time_saving"][0][0, 0], [1000.0, 2000.0])        # 50 adopters x 50 x 0.1 h x 4
    assert all(ok for _, ok, _ in checks["items"])


def test_queue_stays_level_when_capacity_meets_arrivals():
    res = stockflow.project(initial=100.0, arrivals=50.0, capacity=50.0, abandonment=0.0, exit_rate=0.0, years=5, form="queue")
    assert np.allclose(res["end"], 100.0) and np.allclose(res["waiting_years"], 2.0)


def test_behavioural_response_and_pass_through():
    assert math.isclose(behaviour.pass_through_share(1.0, -1.0), 0.5)
    res = behaviour.respond(quantity=1000.0, price=10.0, tax_change=1.0, elasticity=-0.5, pass_through=1.0)
    dq = 1000.0 * (1.1 ** -0.5 - 1.0)                                          # constant elasticity: Q1 = Q0 (P1/P0)^e
    assert math.isclose(res["quantity_change"], dq)
    assert math.isclose(res["deadweight_loss"], 0.5 * 1.0 * abs(dq))           # Harberger triangle
    assert math.isclose(res["static_revenue_change"], 1000.0)


def test_leontief_multipliers_are_context_only():
    a = np.array([[0.2, 0.3], [0.4, 0.1]])
    inv = multipliers.leontief(a)
    assert np.allclose(inv, np.array([[0.9, 0.3], [0.4, 0.8]]) / 0.6)
    assert np.allclose(multipliers.output_multipliers(a), [1.3 / 0.6, 1.1 / 0.6])                 # column sums of the inverse
    out = multipliers.impact(a, [1.0, 0.0], ["agri", "industry"])
    assert out["counted_in_npv"] is False and out["caveats"]


def test_legacy_scenarios_and_scm():
    assert [round(v) for v in scenarios.project(100, 0.1, 3)] == [100, 110, 121]
    traj = scenarios.trajectory([0] * 5, 100, 4)
    assert traj[0] == 0 and traj[4] == 100 and 0 < traj[2] < 100
    res = scm.standard_cost_model([scm.Obligation("report", 100, 2, 1.0, 10.0, overhead_rate=0.0), scm.Obligation("register", 100, 1, 1.0, 10.0, overhead_rate=0.0, one_off=True)])
    assert res.recurring_per_year == 2000.0 and res.one_off == 1000.0 and res.present_value(2, schedule=0.0) == 5000.0


# ------------------------------------------------------------------------------------------- CEA, MCA, risk, five case
def test_cea_dominance_and_extended_dominance():
    out = cea.analyse({"A": {"cost": 10, "outcome": 5}, "B": {"cost": 12, "outcome": 4}, "C": {"cost": 20, "outcome": 10}, "D": {"cost": 15, "outcome": 6}})
    status = {r["option"]: r["status"] for r in out["rows"]}
    assert status == {"A": "frontier", "B": "dominated", "C": "frontier", "D": "extendedly dominated"}
    assert out["frontier"] == ["A", "C"] and math.isclose(next(r for r in out["rows"] if r["option"] == "C")["icer"], 2.0)


def test_mca_ranking_weight_switch_point_and_rank_acceptability():
    crit = [mca.Criterion("c1", 0.6, scale=(0, 1)), mca.Criterion("c2", 0.4, scale=(0, 1))]
    raw = {"A": {"c1": 1.0, "c2": 0.0}, "B": {"c1": 0.0, "c2": 1.0}}
    res = mca.mca(raw, crit, robustness_runs=200)
    assert res.ranking == ["A", "B"]
    sweep = {r["criterion"]: r for r in mca.weight_sensitivity(raw, crit)}
    assert len(sweep["c1"]["switches"]) == 1 and abs(sweep["c1"]["switches"][0]["share"] - 0.5) <= 0.01
    ra = mca.rank_acceptability(raw, crit, runs=2000, seed=1)
    assert ra["rank_probabilities"]["A"][0] > 0.5 and math.isclose(sum(ra["rank_probabilities"]["A"]), 1.0)


def test_risk_quantification_expected_value():
    out = risk.quantify([{"name": "outage", "likelihood": 2, "impact": {"value": 60, "low": 20, "high": 100}}], runs=100000, seed=3)
    row = out["rows"][0]
    assert row["probability"] == risk.LIKELIHOOD_BANDS[2] and math.isclose(row["expected"], 0.125 * 60.0)
    assert abs(row["simulated_mean"] - row["expected"]) < 0.3


def test_optimism_bias_from_the_green_book_table():
    ob = fivecase.optimism_bias("equipment_development", mitigation=0.75)
    assert math.isclose(ob["uplift"], 0.5) and ob["upper"] == 2.0 and ob["lower"] == 0.10
    low = fivecase.optimism_bias("standard_building", mitigation=0.99)
    assert low["warnings"] and math.isclose(fivecase.apply_optimism_bias(100, 0.24), 124.0)
    with pytest.raises(ValueError):
        fivecase.optimism_bias("not_a_type")
    table = fivecase.appraisal_summary_table([fivecase.OptionAppraisal("A", cba.cba([0, 10], [5, 0], 0.0))])
    assert table[0]["npsv"] == 5.0 and table[0]["rank_by_npsv"] == 1 and "| option |" in report.markdown_table(table)


def test_report_has_no_chart_drawing():
    assert not hasattr(report, "bar_chart_svg") and not hasattr(report, "line_chart_svg")
    assert report.prob(0.9996) == ">99%" and report.prob(0.004) == "<1%" and report.prob(1.0) == "100%"
