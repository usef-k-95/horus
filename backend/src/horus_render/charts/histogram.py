"""Histogram: the spread of outcomes from a simulation, with percentile markers and the chance of a positive result."""

from __future__ import annotations

import math

from . import common as K
from .canvas import Canvas, num
from .layout import dodge
from .numfmt import make_format
from .scales import Linear, nice_step, nice_ticks


def _raw(spec: dict) -> list[float]:
    values = spec.get("values")
    if not isinstance(values, list):
        return []
    return sorted(v for v in (K.as_number(x) for x in values) if v is not None)


def _quantile(sorted_values: list[float], q: float) -> float:
    pos = (len(sorted_values) - 1) * q
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def _quantile_binned(edges: list[float], counts: list[float], q: float) -> float:
    total = sum(counts)
    if total <= 0:
        return edges[0]
    target, run = total * q, 0.0
    for i, c in enumerate(counts):
        if run + c >= target and c > 0:
            return edges[i] + (edges[i + 1] - edges[i]) * (target - run) / c
        run += c
    return edges[-1]


def bins(spec: dict) -> tuple[list[float], list[float], list[float]]:
    """Bin edges, the count in each bin and the sorted raw values (empty when the spec gives bins, not draws)."""
    raw = _raw(spec)
    threshold = threshold_of(spec, raw)
    if len(raw) >= 2:
        lo, hi = raw[0], raw[-1]
        if hi == lo:
            hi = lo + 1.0
        wanted = spec.get("bins") if isinstance(spec.get("bins"), int) and not isinstance(spec.get("bins"), bool) else None
        if wanted is None:
            iqr = _quantile(raw, 0.75) - _quantile(raw, 0.25)
            width = 2.0 * iqr / (len(raw) ** (1.0 / 3.0)) if iqr > 0 else 0.0
            wanted = int(round((hi - lo) / width)) if width > 0 else 20
        wanted = max(12, min(36, wanted))
        step = nice_step(hi - lo, wanted)
        anchor = threshold if threshold is not None else 0.0
        first = anchor + math.floor((lo - anchor) / step + 1e-9) * step
        count = max(1, int(math.ceil((hi - first) / step - 1e-9)))
        edges = [round(first + i * step, 10) for i in range(count + 1)]
        counts = [0.0] * count
        for v in raw:
            counts[min(count - 1, max(0, int((v - first) / step)))] += 1.0
        return edges, counts, raw
    source = spec.get("bins") if isinstance(spec.get("bins"), dict) else spec
    edges = [K.as_number(e) for e in (source.get("edges") or [])]
    counts = source.get("counts")
    if not isinstance(counts, list):
        sers = K.series(spec)
        counts = sers[0]["values"] if sers else []
    counts = [K.as_number(c) or 0.0 for c in counts]
    return [e for e in edges if e is not None], counts, []


def threshold_of(spec: dict, raw: list[float] | None = None) -> float | None:
    if "threshold" in spec:
        return K.as_number(spec.get("threshold"))
    if raw:
        return 0.0 if raw[0] < 0 < raw[-1] else None
    source = spec.get("bins") if isinstance(spec.get("bins"), dict) else spec
    edges = [K.as_number(e) for e in (source.get("edges") or [])]
    edges = [e for e in edges if e is not None]
    return 0.0 if edges and edges[0] < 0 < edges[-1] else None


def probability(spec: dict, edges: list[float], counts: list[float], raw: list[float], threshold: float | None) -> float | None:
    """The share of outcomes above the threshold, as a fraction."""
    given = K.as_number(spec.get("probability"))
    if given is not None:
        return given / 100.0 if given > 1.0 else given
    if threshold is None:
        return None
    if raw:
        return sum(1 for v in raw if v > threshold) / len(raw)
    total = sum(counts)
    if total <= 0:
        return None
    above = 0.0
    for i, c in enumerate(counts):
        a, b = edges[i], edges[i + 1]
        if a >= threshold:
            above += c
        elif b > threshold:
            above += c * (b - threshold) / (b - a)
    return above / total


def render_histogram(cv: Canvas, spec: dict, box: K.Box) -> None:
    th = cv.theme
    edges, counts, raw = bins(spec)
    threshold = threshold_of(spec, raw)
    prob = probability(spec, edges, counts, raw, threshold)
    fmt = make_format(edges, spec, cv.lang, cv.numerals)
    fs_tick, fs_val, fs_cap = cv.size("tick"), cv.size("value"), cv.size("legend")

    # ---- markers: given, or percentiles of the draws
    markers = []
    given = spec.get("markers")
    if isinstance(given, list):
        for m in given:
            value = K.as_number(m.get("value")) if isinstance(m, dict) else None
            if value is not None:
                markers.append({"value": value, "label": cv.display(str(m.get("label", ""))), "strong": bool(m.get("emphasis") or m.get("highlight"))})
    else:
        wanted = spec.get("percentiles", [10, 50, 90])
        for p in wanted if isinstance(wanted, list) else []:
            p = K.as_number(p)
            if p is None or not 0 <= p <= 100:
                continue
            value = _quantile(raw, p / 100.0) if raw else _quantile_binned(edges, counts, p / 100.0)
            if abs(p - 50) < 1e-9:
                label = cv.word("median")
            else:
                label = cv.display(f"المئين {p:g}" if cv.rtl else f"P{p:g}")
            markers.append({"value": value, "label": label, "strong": abs(p - 50) < 1e-9})
    mfmt = make_format([m["value"] for m in markers] + edges, spec, cv.lang, cv.numerals) if markers else fmt

    # ---- the key figure sits in a tile on the reading side
    tile_w = 0.0
    if prob is not None and spec.get("figure") is not False:
        size_fig = cv.size("figure")
        pfmt = make_format([prob * 100.0], {"value_format": "percent", "decimals": 0}, cv.lang, cv.numerals)
        figure = pfmt(prob * 100.0)
        if 0.995 <= prob < 1.0:  # whole per cents would print 100%: give the bound, never a certainty the model does not claim
            figure = ("أكثر من " if cv.lang == "ar" else ">") + pfmt(99.0)
        elif 0.0 < prob < 0.005:
            figure = ("أقل من " if cv.lang == "ar" else "<") + pfmt(1.0)
        caption = cv.display(str(spec.get("probability_label") or cv.word("probability")))
        cap_lines = cv.wrap(caption, max(box.w * 0.2, cv.u(190)), fs_cap, max_lines=4)
        inner = max(cv.measure(figure, size_fig, 600, wide=True), max(cv.measure(l, fs_cap) for l in cap_lines))
        tile_w = inner + cv.u(44)
        tx = box.right if cv.rtl else box.x
        ty = box.y + cv.u(36)
        cv.text(tx, ty, figure, size=size_fig, weight=600, wide=True, fill=th.accent_text, align=cv.start, valign="top", layer="notes")
        cv.text_lines(tx, ty + size_fig * 0.72 + cv.u(16), cap_lines, size=fs_cap, weight=500, fill=th.body, align=cv.start, valign="top", layer="notes")
        rule_x = (box.right - tile_w + cv.u(14)) if cv.rtl else (box.x + tile_w - cv.u(14))
        cv.line(rule_x, box.y + cv.u(8), rule_x, box.bottom - cv.u(8), th.rule)

    head = (fs_tick + fs_val + cv.u(26)) if markers else cv.u(10)
    axis_h = fs_tick + cv.u(22)
    px0 = box.x + (0.0 if cv.rtl else tile_w) + cv.u(8)
    px1 = box.right - (tile_w if cv.rtl else 0.0) - cv.u(8)
    plot = K.Box(px0, box.y + head, px1 - px0, box.h - head - axis_h)
    xs = Linear(edges[0], edges[-1], plot.x, plot.right)
    peak = max(counts) or 1.0
    ys = Linear(0.0, peak, plot.bottom, plot.y + cv.u(10))
    total = sum(counts) or 1.0
    if spec.get("axis") is True:
        share_fmt = make_format([peak / total * 100.0], {"value_format": "percent"}, cv.lang, cv.numerals)
        ticks, step = nice_ticks(0.0, peak / total * 100.0, 3)
        for t in ticks[1:]:
            if t > peak / total * 100.0 * 1.02:
                continue
            y = ys(t / 100.0 * total)
            cv.line(plot.x, y, plot.right, y, th.rule)
            cv.text(plot.x + cv.u(4), y - cv.u(6), share_fmt.tick(t, step), size=fs_tick, weight=400, family="mono", fill=th.label, align="left")
    for i, c in enumerate(counts):
        a, b = xs(edges[i]), xs(edges[i + 1])
        gap = cv.u(1.5) if (b - a) > cv.u(7) else 0.0
        loss = threshold is not None and edges[i + 1] <= threshold + 1e-9
        if c > 0:
            cv.rect(a + gap / 2.0, ys(c), (b - a) - gap, plot.bottom - ys(c), th.negative if loss else th.context)
    cv.line(plot.x, plot.bottom, plot.right, plot.bottom, th.rule_strong, sw=cv.u(1.5), layer="lines")
    ticks, step = nice_ticks(edges[0], edges[-1], 6 if plot.w > cv.u(560) else 4)
    ticks = [t for t in ticks if edges[0] - 1e-9 <= t <= edges[-1] + 1e-9]
    if threshold is not None and edges[0] <= threshold <= edges[-1] and all(abs(t - threshold) > step * 0.3 for t in ticks):
        ticks.append(threshold)
    for t in sorted(ticks):
        x = xs(t)
        cv.line(x, plot.bottom, x, plot.bottom + cv.u(6), th.rule_strong, sw=cv.u(1.2), layer="lines")
        label = fmt.tick(t, step)
        w = cv.measure(label, fs_tick, 400, "mono")
        cv.text(min(max(x, box.x + w / 2.0), box.right - w / 2.0), plot.bottom + cv.u(12), label, size=fs_tick, weight=400, family="mono",
                fill=th.label, align="center", valign="top")
    if threshold is not None and edges[0] < threshold < edges[-1]:
        x = xs(threshold)
        cv.line(x, plot.y + cv.u(4), x, plot.bottom, th.title, sw=cv.u(1.5), layer="lines")
    if markers:
        centres = [xs(m["value"]) for m in markers]
        widths = [max(cv.kicker_width(m["label"], fs_tick), cv.measure(mfmt(m["value"]), fs_val, 600)) + cv.u(18) for m in markers]
        spots = dodge(centres, widths, plot.x - cv.u(6), plot.right + cv.u(6))
        for m, x, spot in zip(markers, centres, spots):
            color = th.accent if m["strong"] else th.label
            cv.line(x, plot.y - cv.u(2), x, plot.bottom, color, sw=cv.u(2) if m["strong"] else cv.u(1.3),
                    dash=None if m["strong"] else f"{num(cv.u(5))} {num(cv.u(4))}", layer="notes")
            if abs(spot - x) > cv.u(2):
                cv.line(x, plot.y - cv.u(2), spot, plot.y - cv.u(8), color, sw=cv.u(1), layer="notes")
            cv.kicker(spot, box.y + fs_tick / 2.0 + cv.u(2), m["label"], size=fs_tick, fill=th.accent_text if m["strong"] else th.label, align="center", valign="middle")
            cv.text(spot, box.y + fs_tick + cv.u(8) + fs_val / 2.0, mfmt(m["value"]), size=fs_val, weight=600,
                    fill=th.accent_text if m["strong"] else th.title, align="center", valign="middle")
