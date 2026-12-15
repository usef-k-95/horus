"""Monte Carlo for a model written as a Python function of named inputs (the first toolkit's interface),
plus one-way sensitivity (tornado) and switching values. The model runner (model.py) does the same
for a specification file, vectorised; use this for quick scripts.

Distributions: point, uniform, triangular, pert, normal, lognormal (see uncertainty.py). Draws come
from independent streams per input, seeded, so results are reproducible."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

from .uncertainty import Dist, convergence, draw_inputs, summarise


@dataclass
class Param:
    name: str
    central: float
    low: Optional[float] = None
    high: Optional[float] = None
    distribution: str = "point"  # point | uniform | triangular | pert | normal | lognormal

    def dist(self) -> Dist:
        if self.distribution == "point" or self.low is None or self.high is None or self.low == self.high:
            return Dist("point", self.central)
        return Dist(self.distribution, self.central, self.low, self.high)


def percentile(values: list[float], q: float) -> float:
    if not len(values):
        return float("nan")
    return float(np.percentile(np.asarray(values, float), q * 100.0))


def simulate(model: Callable[[dict[str, float]], float], params: list[Param], runs: int = 5000, seed: int = 42, correlations: dict | None = None) -> dict:
    dists = {p.name: p.dist() for p in params}
    draws, report = draw_inputs(dists, runs, seed, correlations)
    outcomes = np.empty(runs)
    for i in range(runs):
        outcomes[i] = model({p.name: (float(draws[p.name][i]) if p.name in draws else p.central) for p in params})
    out = summarise(outcomes)
    out["convergence"] = convergence(outcomes)
    out["draws_report"] = {k: v for k, v in report.items() if k != "seed"}
    return out


def tornado(model: Callable[[dict[str, float]], float], params: list[Param]) -> list[dict]:
    """Swing of the outcome when each parameter moves to its low and high with the others central."""
    base_inputs = {p.name: p.central for p in params}
    base = model(base_inputs)
    rows = []
    for p in params:
        if p.low is None and p.high is None:
            continue
        low_out = model({**base_inputs, p.name: p.low if p.low is not None else p.central})
        high_out = model({**base_inputs, p.name: p.high if p.high is not None else p.central})
        rows.append({"param": p.name, "base": base, "at_low": low_out, "at_high": high_out, "swing": abs(high_out - low_out)})
    rows.sort(key=lambda r: -r["swing"])
    return rows


def switching_value(model: Callable[[dict[str, float]], float], params: list[Param], name: str, lo: float, hi: float, tol: float = 1e-9, max_iter: int = 200) -> Optional[float]:
    """Value of one parameter at which the outcome crosses zero, by bisection; None if no crossing in [lo, hi]."""
    base_inputs = {p.name: p.central for p in params}

    def f(x: float) -> float:
        return model({**base_inputs, name: x})

    f_lo, f_hi = f(lo), f(hi)
    if f_lo == 0:
        return lo
    if f_hi == 0:
        return hi
    if f_lo * f_hi > 0:
        return None
    for _ in range(max_iter):
        mid = (lo + hi) / 2
        f_mid = f(mid)
        if abs(f_mid) < tol or (hi - lo) < tol * max(1.0, abs(mid)):
            return mid
        if f_lo * f_mid < 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2
