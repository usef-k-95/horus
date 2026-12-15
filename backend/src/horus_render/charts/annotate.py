"""Annotations that several exhibits share: reference lines with their labels, the boxed tag, small arrows."""

from __future__ import annotations

from . import common as K
from .canvas import Canvas, num
from .layout import dodge


def of_type(spec: dict, *kinds: str) -> list[dict]:
    return [a for a in (spec.get("annotations") or []) if isinstance(a, dict) and a.get("type") in kinds]


def reference_lines(cv: Canvas, spec: dict, fmt, cap: float) -> tuple[list[dict], float]:
    """Reference lines across a value axis ({type: line, value, label}) with their labels wrapped to `cap`,
    and the width of the gutter those labels need beside the plot."""
    out = []
    size = cv.size("annotation")
    for note in of_type(spec, "line"):
        if note.get("axis") == "x":
            continue
        value = K.as_number(note.get("value"))
        if value is None:
            continue
        label = cv.display(note.get("label") or fmt(value))
        lines = cv.wrap(label, cap, size, max_lines=3)
        out.append({"value": value, "lines": lines, "emphasis": bool(note.get("emphasis")),
                    "width": max(cv.measure(l, size) for l in lines)})
    gutter = (max(r["width"] for r in out) + cv.u(14)) if out else 0.0
    return out, gutter


def draw_reference_lines(cv: Canvas, refs: list[dict], scale, x0: float, x1: float, side: str, low: float, high: float) -> None:
    """Dashed rules from x0 to x1 at each value; labels sit in the gutter on `side` ('left' or 'right'), level with their rule."""
    if not refs:
        return
    th = cv.theme
    size = cv.size("annotation")
    ys = [scale(r["value"]) for r in refs]
    heights = [cv.block_height(len(r["lines"]), size) + cv.u(6) for r in refs]
    spots = dodge(ys, heights, low, high)
    dash = f"{num(cv.u(6))} {num(cv.u(5))}"
    for ref, y, spot in zip(refs, ys, spots):
        color = th.accent if ref["emphasis"] else th.label
        cv.line(x0, y, x1, y, color, sw=cv.u(1.5), dash=dash, layer="notes")
        tx = (x1 + cv.u(12)) if side == "right" else (x0 - cv.u(12))
        cv.text_lines(tx, spot, ref["lines"], size=size, weight=500, fill=th.accent_text if ref["emphasis"] else th.label,
                      align="left" if side == "right" else "right", valign="middle", layer="notes")


def tag(cv: Canvas, cx: float, cy: float, label: str, *, emphasis: bool = True, layer: str = "notes") -> tuple[float, float]:
    """A boxed label in the brand's tag style, centred on (cx, cy). Returns its width and height."""
    th = cv.theme
    size = cv.size("annotation")
    w = cv.measure(label, size, 600) + cv.u(20)
    h = size + cv.u(12)
    cv.rect(cx - w / 2.0, cy - h / 2.0, w, h, cv.surface, layer=layer, stroke=th.accent if emphasis else th.rule_strong, sw=cv.u(1.2))
    cv.text(cx, cy, label, size=size, weight=600, fill=th.accent_text if emphasis else th.title, align="center", valign="middle", layer=layer)
    return w, h


def arrow(cv: Canvas, x: float, y: float, direction: str, color: str, length: float | None = None, *, layer: str = "labels") -> None:
    """A small drawn arrow starting at (x, y) and pointing 'left', 'right', 'up' or 'down' (the brand fonts carry no arrow glyphs)."""
    length = length or cv.u(22)
    head = cv.u(5)
    dx, dy = {"right": (1, 0), "left": (-1, 0), "up": (0, -1), "down": (0, 1)}[direction]
    x1, y1 = x + dx * length, y + dy * length
    cv.line(x, y, x1, y1, color, sw=cv.u(1.4), layer=layer)
    if dx:
        d = f"M{num(x1 - dx * head)} {num(y1 - head)}L{num(x1)} {num(y1)}L{num(x1 - dx * head)} {num(y1 + head)}"
    else:
        d = f"M{num(x1 - head)} {num(y1 - dy * head)}L{num(x1)} {num(y1)}L{num(x1 + head)} {num(y1 - dy * head)}"
    cv.path(d, stroke=color, sw=cv.u(1.4), layer=layer, join="miter", cap="butt")
