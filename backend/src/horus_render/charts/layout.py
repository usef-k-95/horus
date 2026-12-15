"""Keeping labels apart."""

from __future__ import annotations


def dodge(centres: list[float], sizes: list[float], low: float, high: float, gap: float = 0.0) -> list[float]:
    """Move labels along one axis as little as possible so that none overlap and all stay within [low, high].

    `centres` are where each label wants to sit, `sizes` its extent along the axis. The order of
    the labels is kept. If they cannot all fit, they are packed from `low` and may run past `high`.
    """
    n = len(centres)
    if n == 0:
        return []
    order = sorted(range(n), key=lambda i: (centres[i], i))
    blocks: list[dict] = []
    for i in order:
        blocks.append({"items": [i], "start": centres[i] - sizes[i] / 2.0, "len": sizes[i]})
        _place(blocks[-1], centres, sizes, gap, low, high)
        while len(blocks) > 1 and blocks[-2]["start"] + blocks[-2]["len"] + gap > blocks[-1]["start"]:
            last = blocks.pop()
            blocks[-1]["items"].extend(last["items"])
            _place(blocks[-1], centres, sizes, gap, low, high)
    out = [0.0] * n
    for block in blocks:
        cursor = block["start"]
        for i in block["items"]:
            out[i] = cursor + sizes[i] / 2.0
            cursor += sizes[i] + gap
    return out


def _place(block: dict, centres, sizes, gap: float, low: float, high: float) -> None:
    offset, total = 0.0, 0.0
    for i in block["items"]:
        total += centres[i] - (offset + sizes[i] / 2.0)
        offset += sizes[i] + gap
    length = offset - gap
    start = total / len(block["items"])
    start = min(start, high - length)
    start = max(start, low)
    block["start"], block["len"] = start, length


class Boxes:
    """Rectangles already taken, for placing free labels (scatter, matrix, milestones) without overlap."""

    def __init__(self, pad: float = 2.0):
        self.items: list[tuple[float, float, float, float]] = []
        self.pad = pad

    def add(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.items.append((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))

    def hits(self, x0: float, y0: float, x1: float, y1: float) -> bool:
        p = self.pad
        a0, b0, a1, b1 = min(x0, x1) - p, min(y0, y1) - p, max(x0, x1) + p, max(y0, y1) + p
        return any(a0 < q1 and a1 > q0 and b0 < r1 and b1 > r0 for q0, r0, q1, r1 in self.items)

    def overlap(self, x0: float, y0: float, x1: float, y1: float) -> float:
        total = 0.0
        for q0, r0, q1, r1 in self.items:
            w = min(x1, q1) - max(x0, q0)
            h = min(y1, r1) - max(y0, r0)
            if w > 0 and h > 0:
                total += w * h
        return total


def place_labels(items: list[dict], bounds: tuple[float, float, float, float], taken: Boxes, gap: float, prefer: str = "right") -> list[dict | None]:
    """Find a free spot beside each point for its label.

    Each item is {x, y, r, w, h, strong}; `bounds` is (x0, y0, x1, y1); `taken` already holds what
    labels must not cover. Returns, per item, {x, y, side} (the label's centre and the side of the
    point it sits on), or None when every spot would cover too much and the point is not `strong`.
    Points are added to `taken` first, so no label covers a point.
    """
    for it in items:
        taken.add(it["x"] - it["r"], it["y"] - it["r"], it["x"] + it["r"], it["y"] + it["r"])
    x0, y0, x1, y1 = bounds
    order = sorted(range(len(items)), key=lambda i: (not items[i].get("strong"), -items[i]["r"], i))
    out: list[dict | None] = [None] * len(items)
    sides = ["right", "left"] if prefer == "right" else ["left", "right"]
    for i in order:
        it = items[i]
        w, h, r = it["w"], it["h"], it["r"]
        reach, lift = r + gap + w / 2.0, r + gap + h / 2.0
        diag_x, diag_y = r * 0.72 + gap * 0.6 + w / 2.0, r * 0.72 + gap * 0.6 + h / 2.0
        sign = {"right": 1.0, "left": -1.0}
        options = [(sign[sides[0]] * reach, 0.0, sides[0]), (sign[sides[1]] * reach, 0.0, sides[1]),
                   (0.0, -lift, "above"), (0.0, lift, "below"),
                   (sign[sides[0]] * diag_x, -diag_y, sides[0]), (sign[sides[0]] * diag_x, diag_y, sides[0]),
                   (sign[sides[1]] * diag_x, -diag_y, sides[1]), (sign[sides[1]] * diag_x, diag_y, sides[1])]
        best, best_cost = None, None
        for dx, dy, side in options:
            cx, cy = it["x"] + dx, it["y"] + dy
            a0, b0, a1, b1 = cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0
            if a0 < x0 or a1 > x1 or b0 < y0 or b1 > y1:
                continue
            if not taken.hits(a0, b0, a1, b1):
                best, best_cost = (cx, cy, side), 0.0
                break
            cost = taken.overlap(a0, b0, a1, b1)
            if best_cost is None or cost < best_cost:
                best, best_cost = (cx, cy, side), cost
        if best is None:
            continue
        if best_cost and best_cost > 0.3 * w * h and not it.get("strong"):
            continue
        cx, cy, side = best
        taken.add(cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0)
        out[i] = {"x": cx, "y": cy, "side": side}
    return out
