"""Adoption and take-up: who takes up an instrument, and when.

Voluntary diffusion follows the Bass (1969) model, where the yearly hazard of adopting is
p + q x (share already adopted): p is the pull of outside influence (publicity, incentives), q the
pull of imitation (suppliers, peers). A logistic curve is the alternative when only a midpoint and a
speed can be argued. A mandate imposes a floor: from the mandate year, compliance ramps linearly to
the compliance rate over the ramp years. The path is the higher of the two.

    voluntary(t) = s0 + (ceiling - s0) x F(t + 1),  F(tau) = (1 - e^-(p+q)tau) / (1 + (q/p) e^-(p+q)tau)
    mandated(t)  = compliance x min(1, (year - mandate_year + 1) / ramp_years)  for year >= mandate_year
    share(t)     = max(voluntary(t), mandated(t));  new(t) = share(t) - share(t - 1), share(-1) = s0
"""

from __future__ import annotations

import numpy as np

from .expr import bass_cdf


def bass_share(t, p, q, ceiling=1.0, start=0.0):
    """Cumulative share adopted at the end of year index t (0 = first year)."""
    return start + (ceiling - start) * bass_cdf(np.asarray(t, float) + 1.0, p, q)


def bass_new_adopters(t, p, q, ceiling=1.0, start=0.0):
    share = bass_share(t, p, q, ceiling, start)
    prev = np.concatenate([np.broadcast_to(np.asarray(start, float), share[..., :1].shape), share[..., :-1]], axis=-1)
    return share - prev


def logistic_share(year, k, mid_year, ceiling=1.0, start=0.0):
    return np.maximum(start, ceiling / (1.0 + np.exp(-np.asarray(k, float) * (np.asarray(year, float) - mid_year))))


def mandate_floor(year, mandate_year, compliance, ramp_years=1.0):
    year = np.asarray(year, float)
    mandate_year = np.asarray(mandate_year, float)
    ramp = np.maximum(np.asarray(ramp_years, float), 1e-9)
    with np.errstate(invalid="ignore"):
        frac = np.where(np.isfinite(mandate_year), (year - mandate_year + 1.0) / ramp, 0.0)
    return np.asarray(compliance, float) * np.clip(frac, 0.0, 1.0)


def path(t, year, *, model="bass", start=0.0, ceiling=1.0, p=0.03, q=0.3, k=0.5, mid_year=None,
         mandate_year=np.inf, compliance=1.0, ramp_years=1.0):
    if model == "bass":
        voluntary = bass_share(t, p, q, ceiling, start)
    elif model == "logistic":
        voluntary = logistic_share(year, k, mid_year, ceiling, start)
    elif model == "none":
        voluntary = np.broadcast_to(np.asarray(start, float), np.broadcast_shapes(np.shape(start), np.shape(t))).copy()
    else:
        raise ValueError(f"adoption model '{model}' is not 'bass', 'logistic' or 'none'")
    share = np.maximum(voluntary, mandate_floor(year, mandate_year, compliance, ramp_years))
    prev = np.concatenate([np.broadcast_to(np.asarray(start, float) * np.ones_like(share[..., :1]), share[..., :1].shape), share[..., :-1]], axis=-1)
    return share, share - prev


# ---------------------------------------------------------------------------------------------- component
PARAMS = {
    "start_share": {"unit": "fraction", "default": 0.0, "doc": "share adopted before the first year"},
    "ceiling": {"unit": "fraction", "default": 1.0, "doc": "the most that would ever adopt voluntarily"},
    "p": {"unit": "fraction", "default": None, "doc": "Bass innovation coefficient (yearly)", "models": ("bass",)},
    "q": {"unit": "fraction", "default": 0.0, "doc": "Bass imitation coefficient (yearly)", "models": ("bass",)},
    "k": {"unit": "fraction", "default": None, "doc": "logistic speed", "models": ("logistic",)},
    "mid_year": {"unit": "calendar year", "default": None, "doc": "logistic midpoint year", "models": ("logistic",)},
    "mandate_year": {"unit": "calendar year", "default": float("inf"), "doc": "first year of a mandate; leave out or null for none"},
    "compliance": {"unit": "fraction", "default": 1.0, "doc": "share complying once a mandate has ramped up"},
    "ramp_years": {"unit": "number", "default": 1.0, "doc": "years for compliance to ramp up after the mandate year"},
    "population": {"unit": None, "default": None, "doc": "optional: the number that could adopt, to give counts"},
}
OUTPUTS = {"share": "fraction adopted", "new": "fraction newly adopting in the year", "adopters": "count (with population)", "new_adopters": "count (with population)"}


def component(params: dict, t, year, options: dict) -> tuple[dict, dict]:
    model = options.get("model", "bass")
    share, new = path(t, year, model=model, start=params["start_share"], ceiling=params["ceiling"], p=params.get("p"),
                      q=params.get("q", 0.0), k=params.get("k"), mid_year=params.get("mid_year"),
                      mandate_year=params["mandate_year"], compliance=params["compliance"], ramp_years=params["ramp_years"])
    out = {"share": (share, "fraction"), "new": (new, "fraction")}
    if params.get("population") is not None:
        pop, pop_unit = params["population"], options.get("population_unit", "number")
        out["adopters"] = (share * pop, pop_unit)
        out["new_adopters"] = (new * pop, pop_unit)
        out["population"] = (np.broadcast_to(np.asarray(pop, float), np.broadcast_shapes(np.shape(pop), np.shape(share))).copy(), pop_unit)
    return out, checks(params, share, new, model)


def checks(params, share, new, model) -> dict:
    items = []
    s0, ceil, comp = (np.asarray(params[k], float) for k in ("start_share", "ceiling", "compliance"))
    items.append(("shares lie between 0 and 1", bool(np.all((share >= -1e-12) & (share <= 1 + 1e-12))), "adoption share outside 0 to 1"))
    items.append(("start share is at or below the ceiling", bool(np.all(s0 <= ceil + 1e-12)), "the start share is above the ceiling"))
    items.append(("adoption never falls", bool(np.all(new >= -1e-9)), "the share falls in some year: a mandate below the voluntary path, or a ceiling below the start"))
    if model == "bass":
        p, q = np.asarray(params["p"], float), np.asarray(params["q"], float)
        items.append(("innovation coefficient p is positive", bool(np.all(p > 0)), "p must be above zero"))
        items.append(("p is at most 0.1", bool(np.all(p <= 0.1)), "p above 0.1 means over a tenth of non-adopters adopt each year from outside influence alone; check it against the evidence"))
        items.append(("q is at most 1", bool(np.all(q <= 1)), "q above 1 makes adoption almost instantaneous once it starts; check it against comparator uptake"))
    finite = np.isfinite(np.asarray(params["mandate_year"], float))
    if np.any(finite):
        items.append(("mandated compliance is above the start share", bool(np.all(np.where(finite, comp >= s0, True))), "a mandate whose compliance rate is below current adoption changes nothing"))
    return {"items": items}


def describe(model: str = "bass") -> dict:
    return {
        "model": "adoption",
        "equations": ["voluntary(t) = s0 + (ceiling - s0) x F(t+1), F(tau) = (1 - exp(-(p+q) tau)) / (1 + (q/p) exp(-(p+q) tau))" if model == "bass"
                      else "voluntary(year) = max(s0, ceiling / (1 + exp(-k (year - mid_year))))",
                      "mandated(year) = compliance x min(1, (year - mandate_year + 1) / ramp_years) from the mandate year",
                      "share = max(voluntary, mandated); new = share - share of the year before"],
        "inputs": {k: v["doc"] for k, v in PARAMS.items() if not v.get("models") or model in v["models"]},
        "limits": ["Adopters never revert; each firm or household decides once.",
                   "Every member of a group behaves like the group average; spread within a group is not modelled.",
                   "Enforcement is summarised by the compliance rate; its cost and its effect over time are separate inputs.",
                   "The coefficients come from comparators or judgement; a mandate's ramp is linear by assumption."],
        "validation": ["Back-test: fit p and q to a comparator's observed uptake and compare the fitted curve with its later years.",
                       "Check the first years against the latest observed uptake in the baseline."],
    }


def fit_bass(years_since_launch, shares, ceiling=1.0, start=0.0):
    """Least-squares Bass coefficients for observed cumulative shares at the end of each year since
    launch (year 0 is the first year, as in bass_share), by a grid search refined twice.
    Returns (p, q, rmse). For back-testing a curve against a comparator's history."""
    t = np.asarray(years_since_launch, float)
    y = np.asarray(shares, float)
    best = (None, None, np.inf)
    p_grid, q_grid = np.linspace(0.001, 0.2, 80), np.linspace(0.0, 1.5, 80)
    for _ in range(3):
        P, Qg = np.meshgrid(p_grid, q_grid, indexing="ij")
        pred = bass_share(t[None, None, :], P[..., None], Qg[..., None], ceiling, start)  # same end-of-year convention as the model
        err = np.sqrt(np.mean((pred - y) ** 2, axis=-1))
        i, j = np.unravel_index(np.argmin(err), err.shape)
        best = (float(P[i, j]), float(Qg[i, j]), float(err[i, j]))
        dp, dq = (p_grid[1] - p_grid[0]) * 2, (q_grid[1] - q_grid[0]) * 2
        p_grid = np.linspace(max(1e-4, best[0] - dp), best[0] + dp, 40)
        q_grid = np.linspace(max(0.0, best[1] - dq), best[1] + dq, 40)
    return best
