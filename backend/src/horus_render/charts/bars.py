"""Bar exhibits: single and grouped bars, vertical or horizontal, and stacked bars (absolute and 100 per cent)."""

from __future__ import annotations

from . import annotate as A
from . import common as K
from .annotate import tag
from .canvas import Canvas, num
from .layout import dodge
from .numfmt import make_format
from .scales import bands, thin

MAX_VERTICAL = 9


def _choose_orientation(cv: Canvas, spec: dict, box: K.Box, labels: list[str], per_slot: int, time: bool) -> str:
    want = str(spec.get("orientation", "auto") or "auto").lower()
    if want in ("vertical", "horizontal"):
        return want
    if time:
        return "vertical"
    n = len(labels)
    if n > MAX_VERTICAL or n * per_slot > 16:
        return "horizontal"
    size = cv.size("label")
    slot = box.w / max(1, n) * 0.92
    for label in labels:
        lines = cv.wrap(label, slot, size, max_lines=3)
        if any(cv.measure(line, size) > slot + 0.5 for line in lines) or any(line.endswith("…") for line in lines):
            return "horizontal"
        if len(lines) > 2 and n > 4:
            return "horizontal"
    return "vertical"


def _series_fills(cv: Canvas, spec: dict, names: list[str], hs: set[str]) -> list[str]:
    th = cv.theme
    if len(names) == 1:
        return [th.context]
    palette = str(spec.get("palette", "emphasis") or "emphasis").lower()
    if palette == "categorical" and not hs and len(names) <= len(th.categorical):
        return list(th.categorical[: len(names)])
    others = [n for n in names if n not in hs]
    ramp = iter(th.context_ramp(len(others)))
    return [th.accent if n in hs else next(ramp) for n in names]


def _reference_marks(cv: Canvas, spec: dict, axis: K.Axis, plot: K.Box, fmt) -> None:
    """Reference lines of a horizontal bar chart: a dashed rule down the plot at a value, labelled above it."""
    th = cv.theme
    size = cv.size("annotation")
    for note in A.of_type(spec, "line"):
        value = K.as_number(note.get("value"))
        if value is None:
            continue
        label = cv.display(note.get("label") or fmt(value))
        color = th.accent if note.get("emphasis") else th.label
        pos = axis.scale(value)
        cv.line(pos, plot.y, pos, plot.bottom, color, sw=cv.u(1.5), dash=f"{num(cv.u(6))} {num(cv.u(5))}", layer="notes")
        w = cv.measure(label, size)
        x = min(max(pos, plot.x + w / 2.0), plot.right - w / 2.0)
        cv.text(x, plot.y - cv.u(8), label, size=size, weight=500, fill=th.accent_text if note.get("emphasis") else th.label, align="center", layer="notes")


def _bracket_label(note: dict, a: float | None, b: float | None, cv: Canvas) -> str:
    label = note.get("label")
    if label not in (None, "", "auto", "auto:pct", "auto:diff", "auto:multiple"):
        return cv.display(str(label))
    if a is None or b is None:
        return ""
    if label == "auto:diff":
        return make_format([a, b, b - a], {}, cv.lang, cv.numerals)(b - a, sign=True)
    if label == "auto:multiple" and a:
        return make_format([b / a], {"value_format": "multiple", "decimals": 1}, cv.lang, cv.numerals)(b / a)
    if not a:
        return ""
    return make_format([(b - a) / abs(a) * 100.0], {"value_format": "percent"}, cv.lang, cv.numerals)((b - a) / abs(a) * 100.0, sign=True)


# ================================================================ bar

def render_bar(cv: Canvas, spec: dict, box: K.Box) -> None:
    cats = K.categories(spec)
    sers = K.series(spec)
    names = [s["name"] for s in sers]
    hc, hs = K.highlights(spec, cats, names)
    key = next((s for s in sers if s["name"] in hs), sers[0])
    order = K.sort_order(spec, cats, [v if v is not None else float("-inf") for v in key["values"]])
    time = bool(spec["time_axis"]) if "time_axis" in spec else K.is_time(cats)
    labels = [cv.display(cats[i]) for i in order]
    values = [[s["values"][i] for i in order] for s in sers]
    flat = [v for row in values for v in row if v is not None]
    fmt = make_format(flat, spec, cv.lang, cv.numerals)
    fills = _series_fills(cv, spec, names, hs)
    orientation = _choose_orientation(cv, spec, box, labels, len(sers), time)
    legend = [{"label": n, "color": f, "kind": "box"} for n, f in zip(names, fills)] if len(sers) > 1 and spec.get("legend") != "none" else []
    args = (cv, spec, box, labels, [cats[i] for i in order], names, values, fmt, fills, hc, hs, legend, time)
    if orientation == "vertical":
        _bar_vertical(*args)
    else:
        _bar_horizontal(*args)


def _label_mode(spec: dict) -> str:
    mode = str(spec.get("labels", "auto") or "auto").lower()
    return mode if mode in ("auto", "all", "none", "highlight") else "auto"


def _bar_vertical(cv, spec, box, labels, keys, names, values, fmt, fills, hc, hs, legend, time) -> None:
    th = cv.theme
    n, m = len(labels), len(names)
    marks = K.marks(spec)
    fs_val, fs_lab, fs_tick = cv.size("value"), cv.size("label"), cv.size("tick")
    mirrored = cv.rtl and not time
    top = box.y
    if legend:
        top += K.draw_legend(cv, legend, box.x, box.y, box.w) + cv.u(4)
    flat = [v for row in values for v in row if v is not None]
    vmax, vmin = max(flat + [0.0]), min(flat + [0.0])
    brackets = [a for a in (spec.get("annotations") or []) if isinstance(a, dict) and a.get("type") == "bracket"] if m == 1 else []
    refs, gutter = A.reference_lines(cv, spec, fmt, box.w * 0.17)
    if gutter:
        box = K.Box(box.x + (gutter if mirrored else 0.0), box.y, box.w - gutter, box.h)
    # how wide may a value label be: decide label size and whether an axis is needed
    band_w = box.w / n
    group_w = band_w * (0.62 if m == 1 else 0.78)
    inner = cv.u(3) if m > 1 else 0.0
    bar_w = min((group_w - inner * (m - 1)) / m, cv.u(132) if m == 1 else cv.u(72))
    group_w = bar_w * m + inner * (m - 1)
    slot = (band_w * 0.98) if m == 1 else (bar_w + inner + (band_w - group_w) / max(1, m) * 0.5)
    mode = _label_mode(spec)
    texts = [[fmt(v) if v is not None else "" for v in row] for row in values]
    val_size = K.fit_size(cv, [t for row in texts for t in row], slot, fs_val, 600) if mode in ("auto", "all") else None
    show_all = val_size is not None and mode != "none"
    show_axis = spec.get("axis") is True or (not show_all and spec.get("axis") is not False)
    if not show_all:
        val_size = fs_val
    # category labels
    every = 1
    lab_lines = [cv.wrap(l, band_w * 0.92, fs_lab, max_lines=3 if n <= 6 else 2) for l in labels]
    if time and any(cv.measure(l, fs_lab) > band_w * 0.92 for l in labels):
        every = thin(n, band_w, max(cv.measure(l, fs_lab) for l in labels) + cv.u(14))
        lab_lines = [[l] for l in labels]
    lab_h = max(cv.block_height(len(ls), fs_lab) for ls in lab_lines)
    head = (val_size + cv.u(10)) if (show_all or mode == "highlight" or hc or hs) else cv.u(6)
    bracket_h = (cv.size("annotation") + cv.u(40)) if brackets else 0.0
    neg_pad = (val_size + cv.u(10)) if vmin < 0 else 0.0
    plot = K.Box(box.x, top + head + bracket_h, box.w, box.bottom - top - head - bracket_h - lab_h - cv.u(14) - neg_pad)
    if show_axis:
        axis = K.value_axis(vmin, vmax, plot.bottom, plot.y, zero=True, nice=True)
        tw = K.tick_label_width(cv, axis, fmt) + cv.u(12)
        if mirrored:
            plot = K.Box(plot.x, plot.y, plot.w - tw, plot.h)
        else:
            plot = K.Box(plot.x + tw, plot.y, plot.w - tw, plot.h)
        band_w = plot.w / n
        for t in axis.ticks:
            y = axis.scale(t)
            if abs(t) > 1e-12:
                cv.line(plot.x, y, plot.right, y, th.rule)
            tx = plot.right + cv.u(12) if mirrored else plot.x - cv.u(12)
            cv.text(tx, y, fmt.tick(t, axis.step), size=fs_tick, weight=400, family="mono", fill=th.label,
                    align="left" if mirrored else "right", valign="middle")
    else:
        axis = K.value_axis(vmin, vmax, plot.bottom, plot.y, zero=True, nice=False)
    slots = bands(n, plot.right, plot.x) if mirrored else bands(n, plot.x, plot.right)
    y0 = axis.scale(0.0)
    tops: dict[str, tuple[float, float, float | None]] = {}
    for j, (a, b) in enumerate(slots):
        cx = (a + b) / 2.0
        cat_hot = keys[j] in hc
        for k in range(m):
            v = values[k][j]
            if v is None:
                continue
            kk = (m - 1 - k) if mirrored else k
            x = cx - group_w / 2.0 + kk * (bar_w + inner)
            hot = (cat_hot and (not hs or names[k] in hs)) or (names[k] in hs and (not hc or cat_hot))
            fill = th.accent if hot else fills[k] if not (names[k] in hs and hc and not cat_hot) else th.neutral[1]
            y = axis.scale(v)
            cv.rect(x, min(y, y0), bar_w, abs(y - y0), fill)
            if m == 1:
                tops[keys[j]] = (x + bar_w / 2.0, min(y, y0), v)
            if show_all or (mode != "none" and hot):
                ly = (y - cv.u(9)) if v >= 0 else (y + cv.u(9) + val_size * 0.72)
                cv.text(x + bar_w / 2.0, ly, texts[k][j], size=val_size, weight=600 if hot else 500,
                        fill=th.accent_text if hot else th.body, align="center")
        if j % every == 0:
            cv.text_lines(cx, plot.bottom + neg_pad + cv.u(14), lab_lines[j], size=fs_lab, weight=600 if cat_hot else 500,
                          fill=th.title if cat_hot else th.body, align="center", sup=marks.get(keys[j]))
    cv.line(plot.x, y0, plot.right, y0, th.rule_strong, sw=cv.u(1.5), layer="lines")
    A.draw_reference_lines(cv, refs, axis.scale, plot.x, plot.right, "left" if mirrored else "right", plot.y, plot.bottom)
    for note in brackets:
        a, b = tops.get(str(note.get("from"))), tops.get(str(note.get("to")))
        if not a or not b:
            continue
        label = _bracket_label(note, a[2], b[2], cv)
        yb = plot.y - head - cv.u(16)
        emphasis = note.get("emphasis", True)
        color = th.accent if emphasis else th.label
        for px, py, _ in (a, b):
            cv.line(px, yb, px, py - head + cv.u(2), color, sw=cv.u(1.2), layer="notes")
        cv.line(a[0], yb, b[0], yb, color, sw=cv.u(1.2), layer="notes")
        if label:
            tag(cv, (a[0] + b[0]) / 2.0, yb, label, emphasis=bool(emphasis))


def _bar_horizontal(cv, spec, box, labels, keys, names, values, fmt, fills, hc, hs, legend, time) -> None:
    th = cv.theme
    n, m = len(labels), len(names)
    marks = K.marks(spec)
    fs_val, fs_lab, fs_tick = cv.size("value"), cv.size("label"), cv.size("tick")
    top = box.y
    if legend:
        top += K.draw_legend(cv, legend, box.x, box.y, box.w) + cv.u(4)
    refs = [a for a in (spec.get("annotations") or []) if isinstance(a, dict) and a.get("type") == "line"]
    if refs:
        top += cv.size("annotation") + cv.u(14)
    flat = [v for row in values for v in row if v is not None]
    vmax, vmin = max(flat + [0.0]), min(flat + [0.0])
    mode = _label_mode(spec)
    show_axis = spec.get("axis") is True or mode == "none"
    axis_h = (fs_tick + cv.u(14)) if show_axis else 0.0
    row_h = (box.bottom - top - axis_h) / n
    # shrink type when rows are tight
    while fs_lab > cv.floor and row_h < fs_lab * 1.25:
        fs_lab -= 1.0
    thick = min(row_h * (0.62 if m == 1 else 0.8), cv.u(44) if m == 1 else cv.u(34) * m)
    inner = cv.u(2) if m > 1 else 0.0
    bar_t = (thick - inner * (m - 1)) / m
    if m > 1:
        while fs_val > cv.floor and bar_t < fs_val * 0.95:
            fs_val -= 1.0
    max_lines = 2 if row_h >= cv.block_height(2, fs_lab) + cv.u(4) else 1
    col_max = box.w * (0.36 if max(cv.measure(l, fs_lab) for l in labels) > box.w * 0.3 else 0.34)
    lab_lines = [cv.wrap(l, col_max, fs_lab, max_lines=max_lines) for l in labels]
    col_w = max(cv.measure(line, fs_lab, 600, sup=marks.get(keys[j])) for j, ls in enumerate(lab_lines) for line in ls)
    texts = [[fmt(v) if v is not None else "" for v in row] for row in values]
    show_vals = mode != "none"
    val_w = (max(cv.measure(t, fs_val, 600) for row in texts for t in row) + cv.u(10)) if show_vals else 0.0
    gap = cv.u(16)
    # logical x runs from the label column (0) outwards; mirrored for Arabic
    span0 = col_w + gap + (val_w if vmin < 0 else 0.0)
    span1 = box.w - (val_w if vmax > 0 else cv.u(4))
    axis = K.value_axis(vmin, vmax, span0, span1, zero=True, nice=show_axis)
    X = (lambda t: box.right - t) if cv.rtl else (lambda t: box.x + t)
    plot = K.Box(min(X(span0), X(span1)), top, abs(span1 - span0), row_h * n)
    if show_axis:
        for t in axis.ticks:
            x = X(axis.scale(t))
            if abs(t) > 1e-12:
                cv.line(x, plot.y, x, plot.bottom, th.rule)
            cv.text(x, plot.bottom + cv.u(10) + fs_tick / 2.0, fmt.tick(t, axis.step), size=fs_tick, weight=400, family="mono",
                    fill=th.label, align="center", valign="middle")
    z = axis.scale(0.0)
    for j in range(n):
        cy = top + row_h * (j + 0.5)
        cat_hot = keys[j] in hc
        cv.text_lines(X(0.0), cy, lab_lines[j], size=fs_lab, weight=600 if cat_hot else 500, fill=th.title if cat_hot else th.body,
                      align=cv.start, valign="middle", sup=marks.get(keys[j]))
        for k in range(m):
            v = values[k][j]
            if v is None:
                continue
            y = cy - thick / 2.0 + k * (bar_t + inner)
            hot = (cat_hot and (not hs or names[k] in hs)) or (names[k] in hs and (not hc or cat_hot))
            fill = th.accent if hot else fills[k] if not (names[k] in hs and hc and not cat_hot) else th.neutral[1]
            t1 = axis.scale(v)
            cv.rect(min(X(z), X(t1)), y, abs(X(t1) - X(z)), bar_t, fill)
            if show_vals and (mode != "highlight" or hot):
                tip = t1 + cv.u(10) if v >= 0 else t1 - cv.u(10)
                side = cv.start if v >= 0 else cv.end
                cv.text(X(tip), y + bar_t / 2.0, texts[k][j], size=fs_val, weight=600 if hot else 500,
                        fill=th.accent_text if hot else th.body, align=side, valign="middle")
    cv.line(X(z), plot.y, X(z), plot.bottom, th.rule_strong, sw=cv.u(1.5), layer="lines")
    if refs:
        ax = K.Axis(type(axis.scale)(axis.scale.d0, axis.scale.d1, X(axis.scale.r0), X(axis.scale.r1)), axis.ticks, axis.step, axis.low, axis.high)
        _reference_marks(cv, spec, ax, plot, fmt)


# ================================================================ stacked bar

def render_stacked(cv: Canvas, spec: dict, box: K.Box) -> None:
    cats = K.categories(spec)
    sers = K.series(spec)
    names = [s["name"] for s in sers]
    hc, hs = K.highlights(spec, cats, names)
    share = bool(spec.get("normalize") or spec.get("share") or str(spec.get("mode", "")).lower() in ("share", "percent", "100"))
    totals = [sum(v for v in (s["values"][i] for s in sers) if v is not None) for i in range(len(cats))]
    order = K.sort_order(spec, cats, totals, default="none" if share else "auto")
    time = bool(spec["time_axis"]) if "time_axis" in spec else K.is_time(cats)
    labels = [cv.display(cats[i]) for i in order]
    keys = [cats[i] for i in order]
    raw = [[(s["values"][i] or 0.0) for i in order] for s in sers]
    tot = [totals[i] for i in order]
    if share:
        values = [[(v / tot[j] * 100.0 if tot[j] else 0.0) for j, v in enumerate(row)] for row in raw]
        fmt = make_format([v for row in values for v in row], {**spec, "value_format": "percent"}, cv.lang, cv.numerals)
        tfmt = make_format(tot, spec, cv.lang, cv.numerals)
    else:
        values = raw
        fmt = make_format([v for row in values for v in row] + tot, spec, cv.lang, cv.numerals)
        tfmt = fmt
    fills = _series_fills(cv, spec, names, hs)
    orientation = _choose_orientation(cv, spec, box, labels, 1, time)
    show_total = spec.get("total", not share) not in (False, "none")
    args = (cv, spec, box, labels, keys, names, values, tot, fmt, tfmt, fills, hc, hs, time, share, show_total)
    if orientation == "vertical":
        _stacked_vertical(*args)
    else:
        _stacked_horizontal(*args)


def _stack_extents(values: list[list[float]], j: int) -> list[tuple[float, float]]:
    """Start and end of each series' segment in column j; positives stack up from zero, negatives down."""
    pos = neg = 0.0
    out = []
    for row in values:
        v = row[j]
        if v >= 0:
            out.append((pos, pos + v))
            pos += v
        else:
            out.append((neg, neg + v))
            neg += v
    return out


def _stacked_vertical(cv, spec, box, labels, keys, names, values, tot, fmt, tfmt, fills, hc, hs, time, share, show_total) -> None:
    th = cv.theme
    n, m = len(labels), len(names)
    marks = K.marks(spec)
    fs_val, fs_lab, fs_leg = cv.size("value"), cv.size("label"), cv.size("legend")
    seg_size = max(cv.floor, fs_val - cv.u(2))
    mirrored = cv.rtl and not time
    direct = spec.get("legend", "auto") in ("auto", "direct") and m <= 7
    side_w = 0.0
    name_lines: list[list[str]] = []
    if direct:
        cap = box.w * 0.24
        name_lines = [cv.wrap(cv.display(nm), cap, fs_leg, max_lines=2) for nm in names]
        side_w = max(cv.measure(l, fs_leg, 600, sup=marks.get(names[k])) for k, ls in enumerate(name_lines) for l in ls) + cv.u(30)
    top = box.y
    if not direct and spec.get("legend") != "none":
        items = [{"label": nm, "color": f, "kind": "box"} for nm, f in zip(names, fills)]
        top += K.draw_legend(cv, items, box.x, box.y, box.w) + cv.u(4)
    band_w = (box.w - side_w) / n
    lab_lines = [cv.wrap(l, band_w * 0.92, fs_lab, max_lines=3 if n <= 6 else 2) for l in labels]
    every = 1
    if time and any(cv.measure(l, fs_lab) > band_w * 0.92 for l in labels):
        every = thin(n, band_w, max(cv.measure(l, fs_lab) for l in labels) + cv.u(14))
        lab_lines = [[l] for l in labels]
    lab_h = max(cv.block_height(len(ls), fs_lab) for ls in lab_lines)
    head = (fs_val + cv.u(12)) if show_total else cv.u(6)
    ext = [_stack_extents(values, j) for j in range(n)]
    hi = max(max(e[1] for e in col) for col in ext)
    lo = min(min(min(e) for e in col) for col in ext)
    neg_pad = cv.u(8) if lo < 0 else 0.0
    whole = ""
    whole_w = 0.0
    if share and show_total:
        whole = cv.display(str(spec.get("total_label") or cv.word("total")))
        whole_w = min(cv.kicker_width(whole), box.w * 0.2) + cv.u(14)
        band_w = (box.w - side_w - whole_w) / n
        lab_lines = [cv.wrap(l, band_w * 0.92, fs_lab, max_lines=3 if n <= 6 else 2) for l in labels]
        lab_h = max(cv.block_height(len(ls), fs_lab) for ls in lab_lines)
    left_pad = (side_w if (mirrored and direct) else 0.0) + (whole_w if not mirrored else 0.0)
    plot = K.Box(box.x + left_pad, top + head, box.w - side_w - whole_w, box.bottom - top - head - lab_h - cv.u(14) - neg_pad)
    if whole:
        wx = (plot.right + whole_w) if mirrored else (plot.x - whole_w)
        cv.kicker(wx, plot.y - cv.u(10) - fs_val * 0.36, whole, align="right" if mirrored else "left", valign="middle")
    axis = K.value_axis(min(lo, 0.0), 100.0 if share else hi, plot.bottom, plot.y, zero=True, nice=False)
    slots = bands(n, plot.right, plot.x) if mirrored else bands(n, plot.x, plot.right)
    bar_w = min(band_w * 0.62, cv.u(150))
    gap = cv.u(2)
    y0 = axis.scale(0.0)
    last_centres: list[float] = [0.0] * m
    for j, (a, b) in enumerate(slots):
        cx = (a + b) / 2.0
        cat_hot = keys[j] in hc
        for k in range(m):
            v0, v1 = ext[j][k]
            if v0 == v1:
                last_centres[k] = axis.scale(v0)
                continue
            ya, yb = axis.scale(v0), axis.scale(v1)
            y_top, y_bot = min(ya, yb), max(ya, yb)
            height = max(0.0, (y_bot - y_top) - gap)
            hot = names[k] in hs and (not hc or cat_hot)
            fill = th.accent if hot else (fills[k] if names[k] not in hs else th.neutral[1])
            cv.rect(cx - bar_w / 2.0, y_top + (gap if v1 < 0 else 0.0), bar_w, height, fill)
            last_centres[k] = (y_top + y_bot) / 2.0
            label = fmt(values[k][j])
            if height >= seg_size + cv.u(6) and cv.measure(label, seg_size, 600) + cv.u(10) <= bar_w:
                cv.text(cx, (y_top + y_bot) / 2.0 - (gap / 2.0 if v1 >= 0 else -gap / 2.0), label, size=seg_size, weight=600 if hot else 500,
                        fill=th.ink_on(fill), align="center", valign="middle")
        if show_total:
            ttop = axis.scale(max(e[1] for e in ext[j]))
            cv.text(cx, ttop - cv.u(10), tfmt(tot[j]), size=fs_val, weight=600, fill=th.accent_text if cat_hot else th.title, align="center")
        if j % every == 0:
            cv.text_lines(cx, plot.bottom + neg_pad + cv.u(14), lab_lines[j], size=fs_lab, weight=600 if cat_hot else 500,
                          fill=th.title if cat_hot else th.body, align="center", sup=marks.get(keys[j]))
    cv.line(plot.x, y0, plot.right, y0, th.rule_strong, sw=cv.u(1.5), layer="lines")
    if direct:
        # series names beside the last bar, each level with its own segment
        last_a, last_b = slots[-1]
        edge = (last_a + last_b) / 2.0 + (-bar_w / 2.0 if mirrored else bar_w / 2.0)
        sizes = [cv.block_height(len(ls), fs_leg) + cv.u(6) for ls in name_lines]
        spots = dodge(last_centres, sizes, plot.y - head * 0.5, plot.bottom + cv.u(6))
        for k in range(m):
            hot = names[k] in hs
            tx = (edge - cv.u(26)) if mirrored else (edge + cv.u(26))
            elbow = (edge - cv.u(18)) if mirrored else (edge + cv.u(18))
            near = (edge - cv.u(5)) if mirrored else (edge + cv.u(5))
            cv.path(f"M{_n(near)} {_n(last_centres[k])}L{_n(elbow)} {_n(spots[k])}", stroke=th.rule_strong, sw=cv.u(1), layer="grid")
            cv.text_lines(tx, spots[k], name_lines[k], size=fs_leg, weight=600 if hot else 500,
                          fill=th.accent_text if hot else th.body, align="right" if mirrored else "left", valign="middle", sup=marks.get(names[k]))


def _n(value: float) -> str:
    from .canvas import num

    return num(value)


def _stacked_horizontal(cv, spec, box, labels, keys, names, values, tot, fmt, tfmt, fills, hc, hs, time, share, show_total) -> None:
    th = cv.theme
    n, m = len(labels), len(names)
    marks = K.marks(spec)
    fs_val, fs_lab, fs_leg = cv.size("value"), cv.size("label"), cv.size("legend")
    seg_size = max(cv.floor, fs_val - cv.u(2))
    top = box.y
    if spec.get("legend") != "none":
        items = [{"label": nm, "color": f, "kind": "box"} for nm, f in zip(names, fills)]
        top += K.draw_legend(cv, items, box.x, box.y, box.w) + cv.u(6)
    row_h = (box.bottom - top) / n
    while fs_lab > cv.floor and row_h < fs_lab * 1.25:
        fs_lab -= 1.0
    thick = min(row_h * 0.62, cv.u(46))
    max_lines = 2 if row_h >= cv.block_height(2, fs_lab) + cv.u(4) else 1
    col_max = box.w * 0.34
    lab_lines = [cv.wrap(l, col_max, fs_lab, max_lines=max_lines) for l in labels]
    col_w = max(cv.measure(line, fs_lab, 600, sup=marks.get(keys[j])) for j, ls in enumerate(lab_lines) for line in ls)
    total_w = (max(cv.measure(tfmt(t), fs_val, 600) for t in tot) + cv.u(12)) if show_total else cv.u(4)
    ext = [_stack_extents(values, j) for j in range(n)]
    hi = max(max(e[1] for e in col) for col in ext)
    lo = min(min(min(e) for e in col) for col in ext)
    span0, span1 = col_w + cv.u(16), box.w - total_w
    axis = K.value_axis(min(lo, 0.0), 100.0 if share else hi, span0, span1, zero=True, nice=False)
    X = (lambda t: box.right - t) if cv.rtl else (lambda t: box.x + t)
    gap = cv.u(2)
    z = axis.scale(0.0)
    for j in range(n):
        cy = top + row_h * (j + 0.5)
        cat_hot = keys[j] in hc
        cv.text_lines(X(0.0), cy, lab_lines[j], size=fs_lab, weight=600 if cat_hot else 500, fill=th.title if cat_hot else th.body,
                      align=cv.start, valign="middle", sup=marks.get(keys[j]))
        for k in range(m):
            v0, v1 = ext[j][k]
            if v0 == v1:
                continue
            t0, t1 = axis.scale(min(v0, v1)), axis.scale(max(v0, v1))
            length = max(0.0, (t1 - t0) - gap)
            hot = names[k] in hs and (not hc or cat_hot)
            fill = th.accent if hot else (fills[k] if names[k] not in hs else th.neutral[1])
            xa, xb = X(t0), X(t0 + length)
            cv.rect(min(xa, xb), cy - thick / 2.0, abs(xb - xa), thick, fill)
            label = fmt(values[k][j])
            if length >= cv.measure(label, seg_size, 600) + cv.u(12) and thick >= seg_size + cv.u(4):
                cv.text((xa + xb) / 2.0, cy, label, size=seg_size, weight=600 if hot else 500, fill=th.ink_on(fill), align="center", valign="middle")
        if show_total:
            tip = axis.scale(max(e[1] for e in ext[j])) + cv.u(10)
            cv.text(X(tip), cy, tfmt(tot[j]), size=fs_val, weight=600, fill=th.accent_text if cat_hot else th.title, align=cv.start, valign="middle")
    cv.line(X(z), top, X(z), top + row_h * n, th.rule_strong, sw=cv.u(1.5), layer="lines")
