"""Cost-benefit arithmetic: present values, net present value, benefit-cost ratio, internal rate of
return, payback, equivalent annual value, switching values and price-basis conversion.

Flows are yearly, real (constant prices of one stated base year), year 0 first and undiscounted.
The model runner (model.py) builds the flows by option against the counterfactual; these functions
are the arithmetic, usable on their own. Discount schedules live in discounting.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, Sequence

import numpy as np

from . import discounting

# Legacy mapping kept for callers of the first toolkit: name -> rate function. Use discounting.SCHEDULES.
SCHEDULES: dict[str, Callable[[int], float]] = {name: sch.rate for name, sch in discounting.SCHEDULES.items()}
SCHEDULES.update({alias: discounting.SCHEDULES[target].rate for alias, target in discounting.ALIASES.items()})


def flat(rate: float) -> Callable[[int], float]:
    return lambda year: rate


def discount_factors(years: int, schedule: str | float | Callable[[int], float] = "green_book_2026") -> list[float]:
    """Discount factors for years 0..years-1 under a (possibly declining) forward-rate schedule."""
    return discounting.factors(years, schedule).tolist()


def present_value(flows: Sequence[float], schedule="green_book_2026") -> float:
    flows = np.asarray(flows, float)
    return float(np.dot(flows, discounting.factors(len(flows), schedule)))


def npv(benefits: Sequence[float], costs: Sequence[float], schedule="green_book_2026") -> float:
    return present_value(np.asarray(benefits, float) - np.asarray(costs, float), schedule)


def bcr(pv_benefits: float, pv_costs: float) -> float | None:
    """Benefit-cost ratio; None when the costs are not positive (the ratio would mislead)."""
    return None if pv_costs <= 0 else pv_benefits / pv_costs


def irr(flows: Sequence[float], low: float = -0.99, high: float = 10.0) -> dict:
    """Internal rate of return of a net flow: the rate at which its present value is zero.

    Returns {"irr": rate or None, "roots": [...], "note": ...}. A flow that changes sign more than once
    can have several rates or none; the note says so and the net present value should be used."""
    f = np.asarray(flows, float)
    signs = np.sign(f[np.abs(f) > 1e-12])
    changes = int(np.sum(signs[1:] != signs[:-1])) if signs.size > 1 else 0
    if changes == 0:
        return {"irr": None, "roots": [], "sign_changes": 0, "note": "The net flow never changes sign, so there is no internal rate of return."}

    def pv_at(r):
        return float(np.sum(f / (1.0 + r) ** np.arange(f.size)))

    grid = np.concatenate([np.linspace(low, -0.5, 50, endpoint=False), np.linspace(-0.5, 1.0, 600, endpoint=False), np.geomspace(1.0, high, 100)])
    vals = np.array([pv_at(r) for r in grid])
    roots = []
    for i in range(grid.size - 1):
        a, b, fa, fb = grid[i], grid[i + 1], vals[i], vals[i + 1]
        if fa == 0:
            roots.append(float(a))
        elif fa * fb < 0:
            for _ in range(100):
                m = 0.5 * (a + b)
                fm = pv_at(m)
                if fa * fm <= 0:
                    b, fb = m, fm
                else:
                    a, fa = m, fm
            roots.append(float(0.5 * (a + b)))
    note = None
    if len(roots) > 1:
        note = f"The net flow changes sign {changes} times and has {len(roots)} internal rates of return; quote the net present value instead."
    elif not roots:
        note = "No internal rate of return between -99 and 1,000 per cent."
    return {"irr": roots[0] if len(roots) == 1 else None, "roots": roots, "sign_changes": changes, "note": note}


def payback(net_flows: Sequence[float], schedule=None) -> int | None:
    """First year index from which the cumulative (discounted, when a schedule is given) net flow is
    non-negative and stays so; None when that never happens within the horizon."""
    f = np.asarray(net_flows, float)
    if schedule is not None:
        f = f * discounting.factors(f.size, schedule)
    cum = np.cumsum(f)
    for i in range(f.size):
        if np.all(cum[i:] >= -1e-12) and (i > 0 or f[0] >= 0):
            return int(i)
    return None


def switching_value_of_line(npv_total: float, pv_line_signed: float) -> float | None:
    """Proportional change in one line (signed: benefits positive, costs negative) that brings the
    net present value to zero: -0.4 means the line would have to fall by 40 per cent."""
    if pv_line_signed == 0:
        return None
    return -npv_total / pv_line_signed


@dataclass
class CBAResult:
    pv_benefits: float
    pv_costs: float
    npv: float
    bcr: float | None
    payback_year: int | None
    years: int
    schedule: str
    irr: float | None = None
    eav: float | None = None

    def as_dict(self) -> dict:
        return {"pv_benefits": round(self.pv_benefits, 2), "pv_costs": round(self.pv_costs, 2), "npv": round(self.npv, 2),
                "bcr": None if self.bcr is None else round(self.bcr, 3), "payback_year": self.payback_year, "years": self.years,
                "schedule": self.schedule, "irr": None if self.irr is None else round(self.irr, 4), "eav": None if self.eav is None else round(self.eav, 2)}


def cba(benefits: Sequence[float], costs: Sequence[float], schedule="green_book_2026") -> CBAResult:
    """Present values, NPV, BCR, IRR, discounted payback and equivalent annual value of two flows."""
    if len(benefits) != len(costs):
        raise ValueError("benefits and costs must cover the same years")
    b, c = np.asarray(benefits, float), np.asarray(costs, float)
    f = discounting.factors(len(b), schedule)
    pv_b, pv_c = float(b @ f), float(c @ f)
    net = b - c
    name = schedule if isinstance(schedule, str) else ("flat" if isinstance(schedule, (int, float)) else "custom")
    return CBAResult(pv_b, pv_c, pv_b - pv_c, bcr(pv_b, pv_c), payback(net, schedule), len(b), name,
                     irr(net)["irr"], (pv_b - pv_c) / float(f.sum()))


def annuity_factor(rate: float, years: int) -> float:
    """Present value of 1 a year for `years` years, paid at the end of each year, at a flat rate."""
    if rate == 0:
        return float(years)
    return (1 - (1 + rate) ** (-years)) / rate


def equivalent_annual(pv: float, rate: float, years: int) -> float:
    """Spread a present value evenly over `years` (end-of-year payments; used for EANDCB-type figures)."""
    return pv / annuity_factor(rate, years)


def real_from_nominal(nominal: Iterable[float], inflation: float) -> list[float]:
    """Nominal values for years 0, 1, 2... into prices of year 0 at a constant inflation rate."""
    return [v / ((1 + inflation) ** i) for i, v in enumerate(nominal)]


def apply_uplift(costs: Sequence[float], uplift: float) -> list[float]:
    """Costs raised by an uplift (optimism bias or a risk allowance), as a fraction: 0.24 adds 24 per cent."""
    return [c * (1.0 + uplift) for c in costs]


def residual_value(outlays: Sequence[float], useful_life: float) -> float:
    """Undepreciated value, at the end of the horizon, of outlays made in each year (straight-line):
    an outlay in year t has served (T - t) years of a `useful_life`-year life."""
    o = np.asarray(outlays, float)
    T = o.size
    used = T - np.arange(T)
    remaining = np.clip(1.0 - used / float(useful_life), 0.0, 1.0)
    return float(np.sum(o * remaining))
