"""Gantt-style roadmap: workstreams and their tasks on a time axis, with phases, milestones and decision points."""

from __future__ import annotations

import math
import re

from . import common as K
from .canvas import Canvas, num
from .scales import Linear, thin

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def when(value, end: bool = False) -> float | None:
    """A date as months counted from year 0: '2027', '2027-Q3', '2027-H1', '2027-09', '2027-09-15' or a year number.
    With `end`, the end of the period named (a task that ends '2027-09' runs to the end of September)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if not 1900 <= value <= 2200:
            return None
        whole = float(value).is_integer()
        return float(value) * 12.0 + (12.0 if end and whole else 0.0)
    text = str(value).strip().translate(_DIGITS).upper()
    m = re.fullmatch(r"(\d{4})", text)
    if m:
        return int(m.group(1)) * 12.0 + (12.0 if end else 0.0)
    m = re.fullmatch(r"(\d{4})[-/ ]?Q([1-4])", text)
    n = re.fullmatch(r"Q([1-4])[-/ ]?(\d{4})", text)
    if m or n:
        year, quarter = (int(m.group(1)), int(m.group(2))) if m else (int(n.group(2)), int(n.group(1)))
        return year * 12.0 + (quarter - 1) * 3.0 + (3.0 if end else 0.0)
    m = re.fullmatch(r"(\d{4})[-/ ]?H([12])", text)
    n = re.fullmatch(r"H([12])[-/ ]?(\d{4})", text)
    if m or n:
        year, half = (int(m.group(1)), int(m.group(2))) if m else (int(n.group(2)), int(n.group(1)))
        return year * 12.0 + (half - 1) * 6.0 + (6.0 if end else 0.0)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", text)
    if m and 1 <= int(m.group(2)) <= 12:
        return int(m.group(1)) * 12.0 + (int(m.group(2)) - 1) + (1.0 if end else 0.0)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if m and 1 <= int(m.group(2)) <= 12 and 1 <= int(m.group(3)) <= 31:
        return int(m.group(1)) * 12.0 + (int(m.group(2)) - 1) + (int(m.group(3)) - (0 if end else 1)) / 31.0
    return None


def tasks(spec: dict) -> list[dict]:
    out = []
    for t in spec.get("tasks") or []:
        if not isinstance(t, dict):
            continue
        a, b = when(t.get("start")), when(t.get("end"), end=True)
        if a is None or b is None or b <= a:
            continue
        out.append({"label": str(t.get("label") or ""), "start": a, "end": b, "group": str(t["group"]) if t.get("group") else None,
                    "hot": bool(t.get("highlight")), "note": str(t.get("note") or "")})
    return out


def milestones(spec: dict) -> list[dict]:
    out = []
    for m in spec.get("milestones") or []:
        if not isinstance(m, dict):
            continue
        at = when(m.get("date") if m.get("date") is not None else m.get("at"))
        if at is None:
            continue
        kind = "decision" if str(m.get("kind") or m.get("type") or "").lower() in ("decision", "gate", "decision_point") else "milestone"
        out.append({"label": str(m.get("label") or ""), "at": at, "kind": kind, "task": str(m["task"]) if m.get("task") else None})
    return out


def phases(spec: dict) -> list[dict]:
    out = []
    for p in spec.get("phases") or []:
        if not isinstance(p, dict):
            continue
        a, b = when(p.get("start")), when(p.get("end"), end=True)
        if a is None or b is None or b <= a:
            continue
        out.append({"label": str(p.get("label") or ""), "start": a, "end": b, "hot": bool(p.get("highlight"))})
    return out


def render_gantt(cv: Canvas, spec: dict, box: K.Box) -> None:
    th = cv.theme
    work, miles, bands = tasks(spec), milestones(spec), phases(spec)
    wanted = set(K.names(spec.get("highlight")))
    for item in work + bands:
        item["hot"] = item["hot"] or item["label"] in wanted
    today = when(spec.get("today"))
    stamps = [t["start"] for t in work] + [t["end"] for t in work] + [m["at"] for m in miles] + [p["start"] for p in bands] + [p["end"] for p in bands]
    t0 = when(spec.get("start"))
    t1 = when(spec.get("end"), end=True)
    t0 = min(stamps) if t0 is None else t0
    t1 = max(stamps) if t1 is None else t1
    unit = 12.0 if (t1 - t0) > 30 else 3.0
    t0 = math.floor(t0 / unit + 1e-9) * unit
    t1 = max(math.ceil(t1 / unit - 1e-9) * unit, t0 + unit)
    fs_lab, fs_tick, fs_m = cv.size("label"), cv.size("tick"), cv.size("legend")
    names = {t["label"] for t in work}
    free = sorted((m for m in miles if not (m["task"] and m["task"] in names)), key=lambda m: m["at"])
    rows: list[dict] = []
    if free:
        rows.append({"kind": "miles"})
    previous = None
    for t in work:
        if t["group"] and t["group"] != previous:
            rows.append({"kind": "group", "label": t["group"]})
        previous = t["group"]
        rows.append({"kind": "task", "task": t})

    # ---- the label column sits on the reading side; time runs left to right in both languages
    cap = box.w * 0.27
    miles_label = cv.display(str(spec.get("milestones_label") or cv.word("milestones")))
    lab_lines = {id(t): cv.wrap(cv.display(t["label"]), cap, fs_lab, max_lines=2) for t in work}
    widths = [cv.measure(line, fs_lab, 600) for ls in lab_lines.values() for line in ls]
    widths += [cv.kicker_width(cv.display(r["label"]), fs_tick) for r in rows if r["kind"] == "group"]
    if free:
        widths.append(cv.kicker_width(miles_label, fs_tick))
    col_w = max(widths) if widths else 0.0
    gap = cv.u(20)
    px0, px1 = (box.x + cv.u(4), box.right - col_w - gap) if cv.rtl else (box.x + col_w + gap, box.right - cv.u(4))
    label_x = box.right if cv.rtl else box.x
    sx = Linear(t0, t1, px0, px1)

    # ---- where each milestone label goes: beside its marker, or one line down when the row is crowded
    r = cv.u(9)
    spots: list[tuple[dict, float, float, int, str]] = []
    marker_spans = [(sx(m["at"]) - r - cv.u(4), sx(m["at"]) + r + cv.u(4)) for m in free]
    taken: dict[int, list[tuple[float, float]]] = {0: list(marker_spans), 1: [], 2: [], 3: []}
    for k, m in enumerate(free):
        x = sx(m["at"])
        w = cv.measure(cv.display(m["label"]), fs_m, 600 if m["kind"] == "decision" else 500)
        right = (x + r + cv.u(8), x + r + cv.u(8) + w, "left")
        left = (x - r - cv.u(8) - w, x - r - cv.u(8), "right")
        choice = None
        for level in (0, 1, 2, 3):
            for a, b, align in (right, left):
                if a < px0 - col_w * 0.0 - cv.u(2) or b > box.right + cv.u(2) or a < box.x:
                    continue
                others = [s for i, s in enumerate(taken[level]) if not (level == 0 and i == k)]
                if any(a < q1 + cv.u(8) and b > q0 - cv.u(8) for q0, q1 in others):
                    continue
                choice = (a, b, level, align)
                break
            if choice:
                break
        if choice is None:
            a, b, align = right if right[1] <= box.right else left
            choice = (a, b, 3, align)
        taken[choice[2]].append((choice[0], choice[1]))
        spots.append((m, choice[0], choice[1], choice[2], choice[3]))
    deepest = max([s[3] for s in spots] or [0])
    two_levels = deepest >= 1

    # ---- heights
    show_quarters = (t1 - t0) <= 48 and (sx(t0 + 3.0) - sx(t0)) >= cv.measure("Q4", fs_tick, 400, "mono") + cv.u(6)
    head_h = (fs_tick + cv.u(18)) + ((fs_tick + cv.u(8)) if show_quarters else 0.0) + ((fs_tick + cv.u(26)) if bands else cv.u(6))
    has_decision = any(m["kind"] == "decision" for m in miles)
    has_plain = any(m["kind"] == "milestone" for m in miles)
    foot_h = (fs_tick + cv.u(20)) if (today is not None or has_decision) else cv.u(4)
    units = {"miles": (1.35 if not two_levels else 2.3 + 0.75 * (deepest - 1)), "group": 0.82, "task": 1.0}
    total = sum(units[row["kind"]] for row in rows) or 1.0
    h = min((box.h - head_h - foot_h) / total, cv.u(62))
    while fs_lab > cv.floor and h < fs_lab * 1.3:
        fs_lab -= 1.0
    if h < cv.block_height(2, fs_lab) + cv.u(4):
        lab_lines = {id(t): [cv.truncate(cv.display(t["label"]), cap, fs_lab)] for t in work}
    y_head = box.y
    y_rows = box.y + head_h
    y_end = y_rows + h * total

    # ---- time header: years, quarters, phases
    first_year, last_year = int(math.floor(t0 / 12.0 + 1e-9)), int(math.ceil(t1 / 12.0 - 1e-9))
    year_w = sx(t0 + 12.0) - sx(t0)
    every = thin(last_year - first_year, year_w, cv.measure("2000", fs_tick, 500, "mono") + cv.u(12))
    yy = y_head + (fs_tick + cv.u(18)) / 2.0
    for year in range(first_year, last_year):
        a, b = max(year * 12.0, t0), min((year + 1) * 12.0, t1)
        if year * 12.0 > t0 + 1e-9:
            cv.line(sx(year * 12.0), y_head + cv.u(4), sx(year * 12.0), y_end, th.rule)
        if (year - first_year) % every == 0 and b - a >= 6.0:
            cv.text((sx(a) + sx(b)) / 2.0, yy, cv.display(str(year)), size=fs_tick + 1, weight=500, family="mono", fill=th.body, align="center", valign="middle")
    y_cursor = y_head + fs_tick + cv.u(18)
    if show_quarters:
        q = t0
        while q < t1 - 1e-9:
            number = int(round((q % 12.0) / 3.0)) + 1
            label = cv.display(f"ر{number}" if cv.rtl else f"Q{number}")
            cv.text((sx(q) + sx(q + 3.0)) / 2.0, y_cursor + fs_tick / 2.0, label, size=max(cv.floor, fs_tick - 1), weight=400, family="mono", fill=th.label,
                    align="center", valign="middle")
            if abs(q % 12.0) > 1e-9:
                cv.line(sx(q), y_cursor, sx(q), y_cursor + fs_tick, th.rule)
            q += 3.0
        y_cursor += fs_tick + cv.u(8)
    cv.line(px0, y_cursor, px1, y_cursor, th.rule_strong)
    if bands:
        ph = fs_tick + cv.u(14)
        py = y_cursor + cv.u(6)
        for p in bands:
            a, b = sx(max(p["start"], t0)), sx(min(p["end"], t1))
            cv.rect(a + 1.0, py, b - a - 2.0, ph, th.wash if p["hot"] else th.track, opacity=min(1.0, th.wash_opacity * 2.2) if p["hot"] else 0.9)
            text = cv.truncate(cv.display(p["label"]), b - a - cv.u(16), fs_tick, 600)
            cv.text((a + b) / 2.0, py + ph / 2.0, text, size=fs_tick, weight=600, fill=th.accent_text if p["hot"] else th.body, align="center", valign="middle")

    # ---- rows
    bar_h = min(h * 0.46, cv.u(24))
    y = y_rows
    gate_lines: list[float] = []
    for row in rows:
        rh = h * units[row["kind"]]
        if row["kind"] == "miles":
            ym = y + (min(rh * 0.34, h * 0.8) if two_levels else rh * 0.5)
            cv.kicker(label_x, ym, miles_label, size=fs_tick, align=cv.start, valign="middle")
            for m, a, b, level, align in spots:
                x = sx(m["at"])
                decision = m["kind"] == "decision"
                if decision:
                    cv.diamond(x, ym, r * 1.2, th.accent, stroke=cv.surface, sw=cv.u(2))
                    gate_lines.append(x)
                else:
                    cv.square(x, ym, r * 0.78, th.title, stroke=cv.surface, sw=cv.u(2))
                ly = ym if level == 0 else ym + fs_m * 1.5 * level
                if level >= 1:
                    elbow = (a - cv.u(5)) if align == "left" else (b + cv.u(5))
                    cv.path(f"M{num(x)} {num(ym + r + cv.u(3))}L{num(x)} {num(ly)}L{num(elbow)} {num(ly)}", stroke=th.rule_strong, sw=cv.u(1), layer="grid", join="miter", cap="butt")
                cv.text(a if align == "left" else b, ly, cv.display(m["label"]), size=fs_m, weight=600 if decision else 500,
                        fill=th.accent_text if decision else th.body, align=align, valign="middle")
        elif row["kind"] == "group":
            cv.line(box.x, y + cv.u(2), box.right, y + cv.u(2), th.rule)
            cv.kicker(label_x, y + rh * 0.6, cv.display(row["label"]), size=fs_tick, fill=th.label, align=cv.start, valign="middle")
        else:
            t = row["task"]
            cy = y + rh / 2.0
            cv.text_lines(label_x, cy, lab_lines[id(t)], size=fs_lab, weight=600 if t["hot"] else 500, fill=th.title if t["hot"] else th.body,
                          align=cv.start, valign="middle")
            a, b = sx(max(t["start"], t0)), sx(min(t["end"], t1))
            cv.rect(a, cy - bar_h / 2.0, max(b - a, cv.u(3)), bar_h, th.accent if t["hot"] else th.context)
            after = b + cv.u(10)
            for m in miles:
                if m["task"] != t["label"]:
                    continue
                x = sx(m["at"])
                decision = m["kind"] == "decision"
                if decision:
                    cv.diamond(x, cy, r * 1.2, th.accent, stroke=cv.surface, sw=cv.u(2))
                else:
                    cv.square(x, cy, r * 0.78, th.title, stroke=cv.surface, sw=cv.u(2))
                label = cv.display(m["label"])
                w = cv.measure(label, fs_m, 600 if decision else 500)
                lx = max(x + r, b) + cv.u(8)
                if lx + w <= box.right:
                    cv.text(lx, cy, label, size=fs_m, weight=600 if decision else 500, fill=th.accent_text if decision else th.body, align="left", valign="middle")
                    after = lx + w + cv.u(10)
                else:
                    cv.text(min(x - r, a) - cv.u(8), cy, label, size=fs_m, weight=600 if decision else 500,
                            fill=th.accent_text if decision else th.body, align="right", valign="middle")
            if t["note"]:
                note = cv.display(t["note"])
                if after + cv.measure(note, fs_tick, 400) <= box.right:
                    cv.text(after, cy, note, size=fs_tick, weight=400, fill=th.label, align="left", valign="middle")
        y += rh
    for x in gate_lines:
        cv.line(x, y_rows + (min(h * units["miles"] * 0.34, h * 0.8) if two_levels else h * units["miles"] * 0.5) + r * 1.4, x, y_end, th.accent, sw=cv.u(1.3),
                dash=f"{num(cv.u(4))} {num(cv.u(4))}", layer="lines", opacity=0.75)
    cv.line(box.x, y_end, box.right, y_end, th.rule)

    # ---- today, and what the markers mean
    fy = y_end + cv.u(10) + fs_tick / 2.0
    if today is not None and t0 <= today <= t1:
        x = sx(today)
        cv.line(x, y_cursor, x, y_end + cv.u(4), th.title, sw=cv.u(1.5), layer="lines")
        word = cv.word("today")
        w = cv.kicker_width(word, fs_tick)
        cv.kicker(min(max(x, px0 + w / 2.0), px1 - w / 2.0), fy, word, size=fs_tick, fill=th.title, align="center", valign="middle")
    if has_decision:
        items = [{"label": cv.word("decision"), "color": th.accent, "kind": "diamond"}]
        if has_plain:
            items.append({"label": cv.word("milestone"), "color": th.title, "kind": "box"})
        K.draw_legend(cv, items, box.x, y_end + cv.u(2), box.w)
