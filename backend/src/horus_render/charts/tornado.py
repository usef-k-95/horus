"""Tornado: how far the result moves when one assumption at a time is set to its low and to its high value."""

from __future__ import annotations

from . import annotate as A
from . import color as C
from . import common as K
from .canvas import Canvas, num
from .layout import dodge
from .numfmt import make_format
from .scales import Linear


def render_tornado(cv: Canvas, spec: dict, box: K.Box) -> None:
    th = cv.theme
    cats = K.categories(spec)
    sers = K.series(spec)
    low, high = sers[0], sers[1]
    n = len(cats)
    pairs = [(low["values"][i], high["values"][i]) for i in range(n)]
    base = K.as_number(spec.get("base"))
    if base is None:
        mids = sorted((a + b) / 2.0 for a, b in pairs if a is not None and b is not None)
        base = mids[len(mids) // 2] if mids else 0.0
    spans = [abs((b if b is not None else base) - (a if a is not None else base)) for a, b in pairs]
    mode = str(spec.get("sort", "desc") or "desc").lower()
    order = K.sort_order({"sort": "desc" if mode == "auto" else mode}, cats, spans, default="desc")
    wanted = spec.get("highlight")
    if wanted is False:
        hot: set[str] = set()
    elif wanted:
        hot = set(K.names(wanted)) & set(cats)
    else:
        hot = {cats[order[0]]} if order else set()
    values = [v for pair in pairs for v in pair if v is not None] + [base]
    fmt = make_format(values, spec, cv.lang, cv.numerals)
    refs = [(K.as_number(r.get("value")), cv.display(str(r.get("label") or fmt(K.as_number(r.get("value")))))) for r in A.of_type(spec, "line")
            if K.as_number(r.get("value")) is not None]
    marks = K.marks(spec)
    fs_val, fs_lab, fs_note, fs_sub = cv.size("value"), cv.size("label"), cv.size("annotation"), cv.size("tick")
    tone_low, tone_high = th.neutral[3], th.neutral[1]
    dim = C.mix(th.accent, cv.surface, 0.5 if th.name == "obsidian" else 0.42)

    top = box.y
    if spec.get("legend") != "none":
        top += K.draw_legend(cv, [{"label": low["name"], "color": tone_low, "kind": "box"}, {"label": high["name"], "color": tone_high, "kind": "box"}],
                             box.x, top, box.w)
    head = fs_note + cv.u(16)
    foot = 0.0
    y0 = top + head
    row_h = (box.bottom - foot - y0) / n
    # the range of each assumption, when the series carry it: "55% to 85%"
    in_low, in_high = low["raw"].get("labels"), high["raw"].get("labels")
    subs = [""] * n
    if isinstance(in_low, list) and isinstance(in_high, list) and len(in_low) == n and len(in_high) == n:
        subs = [cv.display(f"{in_low[i]} {cv.word('to')} {in_high[i]}") for i in range(n)]
    has_sub = any(subs)
    need = (fs_sub + cv.u(5)) if has_sub else 0.0
    while fs_lab > cv.floor and row_h < fs_lab * 1.25 + need:
        fs_lab -= 1.0
    max_lines = 2 if row_h >= cv.block_height(2, fs_lab) + need + cv.u(6) else 1
    lab_lines = [cv.wrap(cv.display(c), box.w * 0.32, fs_lab, max_lines=max_lines) for c in cats]
    col_w = max([cv.measure(line, fs_lab, 600, sup=marks.get(cats[i])) for i, ls in enumerate(lab_lines) for line in ls]
                + [cv.measure(s, fs_sub, 400) for s in subs if s])
    val_w = max(cv.measure(fmt(v), fs_val, 600) for v in values) + cv.u(12)
    gap = cv.u(18)
    if cv.rtl:
        x0, x1 = box.x + val_w, box.right - col_w - gap - val_w
        label_x = box.right
    else:
        x0, x1 = box.x + col_w + gap + val_w, box.right - val_w
        label_x = box.x
    lo = min(values + [r[0] for r in refs])
    hi = max(values + [r[0] for r in refs])
    if hi == lo:
        hi = lo + 1.0
    scale = Linear(lo, hi, x0, x1)
    thick = min(row_h * 0.58, cv.u(40))
    xb = scale(base)
    for j, i in enumerate(order):
        cy = y0 + row_h * (j + 0.5)
        is_hot = cats[i] in hot
        block = cv.block_height(len(lab_lines[i]), fs_lab) + (need if subs[i] else 0.0)
        ty = cy - block / 2.0
        cv.text_lines(label_x, ty, lab_lines[i], size=fs_lab, weight=600 if is_hot else 500, fill=th.title if is_hot else th.body,
                      align=cv.start, valign="top", sup=marks.get(cats[i]))
        if subs[i]:
            cv.text(label_x, ty + cv.block_height(len(lab_lines[i]), fs_lab) + cv.u(5) + fs_sub / 2.0, subs[i], size=fs_sub, weight=400,
                    fill=th.label, align=cv.start, valign="middle")
        a, b = pairs[i]
        ends = []
        for value, tone, hot_tone in ((a, tone_low, dim), (b, tone_high, th.accent)):
            if value is None:
                continue
            xv = scale(value)
            cv.rect(min(xb, xv), cy - thick / 2.0, abs(xv - xb), thick, hot_tone if is_hot else tone)
            ends.append((value, xv))
        same_side = len(ends) == 2 and (ends[0][0] - base) * (ends[1][0] - base) > 0
        for value, xv in ends:
            if same_side and abs(value - base) < max(abs(e[0] - base) for e in ends):
                continue
            right = value >= base
            cv.text(xv + (cv.u(10) if right else -cv.u(10)), cy, fmt(value), size=fs_val, weight=600 if is_hot else 500,
                    fill=th.accent_text if is_hot else th.body, align="left" if right else "right", valign="middle")
    bottom = y0 + row_h * n
    cv.line(xb, y0 - cv.u(4), xb, bottom, th.title, sw=cv.u(1.5), layer="lines")
    # the base case and any reference value are named on one row above the bars, kept apart
    heads = [(xb, f"{cv.word('base')}: {fmt(base)}", True)] + [(scale(value), text, False) for value, text in refs]
    widths = [cv.measure(text, fs_note, 600) + cv.u(26) for _, text, _ in heads]
    spots = dodge([x for x, _, _ in heads], widths, box.x, box.right)
    for (x, text, strong), spot in zip(heads, spots):
        if not strong:
            cv.line(x, y0 - cv.u(4), x, bottom, th.label, sw=cv.u(1.5), dash=f"{num(cv.u(6))} {num(cv.u(5))}", layer="notes")
        cv.text(spot, y0 - cv.u(12), text, size=fs_note, weight=600 if strong else 500, fill=th.title if strong else th.label, align="center", layer="notes")
