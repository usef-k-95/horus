"""Distributional analysis: who bears the costs and who gets the benefits.

Incidence by group (income decile, firm size class, region or any other grouping), winners and
losers, inequality before and after (Gini, concentration index, the Kakwani progressivity index and
the Reynolds-Smolensky redistribution index), and distributional weights.

Weights follow HM Treasury's Green Book (2026): the weight of a group is (national median equivalised
income / the group's median equivalised income) ^ 1.25, and a weighted net present value is always
shown next to the unweighted one, never instead of it. Weights apply to households, not to firms.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

GREEN_BOOK_ELASTICITY = 1.25


@dataclass
class Group:
    name: str
    population: float
    income_share: float | None = None   # share of total income (0..1) for progressivity
    cost_per_unit: float = 0.0
    benefit_per_unit: float = 0.0


def incidence(groups: list[Group]) -> dict:
    """Costs and benefits by group with a progressivity verdict (cost share against income share)."""
    total_cost = sum(g.population * g.cost_per_unit for g in groups)
    total_benefit = sum(g.population * g.benefit_per_unit for g in groups)
    rows = []
    for g in groups:
        cost = g.population * g.cost_per_unit
        benefit = g.population * g.benefit_per_unit
        rows.append({"group": g.name, "population": g.population, "cost": cost, "benefit": benefit, "net": benefit - cost,
                     "cost_share": (cost / total_cost) if total_cost else 0.0, "benefit_share": (benefit / total_benefit) if total_benefit else 0.0,
                     "income_share": g.income_share,
                     "cost_to_income_ratio": (cost / total_cost) / g.income_share if (total_cost and g.income_share) else None})
    verdict = None
    ratios = [r["cost_to_income_ratio"] for r in rows if r["cost_to_income_ratio"] is not None]
    if ratios and len(ratios) == len(rows):
        ordered = sorted(rows, key=lambda r: r["income_share"] or 0)
        if ordered[0]["cost_to_income_ratio"] > ordered[-1]["cost_to_income_ratio"] * 1.1:
            verdict = "regressive: lower-income groups bear a larger cost share than their income share"
        elif ordered[0]["cost_to_income_ratio"] < ordered[-1]["cost_to_income_ratio"] * 0.9:
            verdict = "progressive"
        else:
            verdict = "broadly proportional"
    return {"total_cost": total_cost, "total_benefit": total_benefit, "rows": rows, "verdict": verdict}


# ---------------------------------------------------------------------------------------------- inequality
def _lorenz(values, weights, order_by=None):
    v = np.asarray(values, float)
    w = np.ones_like(v) if weights is None else np.asarray(weights, float)
    key = v if order_by is None else np.asarray(order_by, float)
    idx = np.argsort(key, kind="stable")
    v, w = v[idx], w[idx]
    pop = np.concatenate([[0.0], np.cumsum(w) / w.sum()])
    total = (v * w).sum()
    if total == 0:
        raise ValueError("the values sum to zero, so their distribution is undefined")
    cum = np.concatenate([[0.0], np.cumsum(v * w) / total])
    return pop, cum


def gini(values, weights=None) -> float:
    """Gini coefficient of unit or grouped data (weights = population of each unit or group).

    For grouped data the result is the between-group Gini: it ignores inequality within groups and
    so understates the total; say so when quoting it."""
    pop, cum = _lorenz(values, weights)
    return float(1.0 - np.sum((pop[1:] - pop[:-1]) * (cum[1:] + cum[:-1])))


def concentration_index(amounts, ranking_income, weights=None) -> float:
    """Concentration of `amounts` (a tax, a benefit, a cost) across units ranked by income: positive
    when the amounts are concentrated among the better off."""
    pop, cum = _lorenz(amounts, weights, order_by=ranking_income)
    return float(1.0 - np.sum((pop[1:] - pop[:-1]) * (cum[1:] + cum[:-1])))


def kakwani(payments, income, weights=None) -> float:
    """Kakwani index: concentration of payments minus the Gini of pre-payment income. Positive means
    progressive (the better off pay a larger share of the payment than of income)."""
    return concentration_index(payments, income, weights) - gini(income, weights)


def reynolds_smolensky(income_before, income_after, weights=None) -> float:
    """Gini before minus the concentration of income after, ranked by income before: the
    redistribution achieved, net of re-ranking."""
    return gini(income_before, weights) - concentration_index(income_after, income_before, weights)


def welfare_weights(group_median_income, national_median_income, elasticity: float = GREEN_BOOK_ELASTICITY):
    """Green Book (2026) weights: (national median / group median) ^ elasticity."""
    g = np.asarray(group_median_income, float)
    if np.any(g <= 0) or national_median_income <= 0:
        raise ValueError("welfare weights need positive median incomes")
    return (float(national_median_income) / g) ** float(elasticity)


def winners_and_losers(net_by_group: dict[str, float], tolerance: float = 0.0) -> dict:
    winners = [g for g, v in net_by_group.items() if v > tolerance]
    losers = [g for g, v in net_by_group.items() if v < -tolerance]
    return {"winners": winners, "losers": losers, "unaffected": [g for g in net_by_group if g not in winners and g not in losers]}


def incidence_table(groups: list[str], net, population=None, income=None, cost=None, benefit=None, income_word: str = "income",
                    households: bool = True, labels: dict | None = None) -> dict:
    """Rows by group from present values (net, and optionally cost and benefit), with per-unit values,
    net as a share of income and a progressivity read-out across groups ranked by income per unit.
    For firms, pass income_word="turnover" and households=False: the read-out then says on whom the
    cost falls hardest (the SME test) rather than regressive or progressive."""
    net = np.asarray(net, float)
    rows = []
    for i, g in enumerate(groups):
        row = {"group": g, "net": float(net[i])}
        if cost is not None:
            row["cost"] = float(np.asarray(cost, float)[i])
        if benefit is not None:
            row["benefit"] = float(np.asarray(benefit, float)[i])
        if population is not None:
            pop = float(np.asarray(population, float)[i])
            row["population"] = pop
            row["net_per_unit"] = float(net[i] / pop) if pop else None
            if cost is not None:
                row["cost_per_unit"] = float(np.asarray(cost, float)[i] / pop) if pop else None
        if income is not None and population is not None:
            inc = float(np.asarray(income, float)[i])
            row["income_per_unit"] = inc
            if inc and row.get("cost_per_unit") is not None:
                row["cost_to_income"] = row["cost_per_unit"] / inc
            if inc and row.get("net_per_unit") is not None:
                row["net_to_income"] = row["net_per_unit"] / inc
        rows.append(row)
    out = {"rows": rows, **winners_and_losers({r["group"]: r["net"] for r in rows})}
    if income is not None and population is not None and cost is not None:
        ratios = [(r["income_per_unit"], r.get("cost_to_income"), r["group"]) for r in rows if r.get("cost_to_income") is not None]
        if len(ratios) == len(rows) and len(rows) >= 2:
            ratios.sort()
            (_, low, g_low), (_, high, g_high) = ratios[0], ratios[-1]
            name = lambda g: (labels or {}).get(g, g)
            out["disproportionality"] = (low / high) if high else None
            detail = f"{low:.2%} of {income_word} for {name(g_low)} against {high:.2%} for {name(g_high)}"
            if low > 1.1 * high:
                out["verdict"] = (f"regressive: the cost is a larger share of {income_word} for the lowest-income group ({detail})" if households
                                  else f"disproportionate: the cost falls hardest on {name(g_low)} ({detail})")
            elif low < 0.9 * high:
                out["verdict"] = (f"progressive: the cost is a larger share of {income_word} for the highest-income group ({detail})" if households
                                  else f"heavier on {name(g_high)} ({detail})")
            else:
                out["verdict"] = f"broadly proportional ({detail})"
            pops = np.asarray(population, float)
            incomes = np.asarray(income, float) * pops
            try:
                out["kakwani_cost"] = kakwani(np.asarray(cost, float), np.asarray(income, float), pops) if np.sum(cost) > 0 else None
                out["kakwani_note"] = "Between-group index over the groups shown; it ignores differences within groups."
            except ValueError:
                out["kakwani_cost"] = None
            del incomes
    return out
