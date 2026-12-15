"""Behavioural response through elasticities, with pass-through and the deadweight loss.

A price change dp/p moves quantity by the constant-elasticity rule q1 = q0 x (1 + dp/p)^elasticity.
For a unit tax, the share passed to buyers is pass-through; with linear supply and demand it is
e_s / (e_s - e_d) (e_d negative). The deadweight loss is the Harberger triangle, 0.5 x tax x dq.
Elasticities come from the literature for comparable goods and countries; quote the range found.
"""

from __future__ import annotations

import numpy as np

PARAMS = {
    "quantity": {"unit": None, "default": None, "doc": "quantity before the change, per year"},
    "price": {"unit": None, "default": None, "doc": "price before the change, per unit (same money unit as the tax)"},
    "tax_change": {"unit": None, "default": 0.0, "doc": "change in the tax per unit"},
    "tax_before": {"unit": None, "default": 0.0, "doc": "tax per unit before the change"},
    "elasticity": {"unit": "fraction", "default": None, "doc": "price elasticity of demand (negative)"},
    "pass_through": {"unit": "fraction", "default": 1.0, "doc": "share of the tax change passed to buyers' price"},
}
OUTPUTS = {"quantity_after": "quantity", "quantity_change": "quantity", "price_after": "price", "revenue_change": "money", "deadweight_loss": "money", "static_revenue_change": "money"}


def pass_through_share(e_supply, e_demand):
    """Share of a unit tax borne by buyers with linear supply and demand (e_demand < 0)."""
    e_s, e_d = np.asarray(e_supply, float), np.asarray(e_demand, float)
    if np.any(e_d > 0) or np.any(e_s < 0):
        raise ValueError("use a negative demand elasticity and a non-negative supply elasticity")
    return e_s / (e_s - e_d)


def respond(quantity, price, tax_change, elasticity, pass_through=1.0, tax_before=0.0):
    q0, p0 = np.asarray(quantity, float), np.asarray(price, float)
    dp = np.asarray(pass_through, float) * np.asarray(tax_change, float)
    rel = dp / p0
    if np.any(rel <= -1):
        raise ValueError("the price change takes the price to zero or below")
    q1 = q0 * np.power(1.0 + rel, np.asarray(elasticity, float))
    t0, t1 = np.asarray(tax_before, float), np.asarray(tax_before, float) + np.asarray(tax_change, float)
    revenue = t1 * q1 - t0 * q0
    static = np.asarray(tax_change, float) * q0
    dwl = 0.5 * np.abs(np.asarray(tax_change, float) * (q1 - q0))
    return {"quantity_after": q1, "quantity_change": q1 - q0, "price_after": p0 + dp, "revenue_change": revenue, "static_revenue_change": static, "deadweight_loss": dwl}


def component(params: dict, t, year, options: dict) -> tuple[dict, dict]:
    res = respond(params["quantity"], params["price"], params["tax_change"], params["elasticity"], params["pass_through"], params["tax_before"])
    qu, mu = options.get("quantity_unit", "number"), "money"
    out = {"quantity_after": (res["quantity_after"], qu), "quantity_change": (res["quantity_change"], qu), "revenue_change": (res["revenue_change"], mu),
           "static_revenue_change": (res["static_revenue_change"], mu), "deadweight_loss": (res["deadweight_loss"], mu)}
    e = np.asarray(params["elasticity"], float)
    items = [("demand elasticity is negative or zero", bool(np.all(e <= 0)), "a positive demand elasticity: check the sign"),
             ("pass-through lies between 0 and 1.5", bool(np.all((np.asarray(params["pass_through"], float) >= 0) & (np.asarray(params["pass_through"], float) <= 1.5))), "pass-through outside 0 to 1.5: over-shifting beyond that is rare; check the evidence"),
             ("the price change is under half the price", bool(np.all(np.abs(np.asarray(params["pass_through"], float) * np.asarray(params["tax_change"], float) / np.asarray(params["price"], float)) < 0.5)), "a price change above 50 per cent: constant elasticities are unreliable that far from the data")]
    return out, {"items": items}


def describe() -> dict:
    return {"model": "behaviour", "equations": ["dp = pass_through x tax_change; q1 = q0 x (1 + dp/p0)^elasticity",
                                                 "revenue change = (tax_before + tax_change) x q1 - tax_before x q0",
                                                 "deadweight loss = 0.5 x |tax_change x (q1 - q0)| (Harberger triangle)"],
            "inputs": {k: v["doc"] for k, v in PARAMS.items()},
            "limits": ["Partial equilibrium: one market, other prices held fixed; substitution to untaxed goods is not modelled.",
                       "Constant elasticity over the whole change; reliable for modest price changes.",
                       "The deadweight loss triangle assumes no prior distortion in the market."],
            "validation": ["Compare the predicted quantity response with a past tax or price change in the same market (a back-test)."]}
