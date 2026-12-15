"""The drawing surface every exhibit shares: layers, shapes, text with the right direction, the
header and footer, the legend.

Coordinates are CSS px in the box the exhibit fills. Everything is placed with physical sides
(`left`, `right`): a chart mirrors itself for Arabic by computing mirrored positions, never by
flipping the canvas, so a number or a Latin acronym keeps its own reading order wherever it lands.
"""

from __future__ import annotations

import hashlib
import json
from xml.sax.saxutils import escape

from . import text as T
from .numfmt import localize_digits
from .theme import Theme

LAYERS = ("back", "grid", "areas", "marks", "lines", "points", "labels", "notes", "top")
_WORDS = {
    "en": {"source": "Source", "note": "Note", "notes": "Notes", "total": "Total", "base": "Base case", "median": "Median",
           "mean": "Mean", "other": "Other", "today": "Today", "low": "Low", "high": "High", "decision": "Decision point",
           "milestone": "Milestone", "to": "to", "change": "Change", "milestones": "Milestones", "bubble": "Bubble size", "probability": "probability of a positive result", "illustrative": "Illustrative"},
    "ar": {"source": "المصدر", "note": "ملاحظة", "notes": "ملاحظات",
           "total": "الإجمالي", "base": "الحالة الأساسية",
           "median": "الوسيط", "mean": "المتوسط", "other": "أخرى",
           "today": "اليوم", "low": "منخفض", "high": "مرتفع",
           "decision": "نقطة قرار", "milestone": "محطة رئيسية",
           "probability": "احتمال تحقيق نتيجة موجبة",
           "illustrative": "توضيحي", "to": "إلى", "change": "التغيّر", "milestones": "المحطات الرئيسية", "bubble": "حجم الدائرة"},
}


def num(value: float) -> str:
    """A coordinate: two decimals at most, no trailing zeros, never '-0'."""
    text = f"{float(value):.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def auto_scale(width: float, height: float) -> float:
    factor = ((width / 1100.0) * (height / 560.0)) ** 0.2
    return max(0.85, min(1.12, factor))


class Canvas:
    def __init__(self, width: float, height: float, theme: Theme, lang: str = "ar", numerals: str = "latn", *,
                 scale: float | None = None, surface: str = "page", spec: dict | None = None):
        self.w, self.h = float(width), float(height)
        self.theme = theme
        self.lang = "ar" if lang == "ar" else "en"
        self.rtl = self.lang == "ar"
        self.numerals = numerals if (numerals == "arab" and self.rtl) else "latn"
        self.auto = scale is None
        self.scale = auto_scale(self.w, self.h) if scale is None else float(scale)
        self.floor = float(theme.sizes["floor"]) * (1.0 if self.auto else min(1.0, self.scale))
        self.surface = theme.panel if surface == "panel" else theme.surface
        self.layers: dict[str, list[str]] = {name: [] for name in LAYERS}
        self.defs: list[str] = []
        self.spec = spec or {}
        digest = hashlib.sha1(json.dumps([self.spec, width, height, theme.name, lang, numerals], sort_keys=True, default=str, ensure_ascii=True).encode()).hexdigest()
        self.uid = "hx" + digest[:8]
        self.label = ""

    # ------------------------------------------------------------ sizes and words
    def size(self, role: str) -> float:
        """Font size in px for a role of the type scale (value, label, tick, legend, annotation, title, unit, source, figure)."""
        return self.px(float(self.theme.sizes[role]))

    def px(self, base: float) -> float:
        return round(max(self.floor, base * self.scale), 1)

    def u(self, base: float) -> float:
        """A length (gap, stroke, mark size) scaled with the exhibit."""
        return round(base * self.scale, 2)

    def word(self, key: str) -> str:
        return _WORDS[self.lang][key]

    @property
    def start(self) -> str:
        """The side reading starts from: right in Arabic, left in English."""
        return "right" if self.rtl else "left"

    @property
    def end(self) -> str:
        return "left" if self.rtl else "right"

    def display(self, value) -> str:
        """Text as it will be shown: digits in the engagement's numeral system."""
        return localize_digits(str(value), self.numerals)

    # ------------------------------------------------------------ measuring
    def weight(self, text_value: str, weight: int) -> int:
        return weight

    def measure(self, value: str, size: float, weight: int = 500, family: str = "sans", *, tracking: float = 0.0, wide: bool = False, sup: str | None = None) -> float:
        value = str(value)
        if tracking and T.has_rtl(value):
            tracking = 0.0
        width = T.measure(value, size, family, weight, wide=wide, tracking=tracking)
        if sup:
            width += T.measure(str(sup), size * 0.62, family, weight) + size * 0.06
        return width

    def wrap(self, value: str, max_width: float, size: float, weight: int = 500, family: str = "sans", max_lines: int = 2) -> list[str]:
        return T.wrap(str(value), max_width, size, family, weight, max_lines=max_lines)

    def truncate(self, value: str, max_width: float, size: float, weight: int = 500, family: str = "sans") -> str:
        return T.truncate(str(value), max_width, size, family, weight)

    # ------------------------------------------------------------ shapes
    def _attrs(self, **attrs) -> str:
        parts = []
        for key, value in attrs.items():
            if value is None or value is False:
                continue
            name = key.rstrip("_").replace("_", "-")
            if isinstance(value, float):
                value = num(value)
            parts.append(f'{name}="{escape(str(value), {chr(34): "&quot;"})}"')
        return " ".join(parts)

    def add(self, layer: str, markup: str) -> None:
        self.layers[layer].append(markup)

    def rect(self, x: float, y: float, w: float, h: float, fill: str, *, layer: str = "marks", opacity: float | None = None,
             stroke: str | None = None, sw: float | None = None, crisp: bool = True) -> None:
        if w < 0:
            x, w = x + w, -w
        if h < 0:
            y, h = y + h, -h
        if w <= 0 or h <= 0:
            return
        self.add(layer, "<rect " + self._attrs(x=float(x), y=float(y), width=float(w), height=float(h), fill=fill,
                                               fill_opacity=opacity, stroke=stroke, stroke_width=sw,
                                               shape_rendering="crispEdges" if crisp else None) + "/>")

    def line(self, x1: float, y1: float, x2: float, y2: float, stroke: str, *, sw: float = 1.0, layer: str = "grid",
             dash: str | None = None, opacity: float | None = None, cap: str | None = None) -> None:
        straight = abs(x1 - x2) < 0.01 or abs(y1 - y2) < 0.01
        self.add(layer, "<line " + self._attrs(x1=float(x1), y1=float(y1), x2=float(x2), y2=float(y2), stroke=stroke,
                                               stroke_width=float(sw), stroke_dasharray=dash, stroke_opacity=opacity,
                                               stroke_linecap=cap, shape_rendering="crispEdges" if straight and not dash else None) + "/>")

    def path(self, d: str, *, fill: str = "none", stroke: str | None = None, sw: float | None = None, layer: str = "lines",
             opacity: float | None = None, join: str | None = "round", cap: str | None = "round", dash: str | None = None,
             fill_opacity: float | None = None) -> None:
        self.add(layer, "<path " + self._attrs(d=d, fill=fill, fill_opacity=fill_opacity, stroke=stroke, stroke_width=sw,
                                               stroke_linejoin=join if stroke else None, stroke_linecap=cap if stroke else None,
                                               stroke_dasharray=dash, opacity=opacity) + "/>")

    def circle(self, cx: float, cy: float, r: float, fill: str, *, layer: str = "points", stroke: str | None = None,
               sw: float | None = None, opacity: float | None = None, dash: str | None = None) -> None:
        self.add(layer, "<circle " + self._attrs(cx=float(cx), cy=float(cy), r=float(r), fill=fill, fill_opacity=opacity,
                                                 stroke=stroke, stroke_width=sw, stroke_dasharray=dash) + "/>")

    def polygon(self, points, fill: str, *, layer: str = "points", stroke: str | None = None, sw: float | None = None,
                opacity: float | None = None) -> None:
        pts = " ".join(f"{num(x)},{num(y)}" for x, y in points)
        self.add(layer, "<polygon " + self._attrs(points=pts, fill=fill, fill_opacity=opacity, stroke=stroke, stroke_width=sw,
                                                  stroke_linejoin="miter" if stroke else None) + "/>")

    def diamond(self, cx: float, cy: float, r: float, fill: str, **kw) -> None:
        self.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill, **kw)

    def square(self, cx: float, cy: float, r: float, fill: str, *, layer: str = "points", stroke: str | None = None, sw: float | None = None) -> None:
        self.rect(cx - r, cy - r, 2 * r, 2 * r, fill, layer=layer, stroke=stroke, sw=sw)

    # ------------------------------------------------------------ text
    def direction(self, value: str) -> str:
        if self.rtl:
            return "rtl" if T.has_rtl(value) else "ltr"
        return "rtl" if T.first_strong(value) == "rtl" else "ltr"

    def text(self, x: float, y: float, value, *, size: float, weight: int = 500, family: str = "sans", fill: str | None = None,
             align: str = "left", valign: str = "base", tracking: float = 0.0, wide: bool = False, layer: str = "labels",
             opacity: float | None = None, sup: str | None = None, halo: bool = False, caps: bool = False) -> None:
        """One line of text. `align` is the physical side of x the text hangs from: left, center or right."""
        value = str(value)
        if not value:
            return
        if caps and not T.has_rtl(value):
            value = value.upper()
        direction = self.direction(value)
        shown = T.isolate(value, direction)
        if tracking and T.has_rtl(value):
            tracking = 0.0
        anchor = {"left": "start", "center": "middle", "right": "end"}[align]
        if direction == "rtl" and align != "center":
            anchor = "end" if align == "left" else "start"
        if tracking and anchor != "start":
            # letter-spacing adds a trailing gap after the last letter; shift so the visible ink is what aligns
            x = x + (tracking * size / 2.0 if anchor == "middle" else tracking * size)
        box = T.font_box(family, weight)
        arabic = T.has_rtl(value) and not any(ch.isdigit() for ch in value)
        centre = 0.31 if arabic else box["cap"] / 2.0
        if valign == "middle":
            y = y + centre * size
        elif valign == "top":
            y = y + (0.78 if arabic else box["cap"]) * size
        elif valign == "bottom":
            y = y - (0.26 if arabic else 0.02) * size
        attrs = self._attrs(
            x=float(x), y=float(y), font_size=float(size),
            font_family=T.FONT_STACKS[family] if family != "sans" else None,
            font_weight=weight if weight != 500 else None,
            font_stretch="125%" if wide else None,
            fill=fill or self.theme.body, fill_opacity=opacity,
            text_anchor=anchor if anchor != "start" else None,
            direction="rtl" if direction == "rtl" else None,
            letter_spacing=f"{num(tracking)}em" if tracking else None,
            stroke=self.surface if halo else None, stroke_width=self.u(4) if halo else None,
            stroke_linejoin="round" if halo else None, paint_order="stroke" if halo else None,
        )
        body = escape(shown)
        if sup:
            body += f'<tspan dy="{num(-0.42 * size)}" font-size="{num(size * 0.62)}">{escape(str(sup))}</tspan>'
        self.add(layer, f"<text {attrs}>{body}</text>")

    def text_lines(self, x: float, y: float, lines, *, size: float, line_height: float | None = None, valign: str = "top", **kw) -> float:
        """Several lines; y is the top (or middle, or bottom) of the block. Returns the block height."""
        lines = [str(l) for l in lines if str(l)]
        if not lines:
            return 0.0
        lh = line_height or size * (1.36 if self.rtl else 1.22)
        height = lh * (len(lines) - 1) + size
        top = y if valign == "top" else (y - height / 2.0 if valign == "middle" else y - height)
        sup = kw.pop("sup", None)
        for i, line in enumerate(lines):
            self.text(x, top + i * lh + size / 2.0, line, size=size, valign="middle", sup=sup if i == len(lines) - 1 else None, **kw)
        return height

    def block_height(self, count: int, size: float, line_height: float | None = None) -> float:
        if count <= 0:
            return 0.0
        lh = line_height or size * (1.36 if self.rtl else 1.22)
        return lh * (count - 1) + size

    def kicker(self, x: float, y: float, value: str, *, size: float | None = None, fill: str | None = None, align: str = "left",
               valign: str = "base", layer: str = "labels") -> None:
        """A small label in the brand's label style: tracked mono capitals in Latin, plain medium sans in Arabic."""
        size = size or self.size("tick")
        if T.has_rtl(str(value)):
            self.text(x, y, value, size=size, weight=500, fill=fill or self.theme.label, align=align, valign=valign, layer=layer)
        else:
            self.text(x, y, value, size=size, weight=500, family="mono", fill=fill or self.theme.label, align=align, valign=valign,
                      tracking=0.12, caps=True, layer=layer)

    def kicker_width(self, value: str, size: float | None = None) -> float:
        size = size or self.size("tick")
        value = str(value)
        if T.has_rtl(value):
            return self.measure(value, size, 500)
        return self.measure(value.upper(), size, 500, "mono", tracking=0.12)

    # ------------------------------------------------------------ output
    def render(self) -> str:
        style = "direction:ltr;letter-spacing:0;word-spacing:0;text-transform:none;font-style:normal;font-variant:normal;text-indent:0;white-space:normal"
        head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {num(self.w)} {num(self.h)}" width="{num(self.w)}" height="{num(self.h)}" '
            f'role="img" lang="{self.lang}" data-exhibit="{escape(str(self.spec.get("type", "")))}" data-theme="{self.theme.name}" '
            f'font-family="{T.FONT_STACKS["sans"]}" font-weight="500" style="{style}"'
        )
        if self.label:
            head += f' aria-label="{escape(T.isolate(self.label, "rtl" if self.rtl else "ltr"), {chr(34): "&quot;"})}"'
        parts = [head + ">"]
        if self.defs:
            parts.append("<defs>" + "".join(self.defs) + "</defs>")
        for name in LAYERS:
            if self.layers[name]:
                parts.append(f'<g data-layer="{name}">' + "".join(self.layers[name]) + "</g>")
        parts.append("</svg>")
        return "".join(parts)
