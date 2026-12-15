"""Five Case Model helpers: optimism bias and the appraisal summary table (HM Treasury).

Optimism bias, per the Green Book supplementary guidance on optimism bias (HM Treasury; based on
Mott MacDonald 2002) and the Green Book (2026), which requires an explicit adjustment: start from the
upper bound for the project type, reduce it by the extent the contributory factors have been
managed (a mitigation factor from 0 to 1, evidenced and independently checked), and apply it to the
cost estimate. A public body's own evidence of past forecast error comes first; the generic table
below is the fallback. Bounds are fractions: 0.24 is 24 per cent.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .cba import CBAResult

OPTIMISM_BIAS = {
    #  type: {measure: (upper, lower)}
    "standard_building": {"capital_expenditure": (0.24, 0.02), "works_duration": (0.04, 0.01)},
    "non_standard_building": {"capital_expenditure": (0.51, 0.04), "works_duration": (0.39, 0.02)},
    "standard_civil_engineering": {"capital_expenditure": (0.44, 0.03), "works_duration": (0.20, 0.01)},
    "non_standard_civil_engineering": {"capital_expenditure": (0.66, 0.06), "works_duration": (0.25, 0.03)},
    "equipment_development": {"capital_expenditure": (2.00, 0.10), "works_duration": (0.54, 0.10)},
    "outsourcing": {"operating_expenditure": (0.41, 0.0)},
}
OPTIMISM_BIAS_UPPER = {k: v.get("capital_expenditure", v.get("operating_expenditure"))[0] for k, v in OPTIMISM_BIAS.items()}
SOURCE = "HM Treasury, Green Book supplementary guidance: optimism bias (Table 1, upper and lower bounds), applied as the Green Book (2026) requires"


def optimism_bias(project_type: str, mitigation: float = 0.0, measure: str | None = None) -> dict:
    """The uplift for a project type after mitigation: upper bound x (1 - mitigation)."""
    if project_type not in OPTIMISM_BIAS:
        raise ValueError(f"unknown project type '{project_type}'; known: {', '.join(OPTIMISM_BIAS)}")
    if not 0 <= mitigation <= 1:
        raise ValueError("the mitigation factor must be between 0 and 1")
    table = OPTIMISM_BIAS[project_type]
    measure = measure or ("operating_expenditure" if project_type == "outsourcing" else "capital_expenditure")
    if measure not in table:
        raise ValueError(f"'{project_type}' has no bound for {measure}; it has {', '.join(table)}")
    upper, lower = table[measure]
    uplift = upper * (1.0 - mitigation)
    warnings = []
    if uplift < lower:
        warnings.append(f"The mitigated uplift {uplift:.0%} is below the lower bound {lower:.0%}: that needs clear, independently verified evidence.")
    return {"project_type": project_type, "measure": measure, "upper": upper, "lower": lower, "mitigation": mitigation, "uplift": uplift, "warnings": warnings, "source": SOURCE}


def apply_optimism_bias(cost: float, uplift: float) -> float:
    return cost * (1 + uplift)


@dataclass
class OptionAppraisal:
    option: str
    cba: CBAResult
    unmonetised_benefits: list[str] = field(default_factory=list)
    unmonetised_costs: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    affordability_note: str = ""


def appraisal_summary_table(options: list[OptionAppraisal]) -> list[dict]:
    rows = []
    for o in options:
        rows.append({"option": o.option, "pv_costs": round(o.cba.pv_costs, 1), "pv_benefits": round(o.cba.pv_benefits, 1), "npsv": round(o.cba.npv, 1),
                     "bcr": None if o.cba.bcr is None else round(o.cba.bcr, 2), "unmonetised_benefits": "; ".join(o.unmonetised_benefits),
                     "unmonetised_costs": "; ".join(o.unmonetised_costs), "key_risks": "; ".join(o.risks), "affordability": o.affordability_note})
    ranked = sorted((r for r in rows if r["npsv"] is not None), key=lambda r: -r["npsv"])
    for i, r in enumerate(ranked, 1):
        r["rank_by_npsv"] = i
    return rows
