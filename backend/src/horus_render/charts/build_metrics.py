"""Build the width tables the exhibit library measures text with.

Run it when a font file in ``brand/fonts`` changes (a test compares the recorded file hashes):

    python -m horus_render.charts.build_metrics --fonts "<repo>/brand/fonts"

It needs fontTools and brotli (to open woff2); nothing at run time does. For every face the
exhibits use it records the advance width of each character the brand stylesheet assigns to that
family, and for the Arabic faces the width of each letter in its four joining forms plus the
lam-alef ligatures, so that `text.measure` can add up a shaped Arabic string without a shaping
engine. Kerning is left out on purpose: it is almost always negative, so the tables overestimate
slightly, which is the safe side when the question is "does this label fit".
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

DATA = Path(__file__).parent / "data" / "font-metrics.json"

# face key -> (file names, variable-axis location or None)
FACES = {
    "archivo-400": (["archivo-latin-var.woff2", "archivo-latin-ext-var.woff2"], {"wght": 400, "wdth": 100}),
    "archivo-500": (["archivo-latin-var.woff2", "archivo-latin-ext-var.woff2"], {"wght": 500, "wdth": 100}),
    "archivo-600": (["archivo-latin-var.woff2", "archivo-latin-ext-var.woff2"], {"wght": 600, "wdth": 100}),
    "archivo-700": (["archivo-latin-var.woff2", "archivo-latin-ext-var.woff2"], {"wght": 700, "wdth": 100}),
    "archivo-600-wide": (["archivo-latin-var.woff2", "archivo-latin-ext-var.woff2"], {"wght": 600, "wdth": 125}),
    "plexmono-400": (["ibm-plex-mono-latin-400.woff2"], None),
    "plexmono-500": (["ibm-plex-mono-latin-500.woff2"], None),
    "plexmono-600": (["ibm-plex-mono-latin-600.woff2"], None),
    "plexarabic-400": (["ibm-plex-sans-arabic-arabic-400.woff2"], None),
    "plexarabic-500": (["ibm-plex-sans-arabic-arabic-500.woff2"], None),
    "plexarabic-600": (["ibm-plex-sans-arabic-arabic-600.woff2"], None),
    "plexarabic-700": (["ibm-plex-sans-arabic-arabic-700.woff2"], None),
    "alexandria-500": (["alexandria-arabic-var.woff2"], {"wght": 500}),
    "alexandria-600": (["alexandria-arabic-var.woff2"], {"wght": 600}),
    "alexandria-700": (["alexandria-arabic-var.woff2"], {"wght": 700}),
}

ALEFS = (0x0622, 0x0623, 0x0625, 0x0627, 0x0671)
LAM = 0x0644
# Presentation-form blocks are never typed in a spec; leaving them out keeps the table small.
SKIP_RANGES = ((0xFB50, 0xFDFF), (0xFE70, 0xFEFF), (0x10000, 0x10FFFF))


def _css_ranges(css: str) -> dict[str, list[tuple[int, int]]]:
    """unicode-range of every @font-face, keyed by the woff2 file name."""
    out: dict[str, list[tuple[int, int]]] = {}
    for block in re.findall(r"@font-face\{(.*?)\}", css, flags=re.S):
        src = re.search(r'url\("([^"]+)"\)', block)
        rng = re.search(r"unicode-range:([^;}]+)", block)
        if not src or not rng:
            continue
        spans = []
        for part in rng.group(1).split(","):
            part = part.strip().upper().replace("U+", "")
            lo, _, hi = part.partition("-")
            spans.append((int(lo, 16), int(hi or lo, 16)))
        out[src.group(1)] = spans
    return out


def _in(cp: int, spans) -> bool:
    return any(lo <= cp <= hi for lo, hi in spans)


def _single_subst(font, tag: str) -> dict[str, str]:
    gsub = font["GSUB"].table
    mapping: dict[str, str] = {}
    for rec in gsub.FeatureList.FeatureRecord:
        if rec.FeatureTag != tag:
            continue
        for idx in rec.Feature.LookupListIndex:
            lookup = gsub.LookupList.Lookup[idx]
            for sub in lookup.SubTable:
                sub = getattr(sub, "ExtSubTable", sub)
                if hasattr(sub, "mapping"):
                    for k, v in sub.mapping.items():
                        mapping.setdefault(k, v)
    return mapping


def _ligatures(font, tag: str) -> dict[tuple[str, ...], str]:
    gsub = font["GSUB"].table
    out: dict[tuple[str, ...], str] = {}
    for rec in gsub.FeatureList.FeatureRecord:
        if rec.FeatureTag != tag:
            continue
        for idx in rec.Feature.LookupListIndex:
            lookup = gsub.LookupList.Lookup[idx]
            for sub in lookup.SubTable:
                sub = getattr(sub, "ExtSubTable", sub)
                for first, ligs in getattr(sub, "ligatures", {}).items():
                    for lig in ligs:
                        out.setdefault((first, *lig.Component), lig.LigGlyph)
    return out


def _face(paths: list[Path], location, spans_by_file) -> dict:
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer

    adv: dict[int, int] = {}
    forms: dict[int, list] = {}
    lig: dict[int, list] = {}
    marks: list[int] = []
    meta: dict = {}
    for path in paths:
        font = TTFont(str(path))
        if location is not None:
            font = instancer.instantiateVariableFont(font, dict(location), inplace=False)
        hmtx = font["hmtx"]
        cmap = font.getBestCmap()
        os2 = font["OS/2"]
        if not meta:
            meta = {
                "upm": font["head"].unitsPerEm,
                "cap": int(getattr(os2, "sCapHeight", 0) or 700),
                "xh": int(getattr(os2, "sxHeight", 0) or 500),
                "asc": int(font["hhea"].ascent),
                "desc": int(font["hhea"].descent),
            }
        spans = spans_by_file[path.name]
        classes = {}
        if "GDEF" in font and font["GDEF"].table.GlyphClassDef:
            classes = font["GDEF"].table.GlyphClassDef.classDefs
        init = medi = fina = {}
        ligs = {}
        if "GSUB" in font:
            init, medi, fina = (_single_subst(font, t) for t in ("init", "medi", "fina"))
            ligs = _ligatures(font, "rlig")
            ligs.update({k: v for k, v in _ligatures(font, "liga").items() if k not in ligs})
        for cp, glyph in sorted(cmap.items()):
            if not _in(cp, spans) or any(lo <= cp <= hi for lo, hi in SKIP_RANGES) or cp in adv:
                continue
            width = int(round(hmtx[glyph][0]))
            if classes.get(glyph) == 3:  # combining mark: the shaper gives it no advance
                marks.append(cp)
                adv[cp] = 0
                continue
            adv[cp] = width
            if glyph in init or glyph in medi or glyph in fina:
                forms[cp] = [
                    width,
                    int(round(hmtx[init[glyph]][0])) if glyph in init else None,
                    int(round(hmtx[medi[glyph]][0])) if glyph in medi else None,
                    int(round(hmtx[fina[glyph]][0])) if glyph in fina else None,
                ]
        if LAM in cmap and ligs:
            lam = cmap[LAM]
            lam_init, lam_medi = init.get(lam), medi.get(lam)
            for alef_cp in ALEFS:
                alef = cmap.get(alef_cp)
                if alef is None:
                    continue
                alef_fina = fina.get(alef, alef)
                iso = ligs.get((lam_init, alef_fina)) or ligs.get((lam, alef))
                fin = ligs.get((lam_medi, alef_fina)) or (fina.get(iso) if iso else None)
                if iso:
                    lig[alef_cp] = [
                        int(round(hmtx[iso][0])),
                        int(round(hmtx[fin][0])) if fin else int(round(hmtx[iso][0])),
                    ]
    widths = sorted(set(adv.values()) - {0})
    out = dict(meta)
    if len(widths) == 1:
        out["mono"] = widths[0]
        out["cps"] = sorted(adv)
    else:
        out["adv"] = {str(k): v for k, v in sorted(adv.items())}
    if forms:
        out["forms"] = {str(k): v for k, v in sorted(forms.items())}
    if lig:
        out["lig"] = {str(k): v for k, v in sorted(lig.items())}
    if marks:
        out["marks"] = sorted(marks)
    return out


def build(fonts_dir: Path) -> dict:
    spans = _css_ranges((fonts_dir / "fonts.css").read_text(encoding="utf-8"))
    files = sorted({name for names, _ in FACES.values() for name in names})
    return {
        "version": 1,
        "about": "Advance widths in font units, built by horus_render.charts.build_metrics from brand/fonts.",
        "source": {name: hashlib.sha256((fonts_dir / name).read_bytes()).hexdigest() for name in files},
        "faces": {
            key: _face([fonts_dir / n for n in names], location, spans) for key, (names, location) in FACES.items()
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    default = Path(__file__).resolve().parents[4] / "brand" / "fonts"
    parser.add_argument("--fonts", type=Path, default=default, help="the brand kit's fonts folder")
    parser.add_argument("--out", type=Path, default=DATA)
    args = parser.parse_args(argv)
    data = build(args.fonts)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, ensure_ascii=True, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {args.out} ({args.out.stat().st_size} bytes, {len(data['faces'])} faces)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
