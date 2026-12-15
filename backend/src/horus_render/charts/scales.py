"""Scales and tick positions."""

from __future__ import annotations

import math

_STEPS = (1.0, 2.0, 2.5, 5.0, 10.0)


def nice_step(span: float, target: int = 5) -> float:
    """A round step (1, 2, 2.5 or 5 times a power of ten) that cuts `span` into about `target` intervals."""
    if span <= 0 or not math.isfinite(span):
        return 1.0
    raw = span / max(1, target)
    power = 10.0 ** math.floor(math.log10(raw))
    for mult in _STEPS:
        if raw <= mult * power * (1 + 1e-9):
            return mult * power
    return 10.0 * power


def nice_ticks(low: float, high: float, target: int = 5, include_zero: bool = False) -> tuple[list[float], float]:
    """Round tick values that cover [low, high] and the step between them."""
    if include_zero:
        low, high = min(low, 0.0), max(high, 0.0)
    if high <= low:
        high = low + (abs(low) if low else 1.0)
    step = nice_step(high - low, target)
    first = math.floor(low / step + 1e-9) * step
    last = math.ceil(high / step - 1e-9) * step
    count = int(round((last - first) / step))
    ticks = [round(first + i * step, 12) for i in range(count + 1)]
    return [0.0 if abs(t) < step * 1e-9 else t for t in ticks], step


class Linear:
    """Maps a value range onto a pixel range (either may run backwards)."""

    def __init__(self, d0: float, d1: float, r0: float, r1: float):
        self.d0, self.d1, self.r0, self.r1 = float(d0), float(d1), float(r0), float(r1)
        self._k = (self.r1 - self.r0) / (self.d1 - self.d0) if self.d1 != self.d0 else 0.0

    def __call__(self, value: float) -> float:
        return self.r0 + (float(value) - self.d0) * self._k

    def invert(self, px: float) -> float:
        return self.d0 + (px - self.r0) / self._k if self._k else self.d0

    @property
    def span(self) -> float:
        return abs(self.r1 - self.r0)


def bands(count: int, r0: float, r1: float) -> list[tuple[float, float]]:
    """`count` equal slots between r0 and r1, in order (r1 may be less than r0 to run right to left)."""
    if count <= 0:
        return []
    width = (r1 - r0) / count
    out = []
    for i in range(count):
        a, b = r0 + i * width, r0 + (i + 1) * width
        out.append((min(a, b), max(a, b)))
    return out


def thin(count: int, slot: float, need: float) -> int:
    """Show every n-th label so that labels `need` px wide do not touch in slots `slot` px wide."""
    if count <= 1 or slot <= 0:
        return 1
    every = max(1, int(math.ceil(need / slot)))
    for nice in (1, 2, 3, 4, 5, 6, 10, 12, 20, 25, 50, 100):
        if nice >= every:
            return nice
    return every
