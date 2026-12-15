"""Text for exhibits: measuring, direction, wrapping.

Nothing here guesses. Widths come from tables built from the brand font files
(`build_metrics.py`), with Arabic letters measured in the joining form they will take, so a label
that this module says fits does fit when Chrome draws it. Direction follows the Unicode
bidirectional algorithm's own tools: every text element declares its base direction, and runs of
the other direction (a Latin acronym in an Arabic label, a signed number, a record id) are wrapped
in isolate characters so they cannot reorder their neighbours.
"""

from __future__ import annotations

import json
import unicodedata
from functools import lru_cache
from pathlib import Path

LRI, RLI, PDI = "⁦", "⁧", "⁩"
_INVISIBLE = frozenset("⁦⁧⁨⁩‎‏؜‌‍‪‫‬‭‮﻿")
_TRAILING = ".,;:!?،؛؟"
_OPEN, _CLOSE = "([{«“", ")]}»”"

# The stacks the SVG asks for, in the order the browser tries them. Latin, digits and punctuation
# come from Archivo (or Plex Mono); Arabic letters, Arabic-Indic digits and Arabic punctuation come
# from the Arabic face.
FONT_STACKS = {
    "sans": "Archivo, 'IBM Plex Sans Arabic', 'Noto Sans Arabic', 'Geeza Pro', Tahoma, sans-serif",
    "display": "Archivo, Alexandria, 'IBM Plex Sans Arabic', 'Geeza Pro', Tahoma, sans-serif",
    "mono": "'IBM Plex Mono', 'IBM Plex Sans Arabic', ui-monospace, Menlo, Consolas, monospace",
}
_FACES = {
    "sans": ("archivo", "plexarabic"),
    "display": ("archivo", "alexandria", "plexarabic"),
    "mono": ("plexmono", "plexarabic"),
}
_WEIGHTS = {
    "archivo": (400, 500, 600, 700),
    "plexmono": (400, 500, 600),
    "plexarabic": (400, 500, 600, 700),
    "alexandria": (500, 600, 700),
}
_TATWEEL, _ZWJ, _LAM = 0x0640, 0x200D, 0x0644


@lru_cache(maxsize=1)
def _metrics() -> dict:
    path = Path(__file__).parent / "data" / "font-metrics.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    faces = {}
    for key, face in raw["faces"].items():
        entry = dict(face)
        if "adv" in face:
            entry["adv"] = {int(k): v for k, v in face["adv"].items()}
        if "cps" in face:
            entry["cps"] = frozenset(face["cps"])
        entry["forms"] = {int(k): v for k, v in face.get("forms", {}).items()}
        entry["lig"] = {int(k): v for k, v in face.get("lig", {}).items()}
        entry["marks"] = frozenset(face.get("marks", ()))
        faces[key] = entry
    return {"faces": faces, "source": raw["source"]}


def _nearest(family: str, weight: int) -> int:
    options = _WEIGHTS[family]
    return min(options, key=lambda w: (abs(w - weight), -w))


@lru_cache(maxsize=64)
def _stack(family: str, weight: int, wide: bool) -> tuple:
    faces = _metrics()["faces"]
    out = []
    for name in _FACES[family]:
        if name == "archivo" and wide:
            out.append(faces["archivo-600-wide"])
        else:
            out.append(faces[f"{name}-{_nearest(name, weight)}"])
    return tuple(out)


def _covers(face: dict, cp: int) -> bool:
    return cp in face["adv"] if "adv" in face else cp in face["cps"]


def _joining(face: dict, cp: int) -> str:
    """D joins on both sides, R only to the letter before it, C forces a join, T is transparent, U does not join."""
    if cp in (_TATWEEL, _ZWJ):
        return "C"
    forms = face["forms"].get(cp)
    if forms:
        return "D" if (forms[1] is not None or forms[2] is not None) else "R"
    if cp in face["marks"] or unicodedata.category(chr(cp)) in ("Mn", "Me"):
        return "T"
    return "U"


def _advance_units(text: str, stack: tuple, fallback: float) -> list[float]:
    """Advance of every character in font units (a ligature puts its width on the first letter)."""
    cps = [ord(c) for c in text]
    n = len(cps)
    face_of: list[dict | None] = []
    for ch, cp in zip(text, cps):
        if ch in _INVISIBLE or cp < 0x20:
            face_of.append(None)
            continue
        face_of.append(next((f for f in stack if _covers(f, cp)), None))
    out = [0.0] * n
    shaper = next((f for f in stack if f["forms"]), None)
    join = [(_joining(shaper, cp) if shaper is not None and (face_of[i] is shaper or cp == _ZWJ) else "U") for i, cp in enumerate(cps)]

    def neighbour(i: int, step: int) -> int | None:
        j = i + step
        while 0 <= j < n and join[j] == "T":
            j += step
        return j if 0 <= j < n else None

    skip = set()
    for i, cp in enumerate(cps):
        ch = text[i]
        if ch in _INVISIBLE or cp < 0x20 or i in skip:
            continue
        face = face_of[i]
        if face is None:
            out[i] = fallback * 1000.0
            continue
        if "mono" in face:
            out[i] = float(face["mono"]) if cp not in face["marks"] else 0.0
            continue
        forms = face["forms"].get(cp)
        if not forms:
            out[i] = float(face["adv"][cp])
            continue
        prev_i, next_i = neighbour(i, -1), neighbour(i, 1)
        joins_prev = prev_i is not None and join[prev_i] in ("D", "C")
        can_join_next = forms[1] is not None or forms[2] is not None
        joins_next = can_join_next and next_i is not None and join[next_i] in ("D", "R", "C")
        if cp == _LAM and next_i is not None and cps[next_i] in face["lig"]:
            iso, fin = face["lig"][cps[next_i]]
            out[i] = float(fin if joins_prev else iso)
            skip.add(next_i)
            continue
        if joins_prev and joins_next and forms[2] is not None:
            out[i] = float(forms[2])
        elif joins_prev and forms[3] is not None:
            out[i] = float(forms[3])
        elif joins_next and forms[1] is not None:
            out[i] = float(forms[1])
        else:
            out[i] = float(forms[0])
    return out


def measure(text: str, size: float = 20.0, family: str = "sans", weight: int = 500, *, wide: bool = False, tracking: float = 0.0) -> float:
    """Width in px of `text` set at `size` px. `tracking` is letter-spacing in em (Latin labels only)."""
    if not text:
        return 0.0
    stack = _stack(family, int(weight), bool(wide))
    units = _advance_units(text, stack, 0.62)
    width = sum(units) * size / 1000.0
    if tracking:
        width += tracking * size * sum(1 for c in text if c not in _INVISIBLE)
    return width


def font_box(family: str = "sans", weight: int = 500) -> dict:
    """Cap height, x-height, ascent and descent of the first face of a stack, as fractions of the font size."""
    face = _stack(family, int(weight), False)[0]
    upm = float(face["upm"])
    return {"cap": face["cap"] / upm, "xh": face["xh"] / upm, "asc": face["asc"] / upm, "desc": -face["desc"] / upm}


# ---------------------------------------------------------------- direction

def _bidi(ch: str) -> str:
    return unicodedata.bidirectional(ch)


def has_rtl(text: str) -> bool:
    return any(_bidi(c) in ("R", "AL") for c in text)


def has_ltr(text: str) -> bool:
    return any(_bidi(c) == "L" for c in text)


def first_strong(text: str, default: str = "ltr") -> str:
    for c in text:
        b = _bidi(c)
        if b == "L":
            return "ltr"
        if b in ("R", "AL"):
            return "rtl"
    return default


def _token_kind(token: str) -> str:
    rtl = ltr = digit = False
    for c in token:
        b = _bidi(c)
        if b in ("R", "AL"):
            rtl = True
        elif b == "L":
            ltr = True
        elif b in ("EN", "AN"):
            digit = True
    if rtl and (ltr or digit):
        return "mixed"
    if rtl:
        return "rtl"
    if ltr:
        return "ltr"
    if digit:
        return "num"
    return "neutral"


def _split_edges(token: str) -> tuple[str, str, str]:
    """Sentence punctuation and unmatched brackets at the edges stay outside the isolate."""
    start, end = 0, len(token)
    while end > start and token[end - 1] in _TRAILING:
        end -= 1
    core = token[start:end]
    while core and core[-1] in _CLOSE and core.count(core[-1]) > core.count(_OPEN[_CLOSE.index(core[-1])]):
        end -= 1
        core = token[start:end]
    while core and core[0] in _OPEN and core.count(core[0]) > core.count(_CLOSE[_OPEN.index(core[0])]):
        start += 1
        core = token[start:end]
    return token[:start], core, token[end:]


def isolate(text: str, base: str) -> str:
    """Wrap runs that read against `base` ('rtl' or 'ltr') in isolates so they keep their own order.

    In right-to-left text a run is a Latin word or phrase (with the numbers and signs attached to
    it) or a free-standing number (with its sign, separators, percent sign or range dash). In
    left-to-right text a run is an Arabic word or phrase. Text that already carries isolates is
    returned unchanged.
    """
    if not text or any(c in text for c in (LRI, RLI, PDI)):
        return text
    if base == "rtl":
        if not any(_bidi(c) in ("L", "EN") for c in text):
            return text
        opposite, mark = ("ltr", "num"), LRI
    else:
        if not has_rtl(text):
            return text
        opposite, mark = ("rtl",), RLI
    parts: list[str] = []
    token = ""
    for c in text:
        if c.isspace():
            if token:
                parts.append(token)
                token = ""
            parts.append(c)
        else:
            token += c
    if token:
        parts.append(token)
    kinds = [None if p.isspace() else _token_kind(_split_edges(p)[1] or p) for p in parts]
    out: list[str] = []
    i = 0
    while i < len(parts):
        if kinds[i] not in opposite:
            out.append(parts[i])
            i += 1
            continue
        j = i
        k = i + 1
        anchored = kinds[i] != "num"
        while k < len(parts):
            if kinds[k] is None or (kinds[k] == "neutral" and anchored):
                k += 1
                continue
            if kinds[k] in opposite and (anchored or kinds[k] != "num"):
                anchored = anchored or kinds[k] != "num"
                j = k
                k += 1
                continue
            break
        if kinds[i] == "num" and j > i and not any(kinds[x] == "ltr" for x in range(i, j + 1)):
            j = i
        lead, _, _ = _split_edges(parts[i])
        _, _, trail = _split_edges(parts[j])
        run = "".join(parts[i : j + 1])
        core = run[len(lead) : len(run) - len(trail) if trail else len(run)]
        out.append(f"{lead}{mark}{core}{PDI}{trail}")
        i = j + 1
    return "".join(out)


# ---------------------------------------------------------------- fitting

def wrap(text: str, max_width: float, size: float, family: str = "sans", weight: int = 500, *, max_lines: int = 2, tracking: float = 0.0) -> list[str]:
    """Break `text` at spaces into at most `max_lines` lines no wider than `max_width`; the last line is cut with an ellipsis if it must be."""
    words = text.split()
    if not words:
        return [""]
    width = lambda s: measure(s, size, family, weight, tracking=tracking)  # noqa: E731
    lines: list[str] = []
    line = words[0]
    for word in words[1:]:
        trial = f"{line} {word}"
        if width(trial) <= max_width or len(lines) + 1 >= max_lines:
            line = trial
        else:
            lines.append(line)
            line = word
    lines.append(line)
    if len(lines) > 1:
        lines = _balance(lines, width, max_width)
    return [truncate(l, max_width, size, family, weight, tracking=tracking) for l in lines]


def _balance(lines: list[str], width, max_width: float) -> list[str]:
    """Move words down from a long first line while that makes the two lines closer in length."""
    if len(lines) != 2:
        return lines
    first, second = lines[0].split(), lines[1].split()
    while len(first) > 1:
        a, b = " ".join(first[:-1]), " ".join([first[-1], *second])
        if width(b) > max_width or abs(width(a) - width(b)) >= abs(width(" ".join(first)) - width(" ".join(second))):
            break
        second.insert(0, first.pop())
    return [" ".join(first), " ".join(second)]


def truncate(text: str, max_width: float, size: float, family: str = "sans", weight: int = 500, *, tracking: float = 0.0) -> str:
    if measure(text, size, family, weight, tracking=tracking) <= max_width:
        return text
    ell = "…"
    cut = text
    while cut and measure(cut.rstrip() + ell, size, family, weight, tracking=tracking) > max_width:
        cut = cut[:-1]
    return (cut.rstrip() + ell) if cut else ell
