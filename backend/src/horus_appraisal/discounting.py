"""Discount-rate schedules, discount factors and annuities.

Rates are real, applied as forward rates year by year: the factor for year t is the factor for year
t-1 divided by (1 + r(t)), and year 0 (the present value year) is not discounted. That is the
convention of HM Treasury's Green Book and its October 2026 supplementary guidance on discounting
(a declining long-term rate is a forward-rate profile, not a spot rate).

Each named schedule carries its source and status, so an output always says which convention was
used and whether it is current. Engagements outside the jurisdictions named here state their own
rate as an assumption with its basis; Egypt has no published official social discount rate (as
checked on 13 December 2026), so the rate is an engagement assumption agreed with the client.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Sequence

import numpy as np


@dataclass(frozen=True)
class Schedule:
    name: str
    steps: tuple                # ((first_year, rate), ...) with first_year ascending from 1
    source: str
    status: str = "current"     # current | superseded | revoked
    max_year: int | None = None  # beyond this the convention says discounting is not meaningful
    note: str = ""

    def rate(self, year: int) -> float:
        current = self.steps[0][1]
        for first, rate in self.steps:
            if year >= first:
                current = rate
        return current

    def describe(self) -> dict:
        return {"name": self.name, "steps": [{"from_year": a, "rate": r} for a, r in self.steps], "source": self.source,
                "status": self.status, "max_year": self.max_year, "note": self.note}


SCHEDULES: dict[str, Schedule] = {
    "green_book_2026": Schedule("green_book_2026", ((1, 0.03), (31, 0.025), (76, 0.0225)),
                                "HM Treasury, The Green Book (2026, updated October 2026) and Green Book supplementary guidance: discounting (October 2026)",
                                max_year=125, note="Health effects are not discounted at a lower rate any more: uprate future real health values by 2 per cent a year and use this schedule."),
    "green_book_2022": Schedule("green_book_2022", ((1, 0.035), (31, 0.03), (76, 0.025), (126, 0.02), (201, 0.015), (301, 0.01)),
                                "HM Treasury, The Green Book (2022)", status="superseded",
                                note="Superseded by the October 2026 schedule; use only to reproduce an earlier appraisal."),
    "green_book_health_2022": Schedule("green_book_health_2022", ((1, 0.015), (31, 0.0128571), (76, 0.0107143)),
                                       "HM Treasury, The Green Book (2022), health discount rate", status="superseded",
                                       note="Withdrawn in October 2026; replaced by uprating health values by 2 per cent a year."),
    "omb_a4_2003_7pct": Schedule("omb_a4_2003_7pct", ((1, 0.07),), "US OMB Circular A-4 (17 September 2003), reinstated in February 2025",
                                 note="A-4 (2003) asks for net benefits at both 3 and 7 per cent; run both."),
    "omb_a4_2003_3pct": Schedule("omb_a4_2003_3pct", ((1, 0.03),), "US OMB Circular A-4 (17 September 2003), reinstated in February 2025",
                                 note="A-4 (2003) asks for net benefits at both 3 and 7 per cent; run both."),
    "omb_a4_2023": Schedule("omb_a4_2023", ((1, 0.02),), "US OMB Circular A-4 (9 November 2023)", status="revoked",
                            note="Revoked by OMB memorandum M-25-15 (12 February 2025) under Executive Order 14192; use only to reproduce an earlier analysis."),
    "eu_br_toolbox_2025": Schedule("eu_br_toolbox_2025", ((1, 0.03),), "European Commission, Better regulation toolbox (December 2025 edition), Tool #64",
                                   note="3 per cent real social discount rate for EU policy analysis."),
    "dg_regio_cohesion_2014": Schedule("dg_regio_cohesion_2014", ((1, 0.05),), "European Commission DG REGIO, Guide to Cost-Benefit Analysis of Investment Projects (2014)", status="superseded",
                                       note="5 per cent for major projects in Cohesion countries in 2014 to 2020; the 2021 Vademecum takes 3 per cent as the reference."),
}
ALIASES = {"green_book": "green_book_2026", "eu": "eu_br_toolbox_2025", "omb_2003_7pct": "omb_a4_2003_7pct",
           "omb_2003_3pct": "omb_a4_2003_3pct"}


def flat_schedule(rate: float, source: str = "engagement assumption") -> Schedule:
    return Schedule(f"flat_{rate:g}", ((1, float(rate)),), source)


def stepped_schedule(steps: Sequence[dict | tuple], source: str = "engagement assumption") -> Schedule:
    pairs = []
    for s in steps:
        first, rate = (s["from_year"], s["rate"]) if isinstance(s, dict) else s
        pairs.append((int(first), float(rate)))
    pairs.sort()
    if not pairs or pairs[0][0] != 1:
        raise ValueError("A stepped schedule must start at year 1 (the first discounted year).")
    return Schedule("stepped", tuple(pairs), source)


def resolve(schedule) -> tuple[Schedule, list[str]]:
    """A Schedule from a name, a rate or a Schedule, with any warnings about its status."""
    warnings: list[str] = []
    if isinstance(schedule, Schedule):
        return schedule, warnings
    if isinstance(schedule, (int, float)) and not isinstance(schedule, bool):
        return flat_schedule(float(schedule)), warnings
    if isinstance(schedule, str):
        name = ALIASES.get(schedule, schedule)
        if name != schedule:
            warnings.append(f"Discount schedule '{schedule}' resolves to '{name}'.")
        if name not in SCHEDULES:
            raise ValueError(f"Unknown discount schedule '{schedule}'. Known: {', '.join(sorted(SCHEDULES))}; or give a rate.")
        sch = SCHEDULES[name]
        if sch.status != "current":
            warnings.append(f"Discount schedule '{name}' is {sch.status}: {sch.note}")
        return sch, warnings
    if callable(schedule):  # legacy: a function year -> rate, tabulated for years 1 to 300
        steps, last = [], None
        for y in range(1, 301):
            r = float(schedule(y))
            if r != last:
                steps.append((y, r))
                last = r
        return Schedule("custom_function", tuple(steps), "custom function of the year"), warnings
    raise ValueError(f"Cannot read discount schedule {schedule!r}.")


def factors(years: int, schedule="green_book_2026", rate_override: Callable[[int], float] | None = None) -> np.ndarray:
    """Discount factors for years 0..years-1 (year 0 undiscounted), forward rates."""
    if callable(schedule) and not isinstance(schedule, Schedule):
        fn = schedule
    else:
        sch, _ = resolve(schedule)
        fn = sch.rate
    fn = rate_override or fn
    out = np.empty(years)
    acc = 1.0
    for t in range(years):
        if t > 0:
            r = fn(t)
            if r <= -1:
                raise ValueError("A discount rate of -100 per cent or less is not meaningful.")
            acc /= 1.0 + r
        out[t] = acc
    return out


def factors_from_rates(rates) -> np.ndarray:
    """Discount factors from a rate array of shape (R, 1) or (R, T) or a scalar, for many runs at once.

    rates[..., t] is the rate applied between year t-1 and t; the rate for year 0 is ignored.
    Returns an array (R, T) given the number of years from the last axis.
    """
    r = np.asarray(rates, dtype=float)
    if r.ndim == 1:
        r = r[None, :]
    growth = np.cumprod(1.0 + r[:, 1:], axis=1)
    return np.concatenate([np.ones((r.shape[0], 1)), 1.0 / growth], axis=1)


def annuity_factor(years: int, schedule="green_book_2026") -> float:
    """Sum of discount factors over the years flows occur (years 0..years-1)."""
    return float(factors(years, schedule).sum())


def equivalent_annual_value(pv: float, years: int, schedule="green_book_2026") -> float:
    """The constant yearly amount over the same years with the same present value."""
    return pv / annuity_factor(years, schedule)
