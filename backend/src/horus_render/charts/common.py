"""What every exhibit type shares: reading the spec, order, highlight, the frame, the legend, the value axis."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from . import text as T
from .canvas import Canvas
from .numfmt import NumberFormat
from .scales import Linear, nice_ticks


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + self.w / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.h / 2.0

    def inset(self, left: float = 0.0, top: float = 0.0, right: float = 0.0, bottom: float = 0.0) -> "Box":
        return Box(self.x + left, self.y + top, max(1.0, self.w - left - right), max(1.0, self.h - top - bottom))


# ---------------------------------------------------------------- reading the spec

def as_number(value) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    return None


def categories(spec: dict) -> list[str]:
    return [str(c) for c in (spec.get("categories") or [])]


def series(spec: dict) -> list[dict]:
    """Series as {name, values (floats or None), raw (the spec's own dict)}."""
    out = []
    for item in spec.get("series") or []:
        if not isinstance(item, dict):
            continue
        out.append({"name": str(item.get("name", "")), "values": [as_number(v) for v in (item.get("values") or [])], "raw": item})
    return out


def names(value) -> list[str]:
    if value is None or value is False:
        return []
    if isinstance(value, dict):  # {"category": X, "series": Y}: every name the object points at
        return [n for key in ("category", "categories", "series") for n in names(value.get(key))]
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    return [str(value)]


def highlights(spec: dict, cats: list[str], sers: list[str]) -> tuple[set[str], set[str]]:
    """The categories and the series the spec marks in gold."""
    raw = spec.get("highlight")
    if isinstance(raw, dict):
        return set(names(raw.get("category") or raw.get("categories"))) & set(cats), set(names(raw.get("series"))) & set(sers)
    wanted = names(raw)
    hs = {w for w in wanted if w in sers} if len(sers) > 1 else set()
    hc = {w for w in wanted if w in cats and w not in hs}
    if len(sers) == 1:
        hs = set()
    return hc, hs


def marks(spec: dict) -> dict[str, str]:
    """Footnote marks: label -> the mark printed after it. `marks` maps a label to a note number."""
    raw = spec.get("marks")
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items() if v not in (None, "")}


def notes(spec: dict) -> list[str]:
    raw = spec.get("notes")
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(n) for n in raw if str(n).strip()]
    return [str(raw)]


# ---------------------------------------------------------------- order

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec",
           "يناير", "فبراير", "مارس", "أبريل", "مايو",
           "يونيو", "يوليو", "أغسطس", "سبتمبر",
           "أكتوبر", "نوفمبر", "ديسمبر")
_TIME_WORDS = ("year", "yr", "fy", "month", "week", "quarter", "day", "السنة", "سنة", "العام", "عام",
               "الشهر", "شهر", "الأسبوع", "أسبوع", "الربع", "ربع")
_SCALES = (
    ("micro", "small", "medium", "large"), ("small", "medium", "large"), ("low", "medium", "high"), ("low", "high"),
    ("short", "medium", "long"), ("before", "after"), ("today", "target"),
    ("متناهية الصغر", "صغيرة", "متوسطة", "كبيرة"),
    ("صغيرة", "متوسطة", "كبيرة"),
    ("منخفض", "متوسط", "مرتفع"), ("قبل", "بعد"),
)
_OTHER = ("other", "others", "rest", "أخرى", "غير ذلك", "الباقي")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_ABJAD = "أبجدهوزحطي"


def _first_number(label: str) -> float | None:
    match = re.search(r"\d+(?:[.,]\d+)?", label.translate(_ARABIC_DIGITS))
    if not match:
        return None
    try:
        return float(match.group(0).replace(",", ""))
    except ValueError:
        return None


def is_time(labels: list[str]) -> bool:
    """True when the categories are points in time (years, quarters, months, dates, 'Year 3')."""
    if len(labels) < 2:
        return False
    hits = 0
    for raw in labels:
        label = raw.translate(_ARABIC_DIGITS).strip().lower()
        if re.fullmatch(r"(fy\s?)?(19|20)\d\d([/\-–](\d\d|\d\d\d\d))?", label):
            hits += 1
        elif re.fullmatch(r"(q|h)[1-4]([\s'\-/]*((19|20)?\d\d))?", label) or re.fullmatch(r"((19|20)\d\d)[\s\-/]*(q|h)[1-4]", label):
            hits += 1
        elif re.fullmatch(r"(19|20)\d\d-\d\d(-\d\d)?", label):
            hits += 1
        elif any(label.startswith(m) for m in _MONTHS) and len(label) <= 16:
            hits += 1
        elif any(w in label.split() or label.startswith(w) for w in _TIME_WORDS) and _first_number(label) is not None and len(label) <= 18:
            hits += 1
    return hits == len(labels)


def is_ordered(labels: list[str]) -> bool:
    """True when the given order of the categories means something, so sorting by value would break it."""
    if len(labels) < 2:
        return True
    if is_time(labels):
        return True
    lowered = [l.strip().lower() for l in labels]
    core = [l for l in lowered if l not in _OTHER]
    numbers = [_first_number(l) for l in core]
    if core and all(n is not None for n in numbers):
        if all(b > a for a, b in zip(numbers, numbers[1:])) or all(b < a for a, b in zip(numbers, numbers[1:])):
            return True
    for scale in _SCALES:
        positions = []
        for label in core:
            found = [i for i, word in enumerate(scale) if word in label]
            if not found:
                positions = None
                break
            positions.append(max(found, key=lambda i: len(scale[i])))
        if positions and len(positions) >= 2 and positions == sorted(positions) and len(set(positions)) == len(positions):
            return True
    # enumerations: "Option A, Option B, Option C", "البديل أ، البديل ب"
    tails = []
    for label in core:
        words = re.split(r"[\s:()\-–]+", label.strip(" .:"))
        single = [w for w in words if len(w) == 1 and (w.isalpha())]
        tails.append(single[0] if len(single) == 1 else None)
    if all(tails) and len(tails) >= 2:
        if all(t in _ABJAD for t in tails):
            order = [_ABJAD.index(t) for t in tails]
        else:
            order = [ord(t) for t in tails]
        if all(b > a for a, b in zip(order, order[1:])):
            return True
    return False


def sort_order(spec: dict, cats: list[str], totals: list[float], default: str = "auto") -> list[int]:
    """Indices of the categories in drawing order. 'auto' sorts by value, largest first, unless the given order means something."""
    mode = str(spec.get("sort", default) or default).lower()
    idx = list(range(len(cats)))
    if mode in ("none", "given", "false"):
        return idx
    if mode == "auto":
        if is_ordered(cats):
            return idx
        mode = "desc"
    if mode not in ("desc", "asc"):
        return idx
    tail = [i for i in idx if cats[i].strip().lower() in _OTHER]
    head = [i for i in idx if i not in tail]
    head.sort(key=lambda i: totals[i] if totals[i] is not None else float("-inf"), reverse=(mode == "desc"))
    return head + tail


# ---------------------------------------------------------------- frame: header, footer

def frame(cv: Canvas, spec: dict, header: bool) -> Box:
    """Draws the heading, unit, source and notes when `header` is set and returns the box left for the exhibit."""
    box = Box(0.0, 0.0, cv.w, cv.h)
    cv.label = str(spec.get("title") or spec.get("type") or "")
    if not header:
        return box.inset(top=cv.u(2), bottom=cv.u(2))
    th = cv.theme
    x = box.right if cv.rtl else box.x
    y = 0.0
    title = str(spec.get("title") or "").strip()
    if title:
        size = cv.size("title")
        lines = cv.wrap(cv.display(title), box.w, size, 600, "display", max_lines=2)
        lh = size * (1.4 if cv.rtl else 1.2)
        for i, line in enumerate(lines):
            cv.text(x, y + i * lh + size / 2.0, line, size=size, weight=600, family="display", fill=th.title, align=cv.start, valign="middle", layer="notes")
        y += lh * (len(lines) - 1) + size + cv.u(8)
    unit = str(spec.get("unit") or "").strip()
    if unit:
        size = cv.size("unit")
        cv.text(x, y + size / 2.0, cv.display(unit), size=size, weight=400 if not T.has_rtl(unit) else 500, family="sans", fill=th.label,
                align=cv.start, valign="middle", layer="notes")
        y += size + cv.u(6)
    if y:
        y += cv.u(14)
    # footer
    size = cv.size("source")
    lh = size * (1.5 if cv.rtl else 1.35)
    foot: list[tuple[str, str | None]] = []
    for i, note in enumerate(notes(spec)):
        foot.append((cv.display(note), str(i + 1)))
    source = str(spec.get("source") or "").strip()
    if source:
        prefix = cv.word("source")
        shown = source if source.lower().startswith(prefix.lower()) or source.startswith("المصدر") else f"{prefix}: {source}"
        foot.append((cv.display(shown), None))
    bottom = cv.h
    if foot:
        rows = []
        for value, mark in foot:
            indent = cv.measure("0", size, 400, "mono") + cv.u(8) if mark else 0.0
            for j, line in enumerate(cv.wrap(value, box.w - indent, size, 400, "sans", max_lines=2)):
                rows.append((line, mark if j == 0 else None, indent))
        top = cv.h - lh * len(rows) - cv.u(4)
        cv.line(box.x, top - cv.u(8), box.right, top - cv.u(8), th.rule, layer="notes")
        for k, (line, mark, indent) in enumerate(rows):
            yy = top + k * lh + lh / 2.0
            if mark:
                cv.text(x, yy, mark, size=size * 0.9, weight=500, family="mono", fill=th.label, align=cv.start, valign="middle", layer="notes")
            tx = x - indent if cv.rtl else x + indent
            cv.text(tx, yy, line, size=size, weight=400, fill=th.muted if mark is None else th.label, align=cv.start, valign="middle", layer="notes")
        bottom = top - cv.u(8) - cv.u(14)
    return Box(box.x, y, box.w, max(40.0, bottom - y))


# ---------------------------------------------------------------- legend

def legend_height(cv: Canvas, items: list[dict], width: float) -> float:
    if not items:
        return 0.0
    return _legend(cv, items, 0.0, 0.0, width, draw=False)


def draw_legend(cv: Canvas, items: list[dict], x: float, y: float, width: float) -> float:
    """A row of keys, starting from the reading side. Each item: {label, color, kind: 'box'|'line'|'dot'|'ring'|'band'}. Returns the height used."""
    if not items:
        return 0.0
    return _legend(cv, items, x, y, width, draw=True)


def _legend(cv: Canvas, items: list[dict], x: float, y: float, width: float, draw: bool) -> float:
    size = cv.size("legend")
    key, gap, between = cv.u(14), cv.u(9), cv.u(28)
    row_h = size * 1.55
    rows: list[list[tuple[dict, float]]] = [[]]
    used = 0.0
    for item in items:
        kw = cv.u(26) if item.get("kind") in ("line", "dash") else key
        w = kw + gap + cv.measure(cv.display(item["label"]), size, 500)
        if rows[-1] and used + between + w > width:
            rows.append([])
            used = 0.0
        used += (between if rows[-1] else 0.0) + w
        rows[-1].append((item, w))
    if draw:
        th = cv.theme
        for r, row in enumerate(rows):
            cy = y + r * row_h + row_h / 2.0
            cursor = x + width if cv.rtl else x
            for item, w in row:
                kind = item.get("kind", "box")
                kw = cv.u(26) if kind in ("line", "dash") else key
                k0 = cursor - kw if cv.rtl else cursor
                color = item.get("color", th.context)
                if kind == "line":
                    cv.line(k0, cy, k0 + kw, cy, color, sw=cv.u(item.get("sw", 2.5)), layer="labels", cap="round")
                elif kind == "dash":
                    cv.line(k0, cy, k0 + kw, cy, color, sw=cv.u(2), layer="labels", dash=f"{cv.u(5)} {cv.u(4)}")
                elif kind == "dot":
                    cv.circle(k0 + kw / 2.0, cy, kw * 0.42, color, layer="labels")
                elif kind == "ring":
                    cv.circle(k0 + kw / 2.0, cy, kw * 0.36, cv.surface, layer="labels", stroke=color, sw=cv.u(2))
                elif kind == "band":
                    cv.rect(k0, cy - key / 2.0, kw, key, color, layer="labels", opacity=item.get("opacity", 0.3))
                elif kind == "diamond":
                    cv.diamond(k0 + kw / 2.0, cy, kw * 0.5, color, layer="labels")
                else:
                    cv.rect(k0, cy - key / 2.0, kw, key, color, layer="labels")
                tx = (k0 - gap) if cv.rtl else (k0 + kw + gap)
                cv.text(tx, cy, cv.display(item["label"]), size=size, weight=500, fill=th.label, align=cv.start, valign="middle")
                cursor = cursor - (w + between) if cv.rtl else cursor + (w + between)
    return row_h * len(rows) + cv.u(6)


# ---------------------------------------------------------------- value axis

@dataclass
class Axis:
    scale: Linear
    ticks: list[float]
    step: float
    low: float
    high: float


def value_axis(low: float, high: float, r0: float, r1: float, *, zero: bool = True, target: int = 5, pad: float = 0.0, nice: bool = True) -> Axis:
    """A linear axis from data [low, high] to pixels [r0, r1]. `zero` forces zero into the domain; `pad` adds headroom as a fraction of the span."""
    if zero:
        low, high = min(low, 0.0), max(high, 0.0)
    if high == low:
        high = low + (abs(low) or 1.0)
    span = high - low
    lo = low - (span * pad if low < 0 or not zero else 0.0)
    hi = high + (span * pad if high > 0 or not zero else 0.0)
    ticks, step = nice_ticks(lo, hi, target)
    if nice:
        lo, hi = ticks[0], ticks[-1]
    else:
        ticks = [t for t in ticks if lo - 1e-9 <= t <= hi + 1e-9]
    return Axis(Linear(lo, hi, r0, r1), ticks, step, lo, hi)


def tick_label_width(cv: Canvas, axis: Axis, fmt: NumberFormat) -> float:
    size = cv.size("tick")
    return max((cv.measure(fmt.tick(t, axis.step), size, 400, "mono") for t in axis.ticks), default=0.0)


def fit_size(cv: Canvas, texts: list[str], width: float, size: float, weight: int = 500, family: str = "sans") -> float | None:
    """The largest size from `size` down to the floor at which every text fits `width`; None if none does."""
    current = size
    while current >= cv.floor - 0.01:
        if all(cv.measure(t, current, weight, family) <= width for t in texts):
            return current
        current -= 1.0
    return None
