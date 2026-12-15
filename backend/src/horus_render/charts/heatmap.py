"""Heat map: a table of numbers where colour shows where the values are high or low; every cell carries its value."""

from __future__ import annotations

from . import color as C
from . import common as K
from .canvas import Canvas
from .numfmt import EN_DASH, make_format


def table(spec: dict) -> tuple[list[str], list[str], list[list[float | None]]]:
    """Row names, column names and the values: from rows, cols and values, or from series (rows) over categories (columns)."""
    rows, cols, values = spec.get("rows"), spec.get("cols") or spec.get("columns"), spec.get("values")
    if isinstance(rows, list) and isinstance(cols, list) and isinstance(values, list):
        grid = [[K.as_number(v) for v in (row if isinstance(row, list) else [])] for row in values]
        return [str(r) for r in rows], [str(c) for c in cols], grid
    sers = K.series(spec)
    return [s["name"] for s in sers], K.categories(spec), [s["values"] for s in sers]


def render_heatmap(cv: Canvas, spec: dict, box: K.Box) -> None:
    th = cv.theme
    rows, cols, grid = table(spec)
    nr, nc = len(rows), len(cols)
    grid = [list(row) + [None] * (nc - len(row)) for row in grid]
    flat = [v for row in grid for v in row if v is not None]
    fmt = make_format(flat, spec, cv.lang, cv.numerals)
    given = spec.get("labels") if isinstance(spec.get("labels"), list) else None
    texts = []
    for i in range(nr):
        line = []
        for j in range(nc):
            v = grid[i][j]
            override = given[i][j] if (given and i < len(given) and isinstance(given[i], list) and j < len(given[i])) else None
            line.append(cv.display(str(override)) if override not in (None, "") else (fmt(v) if v is not None else EN_DASH))
        texts.append(line)
    kind = str(spec.get("scale", "auto") or "auto").lower()
    lo, hi = (min(flat), max(flat)) if flat else (0.0, 1.0)
    mid = K.as_number(spec.get("midpoint")) or 0.0
    if kind == "auto":
        kind = "diverging" if lo < mid < hi else "sequential"
    reverse = bool(spec.get("reverse"))
    reach = max(hi - mid, mid - lo) or 1.0

    def fill_of(value: float | None) -> str:
        if value is None:
            return th.track
        if kind == "none":
            return th.track
        if kind == "diverging":
            t = max(-1.0, min(1.0, (value - mid) / reach))
            if reverse:
                t = -t
            return C.mix(th.diverging_mid, th.diverging_positive[-1] if t >= 0 else th.diverging_negative[0], abs(t))
        t = (value - lo) / (hi - lo) if hi > lo else 1.0
        if reverse:
            t = 1.0 - t
        pos = t * (len(th.sequential) - 1)
        i = min(int(pos), len(th.sequential) - 2)
        return C.mix(th.sequential[i], th.sequential[i + 1], pos - i)

    raw = spec.get("highlight")
    if isinstance(raw, dict):
        hot_rows, hot_cols = set(K.names(raw.get("row") or raw.get("rows"))), set(K.names(raw.get("col") or raw.get("cols") or raw.get("column")))
    else:
        hot_rows, hot_cols = set(K.names(raw)) & set(rows), set(K.names(raw)) & set(cols) - set(rows)
    marks = K.marks(spec)
    time = bool(spec["time_axis"]) if "time_axis" in spec else K.is_time(cols)
    mirrored = cv.rtl and not time
    fs_lab, fs_val, fs_head = cv.size("label"), cv.size("value"), cv.size("legend")
    gap = cv.u(16)
    lab_lines = [cv.wrap(cv.display(r), box.w * 0.26, fs_lab, max_lines=2) for r in rows]
    col_w = max(cv.measure(line, fs_lab, 600, sup=marks.get(rows[i])) for i, ls in enumerate(lab_lines) for line in ls)
    grid_w = box.w - col_w - gap
    cell_w = grid_w / nc
    head_lines = [cv.wrap(cv.display(c), cell_w - cv.u(10), fs_head, max_lines=3) for c in cols]
    head_h = max(cv.block_height(len(ls), fs_head) for ls in head_lines) + cv.u(14)
    cell_h = min((box.h - head_h) / nr, cv.u(76))
    while fs_lab > cv.floor and cell_h < fs_lab * 1.3:
        fs_lab -= 1.0
    size = K.fit_size(cv, [t for line in texts for t in line], cell_w - cv.u(12), fs_val, 600)
    if size is not None and cell_h < size * 1.25:
        size = None
    gx0 = box.x if cv.rtl else box.x + col_w + gap
    label_x = box.right if cv.rtl else box.x
    y0 = box.y + head_h
    pad = cv.u(1.5)

    def col_x(j: int) -> float:
        k = (nc - 1 - j) if mirrored else j
        return gx0 + k * cell_w

    for j in range(nc):
        hot = cols[j] in hot_cols
        cv.text_lines(col_x(j) + cell_w / 2.0, y0 - cv.u(12), head_lines[j], size=fs_head, weight=600 if hot else 500,
                      fill=th.accent_text if hot else th.label, align="center", valign="bottom", sup=marks.get(cols[j]))
    for i in range(nr):
        cy = y0 + cell_h * (i + 0.5)
        hot = rows[i] in hot_rows
        cv.text_lines(label_x, cy, lab_lines[i], size=fs_lab, weight=600 if hot else 500, fill=th.title if hot else th.body,
                      align=cv.start, valign="middle", sup=marks.get(rows[i]))
        for j in range(nc):
            value = grid[i][j]
            fill = fill_of(value)
            x = col_x(j)
            cv.rect(x + pad, y0 + cell_h * i + pad, cell_w - 2 * pad, cell_h - 2 * pad, fill, opacity=0.6 if (value is None or kind == "none") else None)
            if size is not None:
                ink = th.body if (value is None or kind == "none") else th.ink_on(fill)
                cv.text(x + cell_w / 2.0, cy, texts[i][j], size=size, weight=600 if (hot or cols[j] in hot_cols) else 500, fill=ink, align="center", valign="middle")
    sw = cv.u(2)
    if hot_rows and hot_cols:
        for i in range(nr):
            for j in range(nc):
                if rows[i] in hot_rows and cols[j] in hot_cols:
                    cv.rect(col_x(j), y0 + cell_h * i, cell_w, cell_h, "none", layer="notes", stroke=th.accent, sw=sw)
    else:
        for i in range(nr):
            if rows[i] in hot_rows:
                cv.rect(gx0, y0 + cell_h * i, grid_w, cell_h, "none", layer="notes", stroke=th.accent, sw=sw)
        for j in range(nc):
            if cols[j] in hot_cols:
                cv.rect(col_x(j), y0, cell_w, cell_h * nr, "none", layer="notes", stroke=th.accent, sw=sw)
