"""Numbers as a minister reads them.

At most three significant figures, thousands separated, one count of decimals for the whole
exhibit, a real minus sign, millions and billions written as words of the language, and the
currency left to the unit line. Western digits are the default in Arabic too (the brand rule);
`numerals="arab"` switches to Arabic-Indic digits with their own separators and percent sign.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal

MINUS = "−"
NBSP = " "
EN_DASH = "–"
_ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
_SCALES = ((1e12, "tn"), (1e9, "bn"), (1e6, "m"), (1e3, "k"))
_WORDS = {
    "en": {"k": "k", "m": "m", "bn": "bn", "tn": "tn"},
    "ar": {"k": "ألف", "m": "مليون", "bn": "مليار", "tn": "تريليون"},
}
KINDS = ("auto", "number", "compact", "percent", "share", "multiple")


def _finite(values) -> list[float]:
    out = []
    for v in values:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        if math.isfinite(v):
            out.append(float(v))
    return out


def _round(value: float, decimals: int) -> Decimal:
    quantum = Decimal(1).scaleb(-decimals)
    return Decimal(repr(float(value))).quantize(quantum, rounding=ROUND_HALF_UP)


def _sig(value: float, figures: int) -> float:
    if value == 0:
        return 0.0
    digits = figures - int(math.floor(math.log10(abs(value)))) - 1
    return float(_round(value, digits)) if digits >= 0 else float(Decimal(repr(float(value))).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def _is_whole(values, tol: float = 1e-9) -> bool:
    return all(abs(v - round(v)) <= tol * max(1.0, abs(v)) for v in values)


def auto_decimals(values) -> int:
    """One count of decimals for a set of values: enough for about three significant figures on the largest."""
    vals = _finite(values)
    if not vals:
        return 0
    top = max(abs(v) for v in vals)
    if top >= 100 or _is_whole(vals):
        return 0
    if top >= 10:
        return 1
    if top >= 1:
        return 1 if all(abs(v * 10 - round(v * 10)) < 1e-6 for v in vals) or top >= 3 else 2
    return 2 if top >= 0.1 else 3


@dataclass(frozen=True)
class NumberFormat:
    """Formats every value of one exhibit the same way. Call it with a number; `sign=True` adds a plus."""

    lang: str = "en"
    numerals: str = "latn"
    kind: str = "number"  # number | percent | multiple
    decimals: int = 0
    factor: float = 1.0  # the value is multiplied by this before printing (0.000001 for millions, 100 for shares)
    word: str = ""  # k, m, bn or tn when the factor compacts
    prefix: str = ""
    suffix: str = ""
    figures: int | None = 3  # cap on significant figures for whole numbers of four digits or more
    spread: bool = False  # the largest value is 100 or more while the format shows no decimals

    def _digits(self, text: str) -> str:
        if self.numerals != "arab":
            return text
        return text.replace(",", "٬").replace(".", "٫").translate(_ARABIC_DIGITS)

    def number(self, value: float, decimals: int | None = None) -> str:
        """The bare number: rounded, grouped, localised, no sign and no unit."""
        d = self.decimals if decimals is None else decimals
        v = round(abs(float(value) * self.factor), 9)
        if decimals is None and self.figures and d == 0 and 0 < v < 9.95 and self.spread and abs(v - round(v)) > 0.04:
            d = 1  # a value far below the largest keeps one decimal, or rounding would distort it
        if self.figures and d == 0 and v >= 10 ** self.figures:
            v = _sig(v, self.figures)
        q = _round(v, d)
        return self._digits(f"{q:,.{d}f}")

    def __call__(self, value, sign: bool = False, decimals: int | None = None) -> str:
        if value is None or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return "–"
        body = self.number(value, decimals)
        scaled = float(value) * self.factor
        is_zero = not any(ch not in "0٠.,٫٬" for ch in body)
        mark = ""
        if scaled < 0 and not is_zero:
            mark = MINUS
        elif sign and scaled > 0 and not is_zero:
            mark = "+"
        if self.kind == "percent":
            body += "٪" if self.numerals == "arab" else "%"
        elif self.kind == "multiple":
            body += "×"
        if self.word:
            word = _WORDS["ar" if self.lang == "ar" else "en"][self.word]
            body += (NBSP + word) if self.lang == "ar" else word
        return f"{mark}{self.prefix}{body}{self.suffix}"

    def tick(self, value: float, step: float) -> str:
        """An axis label: as many decimals as the step between ticks needs, no more."""
        scaled_step = abs(step * self.factor)
        d = 0
        while d < 4 and abs(scaled_step * 10 ** d - round(scaled_step * 10 ** d)) > 1e-6:
            d += 1
        return replace(self, figures=None)(value, decimals=d)

    def span(self, low: float, high: float) -> str:
        """A range, low to high, with an en dash."""
        return f"{self(low)}{EN_DASH}{self(high)}"

    def with_decimals(self, decimals: int) -> "NumberFormat":
        return replace(self, decimals=decimals)


def make_format(values, spec: dict | None = None, lang: str = "en", numerals: str = "latn", default_kind: str = "auto") -> NumberFormat:
    """The format for one exhibit, from its `value_format` (a kind or an object) and `decimals` keys and its data."""
    spec = spec or {}
    raw = spec.get("value_format", default_kind)
    opts = dict(raw) if isinstance(raw, dict) else {"kind": raw or default_kind}
    kind = str(opts.get("kind", default_kind) or default_kind)
    if kind not in KINDS:
        kind = "auto"
    numerals = numerals if (numerals == "arab" and lang == "ar") else "latn"
    vals = _finite(values)
    top = max((abs(v) for v in vals), default=0.0)
    factor, word, out_kind = 1.0, "", "number"
    if kind == "share":
        factor, out_kind = 100.0, "percent"
    elif kind == "percent":
        out_kind = "percent"
    elif kind == "multiple":
        out_kind = "multiple"
    elif kind == "compact" or (kind == "auto" and top >= 1e6):
        floor = 1e3 if kind == "compact" else 1e6
        for size, name in _SCALES:
            if top >= size and size >= floor and (size > 1e3 or top >= 1e4):
                factor, word = 1.0 / size, name
                break
    if "scale" in opts and isinstance(opts["scale"], (int, float)) and opts["scale"]:
        factor, word = float(opts["scale"]), ""
    scaled = [round(v * factor, 9) for v in vals]
    explicit = opts.get("decimals", spec.get("decimals"))
    if isinstance(explicit, int) and not isinstance(explicit, bool) and 0 <= explicit <= 4:
        decimals, figures = explicit, None
    else:
        decimals = auto_decimals(scaled)
        if out_kind == "percent":
            decimals = 0 if max((abs(x) for x in scaled), default=0) >= 20 else min(decimals, 1)
        if word:
            decimals = min(max(decimals, 0 if max((abs(s) for s in scaled), default=0) >= 100 else 1), 2)
            if _is_whole(scaled):
                decimals = 0
            smallest = min((abs(x) for x in scaled if x), default=0.0)
            while 0 < smallest and decimals < 3 and round(smallest, decimals) == 0:
                decimals += 1  # a small value beside a large one must not print as zero
        figures = None if opts.get("exact") or spec.get("exact") else 3
    spread = figures is not None and decimals == 0 and out_kind == "number" and max((abs(x) for x in scaled), default=0) >= 100 and not _is_whole(scaled)
    return NumberFormat(
        lang="ar" if lang == "ar" else "en",
        numerals=numerals,
        kind=out_kind,
        decimals=decimals,
        factor=factor,
        word=word,
        prefix=str(opts.get("prefix", "") or ""),
        suffix=str(opts.get("suffix", "") or ""),
        figures=figures,
        spread=spread,
    )


_NUMBER_TOKEN = re.compile(r"(?<![A-Za-z])[0-9][0-9.,]*%?(?![A-Za-z])")


def localize_digits(text: str, numerals: str) -> str:
    """Free text with its digits in the engagement's numeral system. Codes that carry Latin letters (EVD-0142, G20) are left alone."""
    if numerals != "arab" or not text:
        return text

    def swap(match: re.Match) -> str:
        token = match.group(0)
        start, end = match.span()
        before = text[max(0, start - 12) : start]
        if re.search(r"[A-Za-z][A-Za-z0-9]*[-_/.]?$", before):
            return token
        body = token.rstrip(".,")
        tail = token[len(body) :]
        body = body.replace("%", "٪")
        body = re.sub(r"(?<=\d),(?=\d)", "٬", body)
        body = re.sub(r"(?<=\d)\.(?=\d)", "٫", body)
        return body.translate(_ARABIC_DIGITS) + tail

    return _NUMBER_TOKEN.sub(swap, text)
