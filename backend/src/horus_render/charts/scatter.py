"""Scatter, bubble and two-by-two matrix: points placed on two measures, each one named."""

from __future__ import annotations

import math

from . import annotate as A
from . import common as K
from .canvas import Canvas, num
from .layout import Boxes, place_labels
from .numfmt import make_format
from .scales import Linear

_GOLD = ("gold", "support", "supportive", "for", "solid", "accent")
_OUTLINE = ("outline", "concern", "concerned", "against", "oppose", "opposed", "ring")


def points(spec: dict) -> list[dict]:
    """The points of a scatter or a matrix: from `points`, or from categories (labels) with series x, y and size."""
    out = []
    raw = spec.get("points")
    if isinstance(raw, list):
        for p in raw:
            if not isinstance(p, dict):
                continue
            x, y = K.as_number(p.get("x")), K.as_number(p.get("y"))
            if x is None or y is None:
                continue
            out.append({"label": str(p.get("label") or ""), "x": x, "y": y, "size": K.as_number(p.get("size")),
                        "group": str(p["group"]) if p.get("group") not in (None, "") else None,
                        "highlight": bool(p.get("highlight")), "style": str(p.get("style") or "").lower()})
        return out
    cats = K.categories(spec)
    sers = K.series(spec)
    if len(sers) >= 2:
        sizes = sers[2]["values"] if len(sers) > 2 else []
        for i, label in enumerate(cats):
            x = sers[0]["values"][i] if i < len(sers[0]["values"]) else None
            y = sers[1]["values"][i] if i < len(sers[1]["values"]) else None
            if x is None or y is None:
                continue
            out.append({"label": label, "x": x, "y": y, "size": sizes[i] if i < len(sizes) else None, "group": None, "highlight": False, "style": ""})
    return out


def _titles(spec: dict) -> tuple[str, str, str]:
    sers = K.series(spec) if not isinstance(spec.get("points"), list) else []
    x = str(spec.get("x_title") or (sers[0]["name"] if len(sers) > 0 else "") or "")
    y = str(spec.get("y_title") or (sers[1]["name"] if len(sers) > 1 else "") or "")
    size = str(spec.get("size_title") or (sers[2]["name"] if len(sers) > 2 else "") or "")
    return x, y, size


def _format(cv: Canvas, spec: dict, key: str, values: list[float]):
    chosen = spec.get(key) or spec.get("value_format")
    return make_format(values, {"value_format": chosen} if chosen else {}, cv.lang, cv.numerals)


def _radii(cv: Canvas, pts: list[dict], base: float, biggest: float) -> list[float]:
    sizes = [p["size"] for p in pts if p["size"] is not None and p["size"] > 0]
    if not sizes:
        return [base * (1.12 if p.get("hot") else 1.0) for p in pts]
    top = max(sizes)
    return [max(cv.u(5), math.sqrt(max(p["size"] or 0.0, 0.0) / top) * biggest) for p in pts]


def _draw_labels(cv: Canvas, pts: list[dict], radii: list[float], xs: list[float], ys: list[float], bounds, taken: Boxes, mode: str) -> None:
    th = cv.theme
    size = cv.size("legend")
    items, index = [], []
    for i, p in enumerate(pts):
        if not p["label"] or mode == "none" or (mode == "highlight" and not p["hot"]):
            continue
        label = cv.truncate(cv.display(p["label"]), cv.u(280), size, 600)
        items.append({"x": xs[i], "y": ys[i], "r": radii[i], "w": cv.measure(label, size, 600) + cv.u(4), "h": size * 1.25, "strong": p["hot"], "text": label})
        index.append(i)
    # every point is an obstacle, labelled or not
    for i, p in enumerate(pts):
        if i not in index:
            taken.add(xs[i] - radii[i], ys[i] - radii[i], xs[i] + radii[i], ys[i] + radii[i])
    spots = place_labels(items, bounds, taken, cv.u(7), prefer="left" if cv.rtl else "right")
    for it, spot, i in zip(items, spots, index):
        if spot is None:
            continue
        hot = pts[i]["hot"]
        w = it["w"] - cv.u(4)
        if spot["side"] == "right":
            x, align = spot["x"] - it["w"] / 2.0, "left"
        elif spot["side"] == "left":
            x, align = spot["x"] + it["w"] / 2.0, "right"
        else:
            x, align = spot["x"], "center"
        del w
        cv.text(x, spot["y"], it["text"], size=size, weight=600 if hot else 500, fill=th.accent_text if hot else th.body, align=align, valign="middle", halo=True)


def render_scatter(cv: Canvas, spec: dict, box: K.Box) -> None:
    th = cv.theme
    pts = points(spec)
    wanted = set(K.names(spec.get("highlight")))
    for p in pts:
        p["hot"] = p["highlight"] or p["label"] in wanted or (p["group"] in wanted if p["group"] else False)
    groups: list[str] = []
    for p in pts:
        if p["group"] and p["group"] not in groups:
            groups.append(p["group"])
    by_group = bool(groups) and not any(p["hot"] for p in pts) and len(groups) <= 3
    x_title, y_title, size_title = _titles(spec)
    fx = _format(cv, spec, "x_format", [p["x"] for p in pts])
    fy = _format(cv, spec, "y_format", [p["y"] for p in pts])
    fs_tick = cv.size("tick")
    top = box.y
    if by_group:
        top += K.draw_legend(cv, [{"label": g, "color": th.categorical[i], "kind": "dot"} for i, g in enumerate(groups)], box.x, top, box.w)
    if y_title:
        cv.kicker(box.x, top + fs_tick / 2.0, cv.display(y_title), size=fs_tick, fill=th.body, align="left", valign="middle")
        top += fs_tick + cv.u(16)
    else:
        top += cv.u(8)
    foot = fs_tick + cv.u(16) + ((fs_tick + cv.u(12)) if (x_title or size_title) else 0.0)
    refs = [r for r in A.of_type(spec, "line") if K.as_number(r.get("value")) is not None]
    xv = [p["x"] for p in pts] + [K.as_number(r["value"]) for r in refs if r.get("axis") == "x"]
    yv = [p["y"] for p in pts] + [K.as_number(r["value"]) for r in refs if r.get("axis") != "x"]
    zero = bool(spec.get("zero"))
    ya = K.value_axis(min(yv), max(yv), 0.0, 1.0, zero=zero or bool(spec.get("y_zero")), pad=0.08)
    xa = K.value_axis(min(xv), max(xv), 0.0, 1.0, zero=zero or bool(spec.get("x_zero")), pad=0.08, target=6)
    tick_w = max(cv.measure(fy.tick(t, ya.step), fs_tick, 400, "mono") for t in ya.ticks) + cv.u(12)
    plot = K.Box(box.x + tick_w, top, box.w - tick_w - cv.u(12), box.bottom - foot - top)
    sx = Linear(xa.low, xa.high, plot.x, plot.right)
    sy = Linear(ya.low, ya.high, plot.bottom, plot.y)
    for t in ya.ticks:
        y = sy(t)
        cv.line(plot.x, y, plot.right, y, th.rule_strong if abs(t) < 1e-12 and ya.low < 0 else th.rule)
        cv.text(plot.x - cv.u(12), y, fy.tick(t, ya.step), size=fs_tick, weight=400, family="mono", fill=th.label, align="right", valign="middle")
    for t in xa.ticks:
        x = sx(t)
        cv.line(x, plot.y, x, plot.bottom, th.rule_strong if abs(t) < 1e-12 and xa.low < 0 else th.rule)
        cv.text(x, plot.bottom + cv.u(12), fx.tick(t, xa.step), size=fs_tick, weight=400, family="mono", fill=th.label, align="center", valign="top")
    cv.line(plot.x, plot.bottom, plot.right, plot.bottom, th.rule_strong, sw=cv.u(1.2), layer="lines")
    cv.line(plot.x, plot.y, plot.x, plot.bottom, th.rule_strong, sw=cv.u(1.2), layer="lines")
    ty = plot.bottom + cv.u(12) + fs_tick + cv.u(14) + fs_tick / 2.0
    if x_title:
        cv.kicker(plot.right, ty, cv.display(x_title), size=fs_tick, fill=th.body, align="right", valign="middle")
    if size_title:
        cv.kicker(plot.x, ty, cv.display(f"{cv.word('bubble')}: {size_title}"), size=fs_tick, fill=th.label, align="left", valign="middle")
    taken = Boxes(pad=cv.u(2))
    note_size = cv.size("annotation")
    dash = f"{num(cv.u(6))} {num(cv.u(5))}"
    for r in refs:
        value = K.as_number(r["value"])
        label = cv.display(str(r.get("label") or ""))
        w = cv.measure(label, note_size)
        if r.get("axis") == "x":
            x = sx(value)
            cv.line(x, plot.y, x, plot.bottom, th.label, sw=cv.u(1.4), dash=dash, layer="grid")
            if label:
                right = x + cv.u(8) + w <= plot.right
                lx = x + cv.u(8) if right else x - cv.u(8)
                cv.text(lx, plot.y + cv.u(8), label, size=note_size, weight=500, fill=th.label, align="left" if right else "right", valign="top", halo=True)
                taken.add(lx if right else lx - w, plot.y + cv.u(4), lx + w if right else lx, plot.y + cv.u(12) + note_size)
        else:
            y = sy(value)
            cv.line(plot.x, y, plot.right, y, th.label, sw=cv.u(1.4), dash=dash, layer="grid")
            if label:
                cv.text(plot.right - cv.u(8), y - cv.u(9), label, size=note_size, weight=500, fill=th.label, align="right", halo=True)
                taken.add(plot.right - cv.u(8) - w, y - cv.u(11) - note_size, plot.right - cv.u(8), y - cv.u(5))
    radii = _radii(cv, pts, cv.u(8), cv.u(34) if len(pts) <= 12 else cv.u(26))
    xs = [sx(p["x"]) for p in pts]
    ys = [sy(p["y"]) for p in pts]
    bubbles = any(p["size"] for p in pts)
    for i in sorted(range(len(pts)), key=lambda k: (pts[k]["hot"], -radii[k])):
        p = pts[i]
        fill = th.accent if p["hot"] else (th.categorical[groups.index(p["group"])] if (by_group and p["group"]) else th.context)
        cv.circle(xs[i], ys[i], radii[i], fill, stroke=cv.surface, sw=cv.u(1.8), opacity=0.9 if bubbles else None)
    mode = str(spec.get("labels", "auto") or "auto").lower()
    if mode == "auto":
        mode = "all" if len(pts) <= 16 else "highlight"
    _draw_labels(cv, pts, radii, xs, ys, (plot.x + cv.u(2), plot.y - cv.u(6), plot.right + cv.u(10), plot.bottom - cv.u(2)), taken, mode)


def _span(given, values: list[float]) -> tuple[float, float]:
    if isinstance(given, (list, tuple)) and len(given) == 2 and all(K.as_number(v) is not None for v in given) and given[1] > given[0]:
        return float(given[0]), float(given[1])
    lo, hi = min(values + [0.0]), max(values + [0.0])
    for top in (1.0, 5.0, 10.0, 100.0):
        if lo >= 0 and hi <= top:
            return 0.0, top
    pad = (hi - lo) * 0.08 or 1.0
    return lo - pad, hi + pad


def _quadrants(spec: dict) -> dict[str, str]:
    raw = spec.get("quadrants")
    keys = ("tl", "tr", "bl", "br")
    if isinstance(raw, dict):
        alias = {"top_left": "tl", "top_right": "tr", "bottom_left": "bl", "bottom_right": "br"}
        return {alias.get(str(k).lower(), str(k).lower()): str(v) for k, v in raw.items() if v}
    if isinstance(raw, (list, tuple)):
        return {k: str(v) for k, v in zip(keys, raw) if v}
    return {}


def render_matrix(cv: Canvas, spec: dict, box: K.Box) -> None:
    th = cv.theme
    pts = points(spec)
    wanted = set(K.names(spec.get("highlight")))
    for p in pts:
        p["hot"] = p["highlight"] or p["label"] in wanted
    x_title, y_title, _ = _titles(spec)
    x0, x1 = _span(spec.get("x_range") or spec.get("range"), [p["x"] for p in pts])
    y0, y1 = _span(spec.get("y_range") or spec.get("range"), [p["y"] for p in pts])
    xm = K.as_number(spec.get("x_split"))
    ym = K.as_number(spec.get("y_split"))
    xm = (x0 + x1) / 2.0 if xm is None else xm
    ym = (y0 + y1) / 2.0 if ym is None else ym
    fs_k = cv.size("tick")
    low_x, high_x = cv.display(str(spec.get("x_low") or cv.word("low"))), cv.display(str(spec.get("x_high") or cv.word("high")))
    low_y, high_y = cv.display(str(spec.get("y_low") or cv.word("low"))), cv.display(str(spec.get("y_high") or cv.word("high")))
    top = box.y
    key = spec.get("legend") if isinstance(spec.get("legend"), dict) else {}
    if key:
        items = []
        for style, label in key.items():
            style = str(style).lower()
            if style in _GOLD:
                items.append({"label": str(label), "color": th.accent, "kind": "dot"})
            elif style in _OUTLINE:
                items.append({"label": str(label), "color": th.neutral[0], "kind": "ring"})
            else:
                items.append({"label": str(label), "color": th.neutral[2], "kind": "dot"})
        top += K.draw_legend(cv, items, box.x, top, box.w)
    # the vertical measure is named in a gutter on the left, never turned on its side
    cap = box.w * 0.15
    y_words = cv.display(y_title).split()
    y_lines: list[str] = []
    for word in y_words:
        if y_lines and cv.kicker_width(y_lines[-1] + " " + word, fs_k) <= cap:
            y_lines[-1] += " " + word
        else:
            y_lines.append(word)
    left_w = max([cv.kicker_width(l, fs_k) for l in y_lines] + [cv.kicker_width(low_y, fs_k), cv.kicker_width(high_y, fs_k)]) + cv.u(18)
    foot = fs_k + cv.u(20)
    plot = K.Box(box.x + left_w, top + cv.u(4), box.w - left_w - cv.u(4), box.bottom - foot - top - cv.u(4))
    sx = Linear(x0, x1, plot.x, plot.right)
    sy = Linear(y0, y1, plot.bottom, plot.y)
    mx, my = sx(xm), sy(ym)
    areas = {"tl": (plot.x, plot.y, mx, my), "tr": (mx, plot.y, plot.right, my), "bl": (plot.x, my, mx, plot.bottom), "br": (mx, my, plot.right, plot.bottom)}
    target = str(spec.get("highlight_quadrant") or "").lower()
    if target in areas:
        a0, b0, a1, b1 = areas[target]
        cv.rect(a0, b0, a1 - a0, b1 - b0, th.wash, layer="back", opacity=th.wash_opacity)
    cv.rect(plot.x, plot.y, plot.w, plot.h, "none", layer="grid", stroke=th.rule_strong, sw=1.0)
    cv.line(mx, plot.y, mx, plot.bottom, th.rule_strong, layer="grid")
    cv.line(plot.x, my, plot.right, my, th.rule_strong, layer="grid")
    taken = Boxes(pad=cv.u(3))
    pad = cv.u(14)
    for name, text in _quadrants(spec).items():
        if name not in areas:
            continue
        a0, b0, a1, b1 = areas[name]
        text = cv.display(text)
        w = cv.kicker_width(text, fs_k)
        left = name in ("tl", "bl")
        upper = name in ("tl", "tr")
        x = a0 + pad if left else a1 - pad
        y = b0 + pad + fs_k / 2.0 if upper else b1 - pad - fs_k / 2.0
        cv.kicker(x, y, text, size=fs_k, fill=th.accent_text if name == target else th.label, align="left" if left else "right", valign="middle")
        taken.add(x if left else x - w, y - fs_k * 0.7, x + w if left else x, y + fs_k * 0.7)
    gx = plot.x - cv.u(14)
    cv.kicker(gx, plot.y + fs_k / 2.0 + cv.u(2), high_y, size=fs_k, align="right", valign="middle")
    cv.kicker(gx, plot.bottom - fs_k / 2.0 - cv.u(2), low_y, size=fs_k, align="right", valign="middle")
    lh = fs_k * 1.35
    for i, line in enumerate(y_lines):
        cv.kicker(gx, plot.cy - lh * (len(y_lines) - 1) / 2.0 + i * lh, line, size=fs_k, fill=th.title, align="right", valign="middle")
    by = plot.bottom + cv.u(12) + fs_k / 2.0
    cv.kicker(plot.x, by, low_x, size=fs_k, align="left", valign="middle")
    cv.kicker(plot.right, by, high_x, size=fs_k, align="right", valign="middle")
    if x_title:
        cv.kicker(plot.cx, by, cv.display(x_title), size=fs_k, fill=th.title, align="center", valign="middle")
    radii = _radii(cv, pts, cv.u(10), cv.u(24))
    xs = [min(max(sx(p["x"]), plot.x), plot.right) for p in pts]
    ys = [min(max(sy(p["y"]), plot.y), plot.bottom) for p in pts]
    for i in sorted(range(len(pts)), key=lambda k: (pts[k]["hot"], -radii[k])):
        p = pts[i]
        style = p["style"]
        if p["hot"] or style in _GOLD:
            cv.circle(xs[i], ys[i], radii[i], th.accent, stroke=cv.surface, sw=cv.u(2))
        elif style in _OUTLINE:
            cv.circle(xs[i], ys[i], radii[i] - cv.u(1), cv.surface, stroke=th.neutral[0], sw=cv.u(2))
        else:
            cv.circle(xs[i], ys[i], radii[i], th.neutral[2], stroke=cv.surface, sw=cv.u(2))
    mode = str(spec.get("labels", "all") or "all").lower()
    _draw_labels(cv, pts, radii, xs, ys, (plot.x + cv.u(4), plot.y + cv.u(4), plot.right - cv.u(4), plot.bottom - cv.u(4)), taken, "all" if mode == "auto" else mode)
