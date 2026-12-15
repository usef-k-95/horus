"""Units and price bases: the checks that stop silently wrong numbers.

A unit is written in plain words from a small vocabulary and parsed into dimensions and a scale:
"EGP million", "EGP per firm per year", "hours per invoice", "firms", "fraction a year", "per cent".
Currencies are three capital letters. Scale words: thousand, million, billion, trillion (and mn, bn).
Dimensionless words: fraction, share, ratio, rate, index, number, elasticity, multiplier, probability,
score, factor, coefficient, proportion, times. "per cent" or "%" means a value of 10 is 0.10.
Any other word is a counted thing (firm, invoice, hour, household, year), singularised, so
"EGP per firm" times "firms" is "EGP". Text after a comma or in brackets is a note, not a dimension.

Arithmetic on quantities checks dimensions: adding EGP to firms, or EGP to EGP per firm, fails with a
plain sentence instead of producing a number.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

SCALES = {"thousand": 1e3, "thousands": 1e3, "million": 1e6, "millions": 1e6, "mn": 1e6, "billion": 1e9,
          "billions": 1e9, "bn": 1e9, "trillion": 1e12}
DIMENSIONLESS = {"fraction", "share", "ratio", "rate", "index", "number", "elasticity", "multiplier", "probability",
                 "score", "factor", "coefficient", "proportion", "times", "x", "unitless", "dimensionless", "real",
                 "nominal", "flag", "switch", "points", "point", "weight"}
PERCENT_WORDS = {"percent", "per-cent", "%", "pct"}
CALENDAR = {"calendar", "calendar year", "year (calendar)", "calendar year number"}
IRREGULAR = {"people": "person", "staff": "staff", "children": "child", "businesses": "business", "series": "series",
             "analyses": "analysis", "statuses": "status", "taxes": "tax", "boxes": "box", "premises": "premises",
             "news": "news", "hours": "hour", "minutes": "minute"}


class UnitError(ValueError):
    """A unit cannot be read, or two quantities with different units were combined."""


@dataclass(frozen=True)
class Unit:
    dims: tuple = ()          # sorted ((name, exponent), ...)
    scale: float = 1.0        # multiply a value in this unit by scale to get base units
    text: str = ""

    # ---- algebra
    def _combine(self, other: "Unit", sign: int) -> dict:
        out = dict(self.dims)
        for name, exp in other.dims:
            out[name] = out.get(name, 0) + sign * exp
        return {k: v for k, v in out.items() if v != 0}

    def __mul__(self, other: "Unit") -> "Unit":
        return Unit(tuple(sorted(self._combine(other, 1).items())), self.scale * other.scale)

    def __truediv__(self, other: "Unit") -> "Unit":
        return Unit(tuple(sorted(self._combine(other, -1).items())), self.scale / other.scale)

    def power(self, n: float) -> "Unit":
        dims = []
        for name, exp in self.dims:
            new = exp * n
            if abs(new - round(new)) > 1e-9:
                raise UnitError(f"'{self.describe()}' cannot be raised to the power {n}: the result has a fractional dimension.")
            if round(new):
                dims.append((name, int(round(new))))
        return Unit(tuple(sorted(dims)), self.scale ** n)

    @property
    def dimensionless(self) -> bool:
        return not self.dims

    def same_dims(self, other: "Unit") -> bool:
        return self.dims == other.dims

    def currency(self) -> str | None:
        codes = [n for n, e in self.dims if re.fullmatch(r"[A-Z]{3}", n)]
        return codes[0] if len(codes) == 1 else None

    def money_exponent(self) -> int:
        return sum(e for n, e in self.dims if re.fullmatch(r"[A-Z]{3}", n))

    def describe(self) -> str:
        if self.text:
            return self.text
        num = [n if e == 1 else f"{n}^{e}" for n, e in self.dims if e > 0]
        den = [n if e == -1 else f"{n}^{-e}" for n, e in self.dims if e < 0]
        head = " ".join(num) or "number"
        scale = {1e3: " thousand", 1e6: " million", 1e9: " billion"}.get(self.scale, "" if self.scale == 1 else f" x{self.scale:g}")
        return head + scale + "".join(f" per {d}" for d in den)


ONE = Unit((), 1.0, "number")


def _singular(word: str) -> str:
    if word in IRREGULAR:
        return IRREGULAR[word]
    if len(word) > 3 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("sses"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _part(tokens: list[str], original: str) -> tuple[dict, float]:
    dims: dict[str, int] = {}
    scale = 1.0
    lowered = [t.lower() for t in tokens]
    for i, word in enumerate(lowered[:-1]):
        # "share of firms", "fraction of invoices": a ratio; the words after "of" describe it
        if word in DIMENSIONLESS | PERCENT_WORDS and lowered[i + 1] == "of":
            tokens = tokens[: i + 1]
            break
    for tok in tokens:
        low = tok.lower()
        if not low or low in {"a", "an", "the", "of", "in", "each", "every", "annual", "annually", "real", "terms"}:
            continue
        if re.fullmatch(r"[A-Z]{3}", tok):
            dims[tok] = dims.get(tok, 0) + 1
        elif low in SCALES:
            scale *= SCALES[low]
        elif low in PERCENT_WORDS:
            scale *= 0.01
        elif low in DIMENSIONLESS:
            continue
        elif re.fullmatch(r"[a-z][a-z\-]*", low):
            name = _singular(low)
            dims[name] = dims.get(name, 0) + 1
        elif re.fullmatch(r"\d+(\.\d+)?", low):
            raise UnitError(f"Unit '{original}' contains a number; put the number in the value, not in the unit.")
        else:
            raise UnitError(f"Unit '{original}' is not understood (the word '{tok}'). Write units such as 'EGP million', 'EGP per firm per year', 'hours per invoice', 'firms' or 'fraction'.")
    return dims, scale


def parse_unit(text: str | None) -> Unit:
    """Parse a unit written in plain words. Raises UnitError with a plain sentence when it cannot."""
    if text is None or str(text).strip() == "":
        raise UnitError("A unit is missing. Every assumption and line needs one, for example 'EGP million', 'firms' or 'fraction'.")
    original = str(text).strip()
    core = re.split(r"[,;(]", original, maxsplit=1)[0].strip()
    low = core.lower()
    if low in CALENDAR or low.startswith("calendar"):
        return Unit((), 1.0, original)
    core = re.sub(r"(?i)\bper\s*cent\b|\bpercent\b|%", " percent ", core)
    core = re.sub(r"(?i)\bpercentage points?\b", " percent ", core)
    # "a year", "each year" and "/" read as "per"
    core = re.sub(r"(?i)\b(a|an|each|every)\s+(year|month|week|day|hour|firm|household|person|invoice)\b", r"per \2", core)
    core = core.replace("/", " per ")
    pieces = re.split(r"(?i)\bper\b", core)
    num_tokens = pieces[0].split()
    dims, scale = _part(num_tokens, original)
    for den in pieces[1:]:
        d_dims, d_scale = _part(den.split(), original)
        for k, v in d_dims.items():
            dims[k] = dims.get(k, 0) - v
        scale /= d_scale
    dims = {k: v for k, v in dims.items() if v != 0}
    # The model is annual: the year is the time step, not a dimension ("EGP per firm per year" is EGP per firm,
    # a duration in years is a number). Other periods convert to a year; days are refused (calendar or working?).
    for period, per_year in (("year", 1.0), ("month", 12.0), ("quarter", 4.0), ("week", 52.0)):
        exp = dims.pop(period, 0)
        if exp:
            scale *= per_year ** (-exp)
    if "day" in dims:
        raise UnitError(f"Unit '{original}' is per day or in days: say whether calendar or working days and convert it to a yearly value.")
    if "minute" in dims:
        exp = dims.pop("minute")
        dims["hour"] = dims.get("hour", 0) + exp
        scale *= (1.0 / 60.0) ** exp
    dims = {k: v for k, v in dims.items() if v != 0}
    return Unit(tuple(sorted(dims.items())), scale, original)


def conversion_factor(src: Unit, dst: Unit) -> float:
    """Factor that converts a value in `src` into `dst`; raises UnitError when the dimensions differ."""
    if not src.same_dims(dst):
        raise UnitError(f"'{src.describe()}' cannot be converted to '{dst.describe()}': they measure different things.")
    return src.scale / dst.scale


def is_money(unit: Unit) -> bool:
    return unit.money_exponent() == 1


def is_money_flow(unit: Unit, currency: str) -> bool:
    """A yearly money flow: the currency, optionally per year, and nothing else."""
    rest = {n: e for n, e in unit.dims if n != currency}
    return dict(unit.dims).get(currency) == 1 and (not rest or rest == {"year": -1})


# ---------------------------------------------------------------------------------------------
# price bases
# ---------------------------------------------------------------------------------------------

class PriceBasisError(ValueError):
    """Money in different price bases was combined, or converted without an index."""


def price_index(base_year: int, years: list[int], rate=None, index: dict | None = None) -> dict[int, float]:
    """A price index by year with value 1.0 in `base_year`.

    Give either a constant inflation `rate` (fraction a year) or an `index` {year: level}. With an index,
    every requested year and the base year must be present: no silent extrapolation.
    """
    wanted = sorted(set(years) | {base_year})
    if index:
        idx = {int(k): float(v) for k, v in index.items()}
        missing = [y for y in wanted if y not in idx]
        if missing:
            raise PriceBasisError(f"The price index has no value for {', '.join(map(str, missing))}; extend it rather than extrapolate.")
        if any(v <= 0 for v in idx.values()):
            raise PriceBasisError("Price index levels must be positive.")
        base = idx[base_year]
        return {y: idx[y] / base for y in wanted}
    if rate is None:
        raise PriceBasisError("Converting between price bases needs an inflation rate or a price index; none was given.")
    return {y: (1.0 + float(rate)) ** (y - base_year) for y in wanted}


def to_real(values, years: list[int], index: dict[int, float]):
    """Nominal (current-price) values for `years` into constant prices of the index base year."""
    return [v / index[y] for v, y in zip(values, years)]


def to_nominal(values, years: list[int], index: dict[int, float]):
    return [v * index[y] for v, y in zip(values, years)]


def rebase(value: float, from_year: int, to_year: int, index: dict[int, float]) -> float:
    """A real value in `from_year` prices restated in `to_year` prices."""
    return value * index[to_year] / index[from_year]
