"""Waterfall: how a total is built up or broken down, step by step (costs to net present value, baseline to target)."""

from __future__ import annotations

from . import common as K
from .bars import _choose_orientation
from .canvas import Canvas
from .numfmt import make_format
from .scales import bands

_TOTAL_WORDS = ("total", "subtotal", "absolute", "sum", "start", "end")


def steps(spec: dict) -> list[dict]:
    """Each category as a bar: {label, kind: 'total'|'delta', start, end, value}. A total runs from zero; a null value means 'the running sum here'."""
    cats = K.categories(spec)
    sers = K.series(spec)
    values = sers[0]["values"] if sers else []
    values = list(values) + [None] * (len(cats) - len(values))
    kinds = _kinds(spec, cats, values)
    out, level = [], 0.0
    for label, value, kind in zip(cats, values, kinds):
        if kind == "total":
            value = level if value is None else value
            out.append({"label": label, "kind": "total", "start": 0.0, "end": value, "value": value})
            level = value
        else:
            value = value or 0.0
            out.append({"label": label, "kind": "delta", "start": level, "end": level + value, "value": value})
            level += value
    return out


def _kinds(spec: dict, cats: list[str], values: list) -> list[str]:
    measures = spec.get("measures")
    if isinstance(measures, list) and len(measures) == len(cats):
        return ["total" if str(m).lower() in _TOTAL_WORDS else "delta" for m in measures]
    named = set(K.names(spec.get("totals")))
    kinds = ["total" if (c in named or v is None) else "delta" for c, v in zip(cats, values)]
    if "totals" not in spec and values and values[-1] is not None and len(values) > 2:
        running = sum(v or 0.0 for v, k in zip(values[:-1], kinds[:-1]))
        # a last value equal to everything before it is the result, not one more step
        if abs(values[-1] - running) <= 0.005 * max(abs(running), abs(values[-1]), 1e-9):
            kinds[-1] = "total"
    return kinds


def render_waterfall(cv: Canvas, spec: dict, box: K.Box) -> None:
    th = cv.theme
    bars = steps(spec)
    n = len(bars)
    cats = [b["label"] for b in bars]
    labels = [cv.display(c) for c in cats]
    marks = K.marks(spec)
    fmt = make_format([b["value"] for b in bars] + [b["end"] for b in bars], spec, cv.lang, cv.numerals)
    texts = [fmt(b["value"], sign=(b["kind"] == "delta")) for b in bars]
    wanted = spec.get("highlight")
    hot: set[str]
    if wanted is False:
        hot = set()
    elif wanted:
        hot = set(K.names(wanted)) & set(cats)
    else:
        hot = {cats[-1]} if bars and bars[-1]["kind"] == "total" else set()
    invert = bool(spec.get("invert_colors"))
    plain = str(spec.get("steps", "sign")).lower() == "neutral"

    def fill_of(bar: dict) -> str:
        if bar["label"] in hot:
            return th.accent
        if bar["kind"] == "total":
            return th.context
        up = bar["value"] >= 0
        if plain:
            return th.neutral[1] if up else th.neutral[3]
        return (th.negative if up else th.positive) if invert else (th.positive if up else th.negative)

    time = bool(spec.get("time_axis"))
    orientation = _choose_orientation(cv, spec, box, labels, 1, time)
    lo = min([0.0] + [min(b["start"], b["end"]) for b in bars])
    hi = max([0.0] + [max(b["start"], b["end"]) for b in bars])
    fs_val, fs_lab = cv.size("value"), cv.size("label")
    if orientation == "vertical":
        mirrored = cv.rtl and not time
        band_w = box.w / n
        bar_w = min(band_w * 0.62, cv.u(124))
        size = K.fit_size(cv, texts, band_w * 0.98, fs_val, 600) or cv.floor
        lab_lines = [cv.wrap(l, band_w * 0.92, fs_lab, max_lines=3) for l in labels]
        lab_h = max(cv.block_height(len(ls), fs_lab) for ls in lab_lines)
        head = size + cv.u(12)
        below = 0.0
        for _ in range(2):
            plot = K.Box(box.x, box.y + head, box.w, box.h - head - lab_h - cv.u(14) - below)
            axis = K.value_axis(lo, hi, plot.bottom, plot.y, zero=True, nice=False)
            need = 0.0
            for b in bars:
                low_end = min(b["start"], b["end"])
                label_below = (b["kind"] == "delta" and b["value"] < 0) or (b["kind"] == "total" and b["value"] < 0)
                if label_below:
                    need = max(need, axis.scale(low_end) + size + cv.u(12) - plot.bottom)
            if need <= below + 0.5:
                break
            below = need
        slots = bands(n, plot.right, plot.x) if mirrored else bands(n, plot.x, plot.right)
        y0 = axis.scale(0.0)
        cv.line(plot.x, y0, plot.right, y0, th.rule_strong, sw=cv.u(1.5), layer="lines")
        for j, (bar, (a, b_)) in enumerate(zip(bars, slots)):
            cx = (a + b_) / 2.0
            ya, yb = axis.scale(bar["start"]), axis.scale(bar["end"])
            top, bottom = min(ya, yb), max(ya, yb)
            fill = fill_of(bar)
            is_hot = bar["label"] in hot
            cv.rect(cx - bar_w / 2.0, top, bar_w, max(bottom - top, cv.u(1.5)), fill)
            down = bar["value"] < 0
            weight = 600 if (bar["kind"] == "total" or is_hot) else 500
            color = th.accent_text if is_hot else (th.title if bar["kind"] == "total" else th.body)
            if down:
                cv.text(cx, bottom + cv.u(9), texts[j], size=size, weight=weight, fill=color, align="center", valign="top")
            else:
                cv.text(cx, top - cv.u(9), texts[j], size=size, weight=weight, fill=color, align="center")
            if j + 1 < n:
                na, nb = slots[j + 1]
                ncx = (na + nb) / 2.0
                yl = axis.scale(bar["end"])
                x_from = cx - bar_w / 2.0 if mirrored else cx + bar_w / 2.0
                x_to = ncx + bar_w / 2.0 if mirrored else ncx - bar_w / 2.0
                cv.line(x_from, yl, x_to, yl, th.rule_strong, sw=cv.u(1), layer="grid")
            cv.text_lines(cx, plot.bottom + below + cv.u(14), lab_lines[j], size=fs_lab, weight=600 if (is_hot or bar["kind"] == "total") else 500,
                          fill=th.title if (is_hot or bar["kind"] == "total") else th.body, align="center", sup=marks.get(bar["label"]))
        return

    # horizontal: steps run down the page, the value axis runs away from the labels
    row_h = box.h / n
    while fs_lab > cv.floor and row_h < fs_lab * 1.25:
        fs_lab -= 1.0
    thick = min(row_h * 0.62, cv.u(44))
    max_lines = 2 if row_h >= cv.block_height(2, fs_lab) + cv.u(4) else 1
    lab_lines = [cv.wrap(l, box.w * 0.36, fs_lab, max_lines=max_lines) for l in labels]
    col_w = max(cv.measure(line, fs_lab, 600, sup=marks.get(cats[j])) for j, ls in enumerate(lab_lines) for line in ls)
    val_w = max(cv.measure(t, fs_val, 600) for t in texts) + cv.u(12)
    neg_total = any(b["kind"] == "total" and b["value"] < 0 for b in bars)
    span0 = col_w + cv.u(18) + (val_w if neg_total else 0.0)
    span1 = box.w - val_w
    axis = K.value_axis(lo, hi, span0, span1, zero=True, nice=False)
    X = (lambda t: box.right - t) if cv.rtl else (lambda t: box.x + t)
    z = axis.scale(0.0)
    cv.line(X(z), box.y, X(z), box.y + row_h * n, th.rule_strong, sw=cv.u(1.5), layer="lines")
    for j, bar in enumerate(bars):
        cy = box.y + row_h * (j + 0.5)
        t0, t1 = axis.scale(min(bar["start"], bar["end"])), axis.scale(max(bar["start"], bar["end"]))
        fill = fill_of(bar)
        is_hot = bar["label"] in hot
        strong = is_hot or bar["kind"] == "total"
        xa, xb = X(t0), X(t1)
        cv.rect(min(xa, xb), cy - thick / 2.0, max(abs(xb - xa), cv.u(1.5)), thick, fill)
        cv.text_lines(X(0.0), cy, lab_lines[j], size=fs_lab, weight=600 if strong else 500, fill=th.title if strong else th.body,
                      align=cv.start, valign="middle", sup=marks.get(bar["label"]))
        color = th.accent_text if is_hot else (th.title if bar["kind"] == "total" else th.body)
        if bar["kind"] == "total" and bar["value"] < 0:
            cv.text(X(t0 - cv.u(10)), cy, texts[j], size=fs_val, weight=600, fill=color, align=cv.end, valign="middle")
        else:
            cv.text(X(t1 + cv.u(10)), cy, texts[j], size=fs_val, weight=600 if strong else 500, fill=color, align=cv.start, valign="middle")
        if j + 1 < n:
            xl = X(axis.scale(bar["end"]))
            cv.line(xl, cy + thick / 2.0, xl, cy + row_h - thick / 2.0, th.rule_strong, sw=cv.u(1), layer="grid")
