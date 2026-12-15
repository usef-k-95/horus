"""Firm compliance costs by size class: the Standard Cost Model extended over time and adoption.

The Standard Cost Model (OECD; European Commission Better regulation toolbox, Tool #58) prices an
obligation as population x frequency x time x tariff, plus out-of-pocket costs. Here the population
is the firms that have adopted in each year, so one-off costs fall when firms adopt and recurring
costs grow with adoption; each size class has its own parameters, which is what the SME test needs.

    adopters(t)    = firms x share(t);   newcomers(t) = firms x new(t)
    one_off(t)     = newcomers(t) x one_off_per_firm
    recurring(t)   = adopters(t) x recurring_per_firm
    time_saving(t) = adopters(t) x actions_per_firm x hours_saved_per_action x tariff x (1 + overhead)
    burden(t)      = (one_off(t) + recurring(t)) / (firms x turnover_per_firm)   (with turnover)
"""

from __future__ import annotations

import numpy as np

PARAMS = {
    "firms": {"unit": "firm", "default": None, "doc": "firms in the class"},
    "share": {"unit": "fraction", "default": None, "doc": "share of the class that has adopted by the year (usually adoption.share)"},
    "new": {"unit": "fraction", "default": None, "doc": "share adopting in the year (usually adoption.new)"},
    "one_off_per_firm": {"unit": "money per firm", "default": 0.0, "doc": "set-up cost when a firm adopts: equipment, software, training"},
    "recurring_per_firm": {"unit": "money per firm", "default": 0.0, "doc": "yearly running cost once adopted"},
    "actions_per_firm": {"unit": None, "default": 0.0, "doc": "obligations per firm per year (for example invoices)"},
    "hours_saved_per_action": {"unit": None, "default": 0.0, "doc": "hours saved per action; negative when the obligation takes longer"},
    "tariff": {"unit": "money per hour", "default": 0.0, "doc": "loaded hourly cost of the person doing it"},
    "overhead": {"unit": "fraction", "default": 0.0, "doc": "overhead on the tariff when the tariff is a wage, not a loaded cost"},
    "turnover_per_firm": {"unit": "money per firm", "default": None, "doc": "optional: yearly turnover, for cost as a share of turnover"},
}
OUTPUTS = {"adopters": "firms", "newcomers": "firms", "one_off": "money", "recurring": "money", "time_saving": "money",
           "cost": "money", "burden": "fraction of turnover"}


def component(params: dict, t, year, options: dict) -> tuple[dict, dict]:
    firms = np.asarray(params["firms"], float)
    adopters = firms * params["share"]
    newcomers = firms * params["new"]
    one_off = newcomers * params["one_off_per_firm"]
    recurring = adopters * params["recurring_per_firm"]
    saving = adopters * params["actions_per_firm"] * params["hours_saved_per_action"] * params["tariff"] * (1.0 + np.asarray(params["overhead"], float))
    cost = one_off + recurring
    out = {"adopters": (adopters, "firm"), "newcomers": (newcomers, "firm"), "one_off": (one_off, "money"),
           "recurring": (recurring, "money"), "time_saving": (saving, "money"), "cost": (cost, "money")}
    items = [("costs are not negative", bool(np.all(one_off >= -1e-9) and np.all(recurring >= -1e-9)), "a negative one-off or recurring cost: model savings as a benefit line instead"),
             ("adopters never exceed the firms in the class", bool(np.all(adopters <= firms * (1 + 1e-9))), "more adopters than firms")]
    if params.get("turnover_per_firm") is not None:
        turnover = firms * np.asarray(params["turnover_per_firm"], float)
        with np.errstate(divide="ignore", invalid="ignore"):
            burden = np.where(turnover > 0, cost / turnover, 0.0)
        out["burden"] = (burden, "fraction")
        items.append(("cost stays below a tenth of the class's turnover in every year", bool(np.all(burden < 0.1)), "cost above 10 per cent of turnover in some year: check the inputs, and expect exit or informality the model does not capture"))
    if params.get("overhead") is not None and float(np.max(np.asarray(params["overhead"], float))) == 0.0 and float(np.max(np.abs(np.asarray(params["tariff"], float)))) > 0:
        items.append(("tariff is a loaded cost", True, "overhead is zero: the tariff must already include overheads (state it in the assumption)"))
    if options.get("overhead_note_only"):
        pass
    return out, {"items": items}


def describe() -> dict:
    return {
        "model": "compliance",
        "equations": ["adopters = firms x share; newcomers = firms x new",
                      "one_off = newcomers x one_off_per_firm; recurring = adopters x recurring_per_firm",
                      "time_saving = adopters x actions_per_firm x hours_saved_per_action x tariff x (1 + overhead)",
                      "burden = (one_off + recurring) / (firms x turnover_per_firm)"],
        "inputs": {k: v["doc"] for k, v in PARAMS.items()},
        "limits": ["Each class is represented by its average firm; the smallest firms in a class bear more than the average shows.",
                   "Costs scale with adoption; learning effects and falling software prices are not modelled unless given as inputs.",
                   "Exit, informality and price pass-through to customers are not modelled; the burden ratio flags where they become likely."],
        "validation": ["Price the obligations with firms in interviews or a short survey by size class (the SME test needs micro and small firms directly).",
                       "Compare per-firm costs with vendor price lists and with comparator assessments."],
    }


def per_firm_pv(pv_by_group, firms) -> np.ndarray:
    firms = np.asarray(firms, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(firms > 0, np.asarray(pv_by_group, float) / firms, 0.0)
