"""Tax and transfer incidence on income deciles or a synthetic population.

A static first-round incidence model: for each decile (or synthetic household), the change in tax paid
and transfers received, the net change in disposable income, and inequality before and after.

    tax_change   = households x income x taxed_consumption_share x tax_rate_change x (1 + behaviour)
    transfer     = households x transfer_per_household x take_up
    net          = transfer - tax_change;  net_share = net / (households x income)

`behaviour` is the proportional response of taxed consumption, elasticity x price change; leave it out
for the first-round (morning-after) incidence. The synthetic population spreads each decile's mean
income lognormally (a stated dispersion) so inequality within deciles is not lost.
"""

from __future__ import annotations

import numpy as np

from . import distribution as D

PARAMS = {
    "households": {"unit": "household", "default": None, "doc": "households in the group"},
    "income": {"unit": "money per household", "default": None, "doc": "disposable income per household per year"},
    "taxed_share": {"unit": "fraction", "default": 0.0, "doc": "share of income spent on the taxed goods"},
    "tax_rate_change": {"unit": "fraction", "default": 0.0, "doc": "change in the tax rate on those goods"},
    "transfer_per_household": {"unit": "money per household", "default": 0.0, "doc": "yearly transfer to an eligible household"},
    "take_up": {"unit": "fraction", "default": 1.0, "doc": "share of eligible households receiving the transfer"},
    "elasticity": {"unit": "fraction", "default": 0.0, "doc": "price elasticity of the taxed consumption (negative); zero for first-round incidence"},
}
OUTPUTS = {"tax_change": "money", "transfer": "money", "net": "money", "net_share": "fraction of income", "income_total": "money"}


def component(params: dict, t, year, options: dict) -> tuple[dict, dict]:
    hh = np.asarray(params["households"], float)
    income_total = hh * params["income"]
    rate = np.asarray(params["tax_rate_change"], float)
    behaviour = np.asarray(params["elasticity"], float) * rate
    tax = income_total * params["taxed_share"] * rate * (1.0 + behaviour)
    transfer = hh * params["transfer_per_household"] * params["take_up"]
    net = transfer - tax
    with np.errstate(divide="ignore", invalid="ignore"):
        share = np.where(income_total > 0, net / income_total, 0.0)
    out = {"tax_change": (tax, "money"), "transfer": (transfer, "money"), "net": (net, "money"), "net_share": (share, "fraction"), "income_total": (income_total, "money")}
    items = [("taxed share of income lies between 0 and 1", bool(np.all((np.asarray(params["taxed_share"], float) >= 0) & (np.asarray(params["taxed_share"], float) <= 1))), "a taxed share outside 0 to 1"),
             ("take-up lies between 0 and 1", bool(np.all((np.asarray(params["take_up"], float) >= 0) & (np.asarray(params["take_up"], float) <= 1))), "take-up outside 0 to 1")]
    return out, {"items": items}


def describe() -> dict:
    return {"model": "tax_transfer", "equations": ["tax change = households x income x taxed_share x rate change x (1 + elasticity x rate change)",
                                                    "transfer = households x transfer per household x take-up", "net = transfer - tax change"],
            "inputs": {k: v["doc"] for k, v in PARAMS.items()},
            "limits": ["First-round incidence: prices rise by the full tax unless an elasticity is given; producers' share and general-equilibrium effects are not modelled.",
                       "Deciles are represented by their averages unless a synthetic population is used; between-decile inequality understates the total.",
                       "Take-up is an input; errors of inclusion and exclusion in targeting are not modelled unless given by decile."],
            "validation": ["Reproduce the survey's published decile shares of income and of taxed consumption before using the model.",
                           "Compare with a published incidence study for the same tax where one exists."]}


def synthetic_population(decile_mean_income, households_per_decile, dispersion: float = 0.25, n_per_decile: int = 500, seed: int = 0):
    """Synthetic households: per decile, `n_per_decile` draws spread lognormally around the decile mean
    (sd of log income `dispersion`), rescaled so each decile keeps its mean; weights carry the population."""
    rng = np.random.default_rng(seed)
    means = np.asarray(decile_mean_income, float)
    pops = np.asarray(households_per_decile, float)
    incomes, weights, deciles = [], [], []
    for d, (m, pop) in enumerate(zip(means, pops)):
        draw = np.exp(rng.normal(0.0, dispersion, n_per_decile))
        draw = draw / draw.mean() * m
        incomes.append(draw)
        weights.append(np.full(n_per_decile, pop / n_per_decile))
        deciles.append(np.full(n_per_decile, d + 1))
    return {"income": np.concatenate(incomes), "weight": np.concatenate(weights), "decile": np.concatenate(deciles)}


def simulate(population: dict, taxed_share, tax_rate_change: float = 0.0, transfer_by_decile=None, take_up=1.0, elasticity: float = 0.0) -> dict:
    """Incidence of a consumption-tax change and a transfer on a synthetic or decile population.
    `taxed_share` is per decile (array of 10) or a single share."""
    inc, w, dec = (np.asarray(population[k], float) for k in ("income", "weight", "decile"))
    idx = dec.astype(int) - 1
    share = np.asarray(taxed_share, float)
    share = share[idx] if share.ndim else np.full_like(inc, float(share))
    tax = inc * share * tax_rate_change * (1.0 + elasticity * tax_rate_change)
    transfer = np.zeros_like(inc)
    if transfer_by_decile is not None:
        tb = np.asarray(transfer_by_decile, float)
        tu = np.asarray(take_up, float)
        transfer = tb[idx] * (tu[idx] if tu.ndim else float(tu))
    after = inc - tax + transfer
    rows = []
    for d in sorted(set(idx.tolist())):
        m = idx == d
        rows.append({"decile": d + 1, "households": float(w[m].sum()), "income": float((inc[m] * w[m]).sum()), "tax_change": float((tax[m] * w[m]).sum()),
                     "transfer": float((transfer[m] * w[m]).sum()), "net": float(((transfer[m] - tax[m]) * w[m]).sum()),
                     "net_share_of_income": float(((transfer[m] - tax[m]) * w[m]).sum() / (inc[m] * w[m]).sum())})
    out = {"rows": rows, "gini_before": D.gini(inc, w), "gini_after": D.gini(after, w),
           "reynolds_smolensky": D.reynolds_smolensky(inc, after, w)}
    if np.any(tax != 0):
        out["kakwani_tax"] = D.kakwani(tax, inc, w)
    out["totals"] = {k: float(sum(r[k] for r in rows)) for k in ("tax_change", "transfer", "net", "income")}
    return out
