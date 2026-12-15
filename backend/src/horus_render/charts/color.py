"""Colour maths for the exhibit palette: OKLab, WCAG contrast, colour-vision simulation.

Small on purpose and dependency-free. OKLab is Björn Ottosson's (2020); the colour-vision
simulation is Machado, Oliveira and Fernandes (2009) at full severity, the model the `dataviz`
validator is calibrated to; contrast is the WCAG 2 ratio. Differences ("delta E") are Euclidean
distances in OKLab times 100.
"""

from __future__ import annotations

import math

_MACHADO = {
    "protan": ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216), (-0.003882, -0.048116, 1.051998)),
    "deutan": ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413), (-0.011820, 0.042940, 0.968881)),
    "tritan": ((1.255528, -0.076749, -0.178779), (-0.078411, 0.930809, 0.147602), (0.004733, 0.691367, 0.303900)),
}


def parse_hex(value: str) -> tuple[float, float, float]:
    h = value.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        raise ValueError(f"not a hex colour: {value!r}")
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]


def _to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _to_srgb(c: float) -> float:
    c = min(1.0, max(0.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def linear(value: str) -> tuple[float, float, float]:
    return tuple(_to_linear(c) for c in parse_hex(value))  # type: ignore[return-value]


def _hex(rgb_linear) -> str:
    return "#%02X%02X%02X" % tuple(int(round(255 * _to_srgb(c))) for c in rgb_linear)


def _lin_to_oklab(r: float, g: float, b: float) -> tuple[float, float, float]:
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l, m, s = (math.copysign(abs(v) ** (1 / 3), v) for v in (l, m, s))
    return (
        0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
        1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
        0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s,
    )


def to_oklab(value: str) -> tuple[float, float, float]:
    return _lin_to_oklab(*linear(value))


def from_oklab(L: float, a: float, b: float) -> str:
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return _hex(
        (
            4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
        )
    )


def to_oklch(value: str) -> tuple[float, float, float]:
    L, a, b = to_oklab(value)
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360.0


def from_oklch(L: float, C: float, H: float) -> str:
    return from_oklab(L, C * math.cos(math.radians(H)), C * math.sin(math.radians(H)))


def mix(first: str, second: str, t: float) -> str:
    """The colour a fraction `t` of the way from `first` to `second`, in OKLab."""
    a, b = to_oklab(first), to_oklab(second)
    return from_oklab(*(a[i] + (b[i] - a[i]) * t for i in range(3)))


def luminance(value: str) -> float:
    r, g, b = linear(value)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(first: str, second: str) -> float:
    hi, lo = sorted((luminance(first), luminance(second)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def delta_e(first: str, second: str, vision: str | None = None) -> float:
    """Difference between two colours as seen with normal vision or with 'protan', 'deutan' or 'tritan' vision."""

    def lab(value: str):
        rgb = linear(value)
        if vision:
            mat = _MACHADO[vision]
            rgb = tuple(min(1.0, max(0.0, sum(mat[i][j] * rgb[j] for j in range(3)))) for i in range(3))
        return _lin_to_oklab(*rgb)

    a, b = lab(first), lab(second)
    return 100.0 * math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def cvd_delta(first: str, second: str) -> float:
    """The smaller of the protan and deutan differences: how far apart two colours stay for red-green colour-blind readers."""
    return min(delta_e(first, second, "protan"), delta_e(first, second, "deutan"))


def ink_on(fill: str, dark: str, light: str) -> str:
    """Whichever of the two inks reads better on `fill`."""
    return dark if contrast(fill, dark) >= contrast(fill, light) else light
