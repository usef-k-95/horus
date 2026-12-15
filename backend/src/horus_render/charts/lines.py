"""Line exhibits: one or several series over time, labelled at the line end, with an optional uncertainty band (fan chart)."""

from __future__ import annotations

from . import annotate as A
from . import common as K
from .canvas import Canvas, num
from .layout import dodge
from .numfmt import make_format
from .scales import Linear, thin

_LINE_PICKS = {1: (2,), 2: (1, 3), 3: (0, 2, 3), 4: (0, 1, 2, 3)}


def _colors(cv: Canvas, spec: dict, names: list[str], hs: set[str]) -> list[str]:
    th = cv.theme
    if len(names) == 1:
        return [th.context if spec.get("highlight") is False else th.accent]
    if not hs and str(spec.get("palette", "categorical")).lower() == "categorical" and len(names) <= len(th.categorical):
        return list(th.categorical[: len(names)])
    others = [n for n in names if n not in hs]
    picks = _LINE_PICKS.get(len(others)) or tuple(i % 4 for i in range(len(others)))
    ramp = iter(th.neutral[i] for i in picks)
    return [th.accent if n in hs else next(ramp) for n in names]


# Dash patterns (in canvas units) for lines of equal standing, in the order of their colours: with
# gold and neutrals only, a series must differ by more than colour to stay legible in print.
_PATTERNS = (None, (10, 6), (2.5, 6), (12, 5, 2.5, 5))


def _segments(points: list[tuple[float, float] | None]) -> list[list[tuple[float, float]]]:
    out, run = [], []
    for p in points:
        if p is None:
            if run:
                out.append(run)
            run = []
        else:
            run.append(p)
    if run:
        out.append(run)
    return out


def _path(points: list[tuple[float, float]]) -> str:
    return "M" + "L".join(f"{num(x)} {num(y)}" for x, y in points)


def _axis(vmin: float, vmax: float, r0: float, r1: float, zero: bool, target: int) -> K.Axis:
    """A value axis whose low end is a round value and whose high end is the data plus a little air,
    rounded up to the next gridline only when that gridline is close."""
    full = K.value_axis(vmin, vmax, r0, r1, zero=zero, target=target, pad=0.0)
    span = full.high - full.low
    top = max(vmax, 0.0 if zero else vmax) + span * 0.04
    if full.high - top <= span * 0.12 or len([t for t in full.ticks if t <= top + 1e-9]) < 3:
        return full
    ticks = [t for t in full.ticks if t <= top + 1e-9]
    return K.Axis(Linear(full.low, top, r0, r1), ticks, full.step, full.low, top)


def render_line(cv: Canvas, spec: dict, box: K.Box) -> None:
    th = cv.theme
    cats = K.categories(spec)
    sers = K.series(spec)
    n = len(cats)
    names = [s["name"] for s in sers]
    _, hs = K.highlights(spec, cats, names)
    if len(sers) > 1 and not hs:
        wanted = set(K.names(spec.get("highlight")))
        hs = {nm for nm in names if nm in wanted}
    colors = _colors(cv, spec, names, hs)
    hot = [(len(sers) == 1 and spec.get("highlight") is not False) or (nm in hs) for nm in names]
    marks = K.marks(spec)
    bands_spec = [b for b in (spec.get("bands") or []) if isinstance(b, dict) and isinstance(b.get("low"), list) and isinstance(b.get("high"), list)]
    flat = [v for s in sers for v in s["values"] if v is not None]
    for band in bands_spec:
        flat += [v for v in (K.as_number(x) for x in band["low"] + band["high"]) if v is not None]
    fmt = make_format([v for s in sers for v in s["values"] if v is not None], spec, cv.lang, cv.numerals)
    refs, _ = A.reference_lines(cv, spec, fmt, box.w * 0.3)
    flat += [r["value"] for r in refs]
    vmin, vmax = min(flat), max(flat)
    zero = spec.get("zero")
    if zero is None:
        zero = (vmin >= 0 and vmin <= 0.6 * vmax) or (vmax <= 0 and vmax >= 0.6 * vmin)
    fs_tick, fs_end = cv.size("tick"), cv.size("legend")
    label_mode = str(spec.get("labels", "ends") or "ends").lower()

    # ---- the labels at the line ends: value, then name
    last = []
    for s in sers:
        idx = [i for i, v in enumerate(s["values"]) if v is not None]
        last.append(idx[-1] if idx else None)
    show_names = len(sers) > 1 or bool(spec.get("end_label", len(sers) > 1)) or bool(bands_spec)
    end_vals = [fmt(s["values"][i]) if (i is not None and label_mode != "none") else "" for s, i in zip(sers, last)]
    cap = box.w * (0.24 if n > 4 else 0.3)

    def end_layout(size: float, lines_max: int):
        val_w = max((cv.measure(t, size, 600) for t in end_vals), default=0.0)
        gap = cv.u(10) if val_w else 0.0
        name_lines = [cv.wrap(cv.display(nm), cap, size, max_lines=lines_max) if show_names else [] for nm in names]
        name_w = max((cv.measure(l, size, 600, sup=marks.get(names[k])) for k, ls in enumerate(name_lines) for l in ls), default=0.0)
        band_lines = [cv.wrap(cv.display(str(b.get("name") or b.get("label") or "")), cap + val_w, size - 1, max_lines=2) for b in bands_spec]
        band_w = max((cv.measure(l, size - 1) for ls in band_lines for l in ls), default=0.0)
        return val_w, gap, name_lines, max(val_w + gap + name_w, band_w), band_lines

    val_w, vgap, name_lines, col_w, band_lines = end_layout(fs_end, 2)
    events = A.of_type(spec, "event")
    regions = A.of_type(spec, "region")
    top = box.y + ((cv.size("annotation") + cv.u(14)) if (events or any(r.get("label") for r in regions)) else cv.u(8))
    x_lab_h = fs_tick + cv.u(16)
    lead = cv.u(22)
    plot_y1 = box.bottom - x_lab_h
    axis = _axis(vmin, vmax, plot_y1, top, bool(zero), 5 if (plot_y1 - top) > cv.u(260) else 4)
    tick_w = K.tick_label_width(cv, axis, fmt) + cv.u(12)
    plot = K.Box(box.x + tick_w, top, box.w - tick_w - (lead + col_w if col_w else cv.u(10)), plot_y1 - top)
    # shrink the end labels until they fit the height of the plot
    need = sum(cv.block_height(max(1, len(ls)), fs_end) + cv.u(8) for ls in name_lines)
    while need > plot.h + cv.u(20) and fs_end > cv.floor:
        fs_end -= 1.0
        val_w, vgap, name_lines, col_w, band_lines = end_layout(fs_end, 2 if fs_end > cv.floor else 1)
        need = sum(cv.block_height(max(1, len(ls)), fs_end) + cv.u(8) for ls in name_lines)
        plot = K.Box(box.x + tick_w, top, box.w - tick_w - (lead + col_w if col_w else cv.u(10)), plot_y1 - top)

    # ---- x positions: time runs left to right in both languages
    xnum = spec.get("x") if isinstance(spec.get("x"), list) and len(spec.get("x")) == n else None
    inner = cv.u(8)
    if xnum and all(K.as_number(v) is not None for v in xnum) and max(xnum) > min(xnum):
        xs_scale = Linear(min(xnum), max(xnum), plot.x + inner, plot.right - inner)
        xs = [xs_scale(v) for v in xnum]
    elif n > 1:
        xs = [plot.x + inner + i * (plot.w - 2 * inner) / (n - 1) for i in range(n)]
    else:
        xs = [plot.cx]
    index = {c: i for i, c in enumerate(cats)}

    # ---- grid and axes
    for t in axis.ticks:
        y = axis.scale(t)
        zero_line = abs(t) < 1e-12
        cv.line(plot.x, y, plot.right, y, th.rule_strong if zero_line else th.rule, sw=cv.u(1.5) if zero_line else 1.0)
        cv.text(plot.x - cv.u(12), y, fmt.tick(t, axis.step), size=fs_tick, weight=400, family="mono", fill=th.label, align="right", valign="middle")
    shown = [cv.display(c) for c in cats]
    slot = (plot.w - 2 * inner) / max(1, n - 1)
    every = thin(n, slot, max(cv.measure(l, fs_tick, 400, "mono") for l in shown) + cv.u(18))
    for i, label in enumerate(shown):
        if (n - 1 - i) % every:
            continue
        w = cv.measure(label, fs_tick, 400, "mono")
        x = min(max(xs[i], box.x + w / 2.0), box.right - w / 2.0)
        cv.text(x, plot.bottom + cv.u(12), label, size=fs_tick, weight=400, family="mono", fill=th.label, align="center", valign="top")

    # ---- regions and events
    for region in regions:
        a, b = index.get(str(region.get("from"))), index.get(str(region.get("to")))
        if a is None or b is None:
            continue
        x0, x1 = sorted((xs[a], xs[b]))
        cv.rect(x0, plot.y, x1 - x0, plot.h, th.track, layer="back", opacity=0.55)
        if region.get("label"):
            cv.kicker((x0 + x1) / 2.0, plot.y - cv.u(9), cv.display(region["label"]), align="center")
    for event in events:
        i = index.get(str(event.get("at")))
        if i is None:
            continue
        cv.line(xs[i], plot.y, xs[i], plot.bottom, th.label, sw=cv.u(1.2), dash=f"{num(cv.u(4))} {num(cv.u(4))}", layer="grid")
        label = cv.display(str(event.get("label") or cats[i]))
        size = cv.size("annotation")
        w = cv.measure(label, size)
        x = min(max(xs[i], plot.x + w / 2.0), plot.right - w / 2.0)
        cv.text(x, plot.y - cv.u(9), label, size=size, weight=500, fill=th.body, align="center", layer="notes")

    # ---- uncertainty bands (widest first, so the inner band reads stronger)
    spans = []
    for band in bands_spec:
        low = [K.as_number(v) for v in band["low"]] + [None] * n
        high = [K.as_number(v) for v in band["high"]] + [None] * n
        pts = [(xs[i], axis.scale(high[i]), axis.scale(low[i])) for i in range(n) if low[i] is not None and high[i] is not None]
        width = sum(abs(p[2] - p[1]) for p in pts) / max(1, len(pts))
        owner = str(band.get("series", ""))
        color = colors[names.index(owner)] if owner in names else (colors[hot.index(True)] if True in hot else colors[0])
        spans.append((width, pts, color, band))
    order = sorted(range(len(spans)), key=lambda i: -spans[i][0])
    for rank, i in enumerate(order):
        _, pts, color, band = spans[i]
        if len(pts) < 2:
            continue
        d = _path([(x, hi) for x, hi, _ in pts]) + "L" + "L".join(f"{num(x)} {num(lo)}" for x, _, lo in reversed(pts)) + "Z"
        cv.path(d, fill=color, stroke=None, layer="areas", fill_opacity=round(th.wash_opacity * (1.25 + 1.15 * rank), 3))

    # ---- lines
    forecast = index.get(str(spec.get("forecast_from"))) if spec.get("forecast_from") is not None else None
    dense = n > 14
    ends: list[tuple[float, float] | None] = []
    def _user_dashed(ser: dict) -> bool:
        return bool(ser["raw"].get("dash")) or str(ser["raw"].get("style", "")).lower() in ("dash", "dashed")

    # a series the spec dashes itself (the counterfactual) is dotted; the others take the patterns in turn
    rank = {k: r for r, k in enumerate(k for k in range(len(sers)) if (not hot[k] or not hs) and not _user_dashed(sers[k]))} if len(sers) > 1 else {}
    for k, s in enumerate(sers):
        pts = [(xs[i], axis.scale(v)) if v is not None else None for i, v in enumerate(s["values"])]
        width = cv.u(3.2) if hot[k] else cv.u(2.2)
        dashed = _user_dashed(s)
        dash = f"{num(cv.u(3))} {num(cv.u(5))}"
        pattern = _PATTERNS[rank.get(k, 0) % len(_PATTERNS)]
        if pattern and not dashed:
            dashed_by_rank = " ".join(num(cv.u(v)) for v in pattern)
        else:
            dashed_by_rank = None
        layer = "lines"
        if forecast is not None and not dashed and 0 < forecast < n:
            solid = [p for p in pts[: forecast + 1]]
            later = [p for p in pts[forecast:]]
            for seg in _segments(solid):
                if len(seg) > 1:
                    cv.path(_path(seg), stroke=colors[k], sw=width, layer=layer)
            for seg in _segments(later):
                if len(seg) > 1:
                    cv.path(_path(seg), stroke=colors[k], sw=width, layer=layer, dash=f"{num(cv.u(7))} {num(cv.u(6))}", cap="butt")
        else:
            for seg in _segments(pts):
                if len(seg) > 1:
                    cv.path(_path(seg), stroke=colors[k], sw=width, layer=layer, dash=dash if dashed else dashed_by_rank, cap="butt" if (dashed or dashed_by_rank) else "round")
        valid = [p for p in pts if p is not None]
        if not dense and not dashed and (hot[k] or len(sers) == 1):
            for p in valid[:-1]:
                cv.circle(p[0], p[1], cv.u(4.2), colors[k], stroke=cv.surface, sw=cv.u(1.6))
        if valid:
            cv.circle(valid[-1][0], valid[-1][1], cv.u(5.4) if hot[k] else cv.u(4.4), colors[k], stroke=cv.surface, sw=cv.u(1.8))
        ends.append(valid[-1] if valid else None)
        if label_mode == "all" and (hot[k] or len(sers) == 1):
            size = cv.size("value") - cv.u(2)
            every_v = thin(n, slot, max(cv.measure(fmt(v), size, 600) for v in s["values"] if v is not None) + cv.u(10))
            for i, v in enumerate(s["values"]):
                if v is None or i == last[k] or (n - 1 - i) % every_v:
                    continue
                cv.text(xs[i], axis.scale(v) - cv.u(12), fmt(v), size=size, weight=600, fill=th.accent_text if hot[k] else th.body, align="center", halo=True)

    # ---- reference lines
    for ref in refs:
        y = axis.scale(ref["value"])
        color = th.accent if ref["emphasis"] else th.label
        cv.line(plot.x, y, plot.right, y, color, sw=cv.u(1.5), dash=f"{num(cv.u(6))} {num(cv.u(5))}", layer="notes")
        size = cv.size("annotation")
        cv.text(plot.x + cv.u(8), y - cv.u(9), " ".join(ref["lines"]), size=size, weight=500, fill=th.accent_text if ref["emphasis"] else th.label,
                align="left", halo=True, layer="notes")

    # ---- callouts on a point
    for note in A.of_type(spec, "callout"):
        i = index.get(str(note.get("at")))
        owner = str(note.get("series", names[0] if names else ""))
        if i is None or owner not in names:
            continue
        v = sers[names.index(owner)]["values"][i]
        if v is None:
            continue
        px, py = xs[i], axis.scale(v)
        size = cv.size("annotation")
        lines = cv.wrap(cv.display(str(note.get("label", ""))), plot.w * 0.3, size, max_lines=3)
        w = max(cv.measure(l, size) for l in lines)
        h = cv.block_height(len(lines), size)
        below = str(note.get("position", "above")) == "below"
        ty = py + cv.u(34) if below else py - cv.u(34) - h
        tx = min(max(px, plot.x + w / 2.0 + cv.u(4)), plot.right - w / 2.0 - cv.u(4))
        cv.line(px, py + (cv.u(9) if below else -cv.u(9)), px, ty + (-cv.u(5) if below else h + cv.u(5)), th.label, sw=cv.u(1), layer="notes")
        cv.circle(px, py, cv.u(8), "none", stroke=th.title, sw=cv.u(1.4), layer="notes")
        cv.text_lines(tx, ty, lines, size=size, weight=500, fill=th.title, align="center", halo=True, layer="notes")

    # ---- end labels, kept apart
    if not col_w:
        return
    x_col = plot.right + lead
    centres, sizes, kinds = [], [], []
    for k, end in enumerate(ends):
        if end is None:
            continue
        centres.append(end[1])
        sizes.append(max(cv.block_height(max(1, len(name_lines[k])), fs_end), fs_end) + cv.u(8))
        kinds.append(("series", k))
    for b, (_, pts, color, band) in enumerate(spans):
        if not band_lines[b] or not any(band_lines[b]) or not pts:
            continue
        x_last, hi_y, lo_y = pts[-1]
        inner_hi = min((sp[1][-1][1] for j, sp in enumerate(spans) if j != b and sp[1] and sp[0] < spans[b][0]), default=None)
        y = hi_y + cv.u(4) + (cv.size("legend") * 0.5) if inner_hi is None else (hi_y + max(hi_y, inner_hi)) / 2.0
        if inner_hi is None:
            y = (hi_y + min(e[1] for e in ends if e)) / 2.0 if any(ends) else (hi_y + lo_y) / 2.0
        centres.append(y)
        sizes.append(cv.block_height(len(band_lines[b]), fs_end - 1) + cv.u(8))
        kinds.append(("band", b))
    spots = dodge(centres, sizes, plot.y - cv.u(6), plot.bottom + cv.u(6))
    for (kind, k), spot, centre in zip(kinds, spots, centres):
        if kind == "band":
            cv.path(f"M{num(plot.right - inner + cv.u(4))} {num(centre)}L{num(x_col - cv.u(6))} {num(spot)}", stroke=th.rule_strong, sw=cv.u(1), layer="grid")
            cv.text_lines(x_col, spot, band_lines[k], size=fs_end - 1, weight=400, fill=th.label, align="left", valign="middle")
            continue
        end = ends[k]
        if abs(spot - end[1]) > cv.u(3) or end[0] < plot.right - cv.u(12):
            cv.path(f"M{num(end[0] + cv.u(8))} {num(end[1])}L{num(x_col - cv.u(6))} {num(spot)}", stroke=th.rule_strong, sw=cv.u(1), layer="grid")
        if end_vals[k]:
            cv.text(x_col + val_w, spot, end_vals[k], size=fs_end, weight=600, fill=th.accent_text if hot[k] else th.title, align="right", valign="middle")
        if name_lines[k]:
            cv.text_lines(x_col + val_w + vgap, spot, name_lines[k], size=fs_end, weight=600 if hot[k] else 500,
                          fill=th.accent_text if hot[k] else th.body, align="left", valign="middle", sup=marks.get(names[k]))
