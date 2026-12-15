"""Stock-and-flow projections for capacity and caseload problems: courts, clinics, permits, inspections.

Two forms:
- queue: cases arrive, a capacity serves them, the rest wait.
      available(t) = backlog(t) + arrivals(t);  served(t) = min(capacity(t), available(t))
      backlog(t+1) = (available(t) - served(t)) x (1 - abandonment)
      waiting(t)   = backlog(t+1) / served(t)   (years, by Little's law in a steady state)
- stock: a population with entries and exits.
      stock(t+1) = stock(t) x (1 - exit_rate) + inflow(t)
"""

from __future__ import annotations

import numpy as np

PARAMS = {
    "initial": {"unit": None, "default": 0.0, "doc": "backlog or stock at the start of the first year"},
    "arrivals": {"unit": None, "default": 0.0, "doc": "new cases or entries in each year"},
    "capacity": {"unit": None, "default": None, "doc": "cases that can be served in a year (queue form)"},
    "abandonment": {"unit": "fraction", "default": 0.0, "doc": "share of the waiting backlog that leaves each year (queue form)"},
    "exit_rate": {"unit": "fraction", "default": 0.0, "doc": "share of the stock leaving each year (stock form)"},
}
OUTPUTS = {"stock": "start-of-year stock or backlog", "served": "cases served (queue form)", "waiting_years": "years a case waits (queue form)", "end": "end-of-year stock or backlog"}


def project(initial, arrivals, capacity=None, abandonment=0.0, exit_rate=0.0, years: int = 10, form: str = "queue"):
    arrivals = np.asarray(arrivals, float)
    shape = np.broadcast_shapes(np.shape(initial), np.shape(arrivals)[:-1] + (1,) if np.ndim(arrivals) else (1,), np.shape(capacity)[:-1] + (1,) if capacity is not None and np.ndim(capacity) else (1,))
    lead = shape[:-1]
    arr = np.broadcast_to(arrivals, lead + (years,)) if np.ndim(arrivals) else np.full(lead + (years,), float(arrivals))
    cap = None if capacity is None else (np.broadcast_to(np.asarray(capacity, float), lead + (years,)) if np.ndim(capacity) else np.full(lead + (years,), float(capacity)))
    stock = np.empty(lead + (years,))
    end = np.empty(lead + (years,))
    served = np.zeros(lead + (years,))
    level = np.broadcast_to(np.asarray(initial, float), lead + (1,))[..., 0].copy()
    ab = np.broadcast_to(np.asarray(abandonment, float), lead + (1,))[..., 0] if np.ndim(abandonment) else float(abandonment)
    ex = np.broadcast_to(np.asarray(exit_rate, float), lead + (1,))[..., 0] if np.ndim(exit_rate) else float(exit_rate)
    for t in range(years):
        stock[..., t] = level
        if form == "queue":
            if cap is None:
                raise ValueError("the queue form needs a capacity")
            available = level + arr[..., t]
            s = np.minimum(cap[..., t], available)
            served[..., t] = s
            level = (available - s) * (1.0 - ab)
        elif form == "stock":
            level = level * (1.0 - ex) + arr[..., t]
        else:
            raise ValueError("form must be 'queue' or 'stock'")
        end[..., t] = level
    with np.errstate(divide="ignore", invalid="ignore"):
        waiting = np.where(served > 0, end / served, np.inf) if form == "queue" else None
    return {"stock": stock, "end": end, "served": served, "waiting_years": waiting}


def component(params: dict, t, year, options: dict) -> tuple[dict, dict]:
    form = options.get("form", "queue")
    years = np.shape(t)[-1]
    unit = options.get("count_unit", "number")
    res = project(params["initial"], params["arrivals"], params.get("capacity"), params["abandonment"], params["exit_rate"], years, form)
    out = {"stock": (res["stock"], unit), "end": (res["end"], unit)}
    items = [("stock never negative", bool(np.all(res["end"] >= -1e-9)), "the stock falls below zero")]
    if form == "queue":
        out["served"] = (res["served"], unit)
        waiting = np.where(np.isfinite(res["waiting_years"]), res["waiting_years"], 99.0)
        out["waiting_years"] = (waiting, "number")
        items.append(("backlog does not grow without limit", bool(np.all(res["end"][..., -1] <= 1.5 * np.maximum(res["end"][..., 0], 1e-9) + np.max(np.asarray(params["arrivals"], float)))), "the backlog keeps growing: capacity is below arrivals"))
    return out, {"items": items}


def describe(form: str = "queue") -> dict:
    eq = (["available = backlog + arrivals; served = min(capacity, available)", "backlog next year = (available - served) x (1 - abandonment)", "waiting years = backlog / served (Little's law, steady state)"]
          if form == "queue" else ["stock next year = stock x (1 - exit_rate) + inflow"])
    return {"model": "stock_flow", "form": form, "equations": eq, "inputs": {k: v["doc"] for k, v in PARAMS.items()},
            "limits": ["Yearly steps: seasonal peaks and within-year queues are averaged away.", "Cases are alike; priority rules and case mix are not modelled.",
                       "Waiting time from Little's law holds in a steady state, not while the backlog changes fast."],
            "validation": ["Back-cast the last three to five years of administrative data and compare the backlog with what was recorded."]}
