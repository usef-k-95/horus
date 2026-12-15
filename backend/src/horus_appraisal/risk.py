"""Risk-register quantification: from likelihood and impact to a risk allowance with a range.

Each quantified risk has a probability of occurring in the appraisal period (or a 1 to 5 likelihood
score, read through LIKELIHOOD_BANDS), a cost impact with a range, and a year or spread. The Monte
Carlo draws each risk as an event (it happens or not) times an impact; the expected value is the
risk allowance in the central case, and P80 or P90 of the total is the contingency to hold.

The likelihood bands are a Horus convention for registers scored 1 to 5; use the client's own
scale where it has one and record which was used.
"""

from __future__ import annotations

import numpy as np

from .uncertainty import Dist, stream

LIKELIHOOD_BANDS = {1: 0.025, 2: 0.125, 3: 0.35, 4: 0.65, 5: 0.90}   # midpoints of <5%, 5-20%, 20-50%, 50-80%, >80%


def probability_of(risk: dict) -> float:
    if risk.get("probability") is not None:
        p = float(risk["probability"])
    elif risk.get("likelihood") is not None:
        p = LIKELIHOOD_BANDS[int(risk["likelihood"])]
    else:
        raise ValueError(f"risk '{risk.get('name')}' needs a probability or a likelihood score from 1 to 5")
    if not 0 <= p <= 1:
        raise ValueError(f"risk '{risk.get('name')}': probability must be between 0 and 1")
    return p


def impact_dist(risk: dict) -> Dist:
    imp = risk.get("impact")
    if isinstance(imp, (int, float)):
        return Dist("point", float(imp))
    return Dist(imp.get("distribution", "triangular" if imp.get("low") is not None else "point"), float(imp["value"]), imp.get("low"), imp.get("high"))


def quantify(risks: list[dict], runs: int = 10000, seed: int = 0) -> dict:
    """Expected value and percentiles of the total cost of the risks, and each risk's contribution."""
    total = np.zeros(runs)
    rows = []
    for r in risks:
        p = probability_of(r)
        d = impact_dist(r)
        rng = stream(seed, "risk:" + str(r.get("name")))
        happens = rng.random(runs) < p
        impact = d.sample(runs, rng)
        cost = happens * impact
        total += cost
        rows.append({"name": r.get("name"), "probability": p, "expected": float(p * float(np.mean(d.mean()))), "simulated_mean": float(cost.mean()),
                     "p90": float(np.percentile(cost, 90)), "score": (int(r["likelihood"]) * int(r["impact_score"])) if r.get("likelihood") and r.get("impact_score") else None})
    rows.sort(key=lambda x: -x["expected"])
    return {"runs": runs, "seed": seed, "expected": float(total.mean()), "p50": float(np.percentile(total, 50)), "p80": float(np.percentile(total, 80)),
            "p90": float(np.percentile(total, 90)), "rows": rows,
            "note": "Expected value is the central-case risk allowance; P80 or P90 is the contingency. Do not add an optimism-bias uplift for the same risks twice."}
