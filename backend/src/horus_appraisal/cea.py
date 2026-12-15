"""Cost-effectiveness analysis, for when the benefits cannot honestly be monetised.

Each option has a present value of cost and a measure of outcome in natural units (cases resolved,
children vaccinated, firms compliant), discounted at the same rate as costs where the outcome
accrues over time. Options are ordered by outcome; an option is dominated if another gives more
outcome for less cost, and extendedly dominated if a mix of its neighbours would beat it. The
incremental cost-effectiveness ratios along the frontier are what the decision maker weighs
against what an extra unit of outcome is worth to them.
"""

from __future__ import annotations


def analyse(options: dict[str, dict], outcome_unit: str = "unit of outcome") -> dict:
    """options: {name: {"cost": PV cost, "outcome": PV or count of outcome}}."""
    rows = []
    for name, v in options.items():
        cost, outcome = float(v["cost"]), float(v["outcome"])
        rows.append({"option": name, "cost": cost, "outcome": outcome, "cost_per_outcome": (cost / outcome) if outcome > 0 else None, "status": "frontier"})
    rows.sort(key=lambda r: (r["outcome"], r["cost"]))
    # strict dominance: someone has at least as much outcome for less or equal cost (one strictly)
    for r in rows:
        for o in rows:
            if o is r:
                continue
            if o["outcome"] >= r["outcome"] and o["cost"] <= r["cost"] and (o["outcome"] > r["outcome"] or o["cost"] < r["cost"]):
                r["status"] = "dominated"
                r["dominated_by"] = o["option"]
                break
    # extended dominance: on the remaining frontier, ICERs must rise with outcome
    changed = True
    while changed:
        changed = False
        frontier = [r for r in rows if r["status"] == "frontier"]
        for i in range(1, len(frontier) - 1):
            a, b, c = frontier[i - 1], frontier[i], frontier[i + 1]
            icer_ab = (b["cost"] - a["cost"]) / (b["outcome"] - a["outcome"]) if b["outcome"] > a["outcome"] else float("inf")
            icer_bc = (c["cost"] - b["cost"]) / (c["outcome"] - b["outcome"]) if c["outcome"] > b["outcome"] else float("inf")
            if icer_ab > icer_bc:
                b["status"] = "extendedly dominated"
                changed = True
                break
    frontier = [r for r in rows if r["status"] == "frontier"]
    for i, r in enumerate(frontier):
        if i == 0:
            r["icer"] = None
        else:
            prev = frontier[i - 1]
            r["icer"] = (r["cost"] - prev["cost"]) / (r["outcome"] - prev["outcome"]) if r["outcome"] > prev["outcome"] else None
            r["icer_against"] = prev["option"]
    return {"outcome_unit": outcome_unit, "rows": rows, "frontier": [r["option"] for r in frontier],
            "note": "Choose along the frontier by what one more unit of outcome is worth; dominated options are never the best choice."}
