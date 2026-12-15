"""Range (dumbbell): two values per group, before and after or low and high, with an optional central value."""

from __future__ import annotations

from . import common as K
from .canvas import Canvas
from .numfmt import make_format
from .scales import Linear, nice_ticks


def render_range(cv: Canvas, spec: dict, box: K.Box) -> None:
    th = cv.theme
    cats = K.categories(spec)
    sers = K.series(spec)
    a, b = sers[0], sers[1]
    c = sers[2] if len(sers) > 2 else None
    names = [s["name"] for s in sers]
    n = len(cats)
    hc, hs = K.highlights(spec, cats, names)
    if not hs and spec.get("highlight") is not False:
        hs = {c["name"]} if c else {b["name"]}
    key = (c or b)["values"]
    order = K.sort_order(spec, cats, [v if v is not None else float("-inf") for v in key])
    values = [v for s in sers for v in s["values"] if v is not None]
    fmt = make_format(values, spec, cv.lang, cv.numerals)
    marks = K.marks(spec)
    fs_val, fs_lab, fs_tick = cv.size("value"), cv.size("label"), cv.size("tick")
    show_axis = spec.get("axis") is True

    def tone(name: str, cat: str, default: str) -> str:
        if name in hs and (not hc or cat in hc):
            return th.accent
        return default

    # ---- the end column: the change from first to second, or the central value
    diff_mode = spec.get("difference")
    end_texts: list[str] = [""] * n
    end_head = ""
    if c is not None:
        end_texts = [fmt(v) if v is not None else "" for v in c["values"]]
        end_head = cv.display(c["name"])
    elif diff_mode:
        dvals = [(y - x) if (x is not None and y is not None) else None for x, y in zip(a["values"], b["values"])]
        if str(diff_mode).lower() in ("pct", "percent"):
            pv = [(d / abs(x) * 100.0) if (d is not None and x) else None for d, x in zip(dvals, a["values"])]
            dfmt = make_format([v for v in pv if v is not None], {"value_format": "percent"}, cv.lang, cv.numerals)
            end_texts = [dfmt(v, sign=True) if v is not None else "" for v in pv]
        else:
            points = fmt.kind in ("percent", "share")   # a change between two percentages is in points, not per cent
            dfmt = make_format([v for v in dvals if v is not None] + values, {"value_format": {"kind": "number", "decimals": fmt.decimals}} if points else spec,
                               cv.lang, cv.numerals)
            end_texts = [dfmt(v, sign=True) if v is not None else "" for v in dvals]
        end_head = cv.display(str(spec.get("difference_label") or cv.word("change")))
    end_w = 0.0
    if any(end_texts):
        end_w = max(max(cv.measure(t, fs_val, 600) for t in end_texts), cv.kicker_width(end_head, fs_tick)) + cv.u(26)

    head = fs_tick + cv.u(20)
    axis_h = (fs_tick + cv.u(18)) if show_axis else 0.0
    y0 = box.y + head
    row_h = (box.bottom - axis_h - y0) / n
    while fs_lab > cv.floor and row_h < fs_lab * 1.25:
        fs_lab -= 1.0
    max_lines = 2 if row_h >= cv.block_height(2, fs_lab) + cv.u(4) else 1
    lab_lines = [cv.wrap(cv.display(cat), box.w * 0.3, fs_lab, max_lines=max_lines) for cat in cats]
    col_w = max(cv.measure(line, fs_lab, 600, sup=marks.get(cats[i])) for i, ls in enumerate(lab_lines) for line in ls)
    val_w = max(cv.measure(fmt(v), fs_val, 600) for v in values) + cv.u(22)
    gap = cv.u(14)
    if cv.rtl:
        x0, x1 = box.x + end_w + val_w, box.right - col_w - gap - val_w
        label_x, end_x = box.right, box.x
    else:
        x0, x1 = box.x + col_w + gap + val_w, box.right - end_w - val_w
        label_x, end_x = box.x, box.right
    vmin, vmax = min(values), max(values)
    zero = spec.get("zero")
    if zero is None:
        zero = (vmin >= 0 and vmin <= 0.5 * vmax) or (vmax <= 0 and vmax >= 0.5 * vmin)
    lo, hi = (min(vmin, 0.0), max(vmax, 0.0)) if zero else (vmin, vmax)
    if hi == lo:
        hi = lo + 1.0
    if show_axis:
        ticks, step = nice_ticks(lo, hi, 5)
        lo, hi = ticks[0], ticks[-1]
    scale = Linear(lo, hi, x0, x1)
    bottom = y0 + row_h * n
    if show_axis:
        for t in ticks:
            x = scale(t)
            cv.line(x, y0, x, bottom, th.rule_strong if abs(t) < 1e-12 else th.rule)
            cv.text(x, bottom + cv.u(10), fmt.tick(t, step), size=fs_tick, weight=400, family="mono", fill=th.label, align="center", valign="top")
    elif lo < 0 < hi:
        cv.line(scale(0.0), y0, scale(0.0), bottom, th.rule_strong, sw=cv.u(1.2))
    r = min(cv.u(9), row_h * 0.24)
    first_marks: list[tuple[float, str, bool]] = []
    for j, i in enumerate(order):
        cy = y0 + row_h * (j + 0.5)
        cat = cats[i]
        row_hot = cat in hc
        cv.text_lines(label_x, cy, lab_lines[i], size=fs_lab, weight=600 if row_hot else 500, fill=th.title if row_hot else th.body,
                      align=cv.start, valign="middle", sup=marks.get(cat))
        cv.line(x0 - val_w + cv.u(8), cy, x1 + val_w - cv.u(8), cy, th.rule)
        va, vb = a["values"][i], b["values"][i]
        pts = [(v, s) for v, s in ((va, a), (vb, b)) if v is not None]
        if len(pts) == 2:
            xa, xb = scale(va), scale(vb)
            if c is not None:
                cv.rect(min(xa, xb), cy - cv.u(5), abs(xb - xa), cv.u(10), th.neutral[3])
            else:
                cv.line(xa, cy, xb, cy, th.neutral[4] if th.name == "obsidian" else th.neutral[3], sw=cv.u(4), layer="marks")
        left = min(pts, key=lambda p: p[0]) if pts else None
        for v, s in pts:
            x = scale(v)
            is_a = s is a
            fill = tone(s["name"], cat, th.neutral[2] if is_a else (th.neutral[0] if th.name == "obsidian" else th.neutral[1]))
            strong = fill == th.accent
            if c is None:
                cv.circle(x, cy, r, fill, stroke=cv.surface, sw=cv.u(2))
            on_left = (v, s) == left and len(pts) == 2 or (len(pts) == 1 and False)
            if len(pts) == 2 and va == vb:
                on_left = is_a
            color = th.accent_text if strong else (th.label if c is not None else th.body)
            cv.text(x + (-(r + cv.u(8)) if on_left else (r + cv.u(8))), cy, fmt(v), size=fs_val if c is None else fs_val - cv.u(2),
                    weight=600 if strong else 500, fill=color, align="right" if on_left else "left", valign="middle")
            if j == 0:
                first_marks.append((x, s["name"], strong))
        if c is not None and c["values"][i] is not None:
            xc = scale(c["values"][i])
            fill = tone(c["name"], cat, th.title)
            cv.diamond(xc, cy, r * 1.25, fill, stroke=cv.surface, sw=cv.u(2))
        if end_texts[i]:
            strong = (c is not None and tone(c["name"], cat, "") == th.accent)
            cv.text(end_x, cy, end_texts[i], size=fs_val, weight=600, fill=th.accent_text if strong else th.title, align=cv.end, valign="middle")
    if end_head:
        cv.kicker(end_x, box.y + fs_tick / 2.0 + cv.u(2), end_head, size=fs_tick, align=cv.end, valign="middle")
    # ---- name the two series on the first row when their names fit side by side; otherwise a key
    ky = box.y + fs_tick / 2.0 + cv.u(2)
    fits = len(first_marks) == 2 and c is None
    if fits:
        (xa, na, sa), (xb, nb, sb) = sorted(first_marks)
        wa, wb = cv.kicker_width(cv.display(na), fs_tick), cv.kicker_width(cv.display(nb), fs_tick)
        ca = min(max(xa, x0 - val_w + wa / 2.0), x1 + val_w - wa / 2.0)
        cb = min(max(xb, x0 - val_w + wb / 2.0), x1 + val_w - wb / 2.0)
        fits = cb - ca >= (wa + wb) / 2.0 + cv.u(18)
        if fits:
            cv.kicker(ca, ky, cv.display(na), size=fs_tick, fill=th.accent_text if sa else th.label, align="center", valign="middle")
            cv.kicker(cb, ky, cv.display(nb), size=fs_tick, fill=th.accent_text if sb else th.label, align="center", valign="middle")
    if not fits:
        if c is not None:
            items = [{"label": f"{a['name']} {cv.word('to')} {b['name']}", "color": th.neutral[3], "kind": "box"}]
        else:
            items = [{"label": a["name"], "color": tone(a["name"], "", th.neutral[2]), "kind": "dot"},
                     {"label": b["name"], "color": th.accent if b["name"] in hs else th.neutral[0], "kind": "dot"}]
        lx = box.x if cv.rtl else x0 - val_w
        K.draw_legend(cv, items, lx, box.y - cv.u(4), (box.right - col_w - gap - lx) if cv.rtl else (box.right - end_w - lx))
