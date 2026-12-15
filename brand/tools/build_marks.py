"""Build the Horus brand v2 marks and lockups as clean, font-independent SVG.

Usage: build_marks.py <founder assets dir> <founder fonts dir> <output dir>
Text is converted to outlines (HarfBuzz shaping, fontTools pens) so the files render the same everywhere.
"""
import re, sys, pathlib
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.boundsPen import BoundsPen

assets, fonts, out = map(pathlib.Path, sys.argv[1:4])
out.mkdir(parents=True, exist_ok=True)

GOLD, WHITE, INK, PLATINUM, RULE_DARK, RULE_LIGHT = "#D4AE5A", "#F1F2F4", "#08090B", "#F1F2F4", "#3A3F48", "#C9CCD2"

def clean(svg: str) -> str:
    svg = re.sub(r"<metadata>.*?</metadata>", "", svg, flags=re.S)
    svg = svg.replace(' xmlns:c2pa="http://c2pa.org/manifest"', "")
    return svg

mark_src = clean((assets / "horus-mark-gold.svg").read_text())
seal_src = clean((assets / "horus-seal-gold.svg").read_text())
for name in ("horus-mark-ink.svg", "horus-mark-platinum.svg"):
    s = clean((assets / name).read_text())
    print(name, "colours:", sorted(set(re.findall(r"#[0-9A-Fa-f]{6}", s))))
print("gold mark colours:", sorted(set(re.findall(r"#[0-9A-Fa-f]{6}", mark_src))))
print("seal colours:", sorted(set(re.findall(r"#[0-9A-Fa-f]{6}", seal_src))))

# the drawing elements of the mark, without the outer <svg>
mark_body = re.search(r"<svg[^>]*>(.*)</svg>", mark_src, re.S).group(1).strip()
mark_body = re.sub(r"\s*\n\s*", "\n  ", mark_body)

def mark_svg(colour: str, title="Horus") -> str:
    body = mark_body.replace("#D4AE5A", colour)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="3 19 114 96" role="img" aria-label="{title}">\n'
            f'  {body}\n</svg>\n')

(out / "horus-mark-gold.svg").write_text(mark_svg(GOLD))
(out / "horus-mark-ink.svg").write_text(mark_svg(INK))
(out / "horus-mark-platinum.svg").write_text(mark_svg(PLATINUM))
(out / "horus-mark.svg").write_text(mark_svg("currentColor"))

seal_body = re.search(r"<svg[^>]*>(.*)</svg>", seal_src, re.S).group(1).strip()
def seal_svg(colour: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" role="img" aria-label="Horus seal">\n'
            f'  {seal_body.replace("#D4AE5A", colour)}\n</svg>\n')
(out / "horus-seal-gold.svg").write_text(seal_svg(GOLD))
(out / "horus-seal-ink.svg").write_text(seal_svg(INK))
(out / "horus-seal.svg").write_text(seal_svg("currentColor"))

# ---- outlined text ---------------------------------------------------------
class Face:
    def __init__(self, path):
        self.tt = TTFont(str(path)); self.gs = self.tt.getGlyphSet()
        data = pathlib.Path(path).read_bytes()
        self.hbfont = hb.Font(hb.Face(data)); self.upem = self.tt["head"].unitsPerEm
    def shape(self, text, direction, script, lang):
        buf = hb.Buffer(); buf.add_str(text)
        buf.direction, buf.script, buf.language = direction, script, lang
        hb.shape(self.hbfont, buf, {"kern": True, "liga": True})
        return [(self.tt.getGlyphName(i.codepoint), p.x_advance, p.x_offset, p.y_offset)
                for i, p in zip(buf.glyph_infos, buf.glyph_positions)]
    def run(self, text, direction="ltr", script="Latn", lang="en", tracking=0.0):
        """Return (commands in font units at origin, ink bounds)."""
        x = 0.0; cmds = []; bp = BoundsPen(self.gs)
        for name, adv, xo, yo in self.shape(text, direction, script, lang):
            pen = SVGPathPen(self.gs)
            self.gs[name].draw(TransformPen(pen, (1, 0, 0, 1, x + xo, yo)))
            self.gs[name].draw(TransformPen(bp, (1, 0, 0, 1, x + xo, yo)))
            cmds.append(pen.getCommands()); x += adv + tracking
        return " ".join(c for c in cmds if c), bp.bounds

def placed(face, text, *, target_h=None, target_w=None, x=0.0, y_top=0.0, tracking_em=0.0, **kw):
    """Outline `text`, scale so the ink height (or width) matches, place ink box at x,y_top. Returns (path d, width, height)."""
    d, (x0, y0, x1, y1) = face.run(text, tracking=tracking_em * face.upem, **kw)
    s = (target_h / (y1 - y0)) if target_h else (target_w / (x1 - x0))
    tx, ty = x - x0 * s, y_top + y1 * s
    return f'<path transform="matrix({s:.5f} 0 0 {-s:.5f} {tx:.3f} {ty:.3f})" d="{d}"', (x1 - x0) * s, (y1 - y0) * s

def solve_tracking(face, text, target_h, target_w):
    """Tracking (in em) that makes the ink width of `text` equal target_w at the given cap height."""
    _, (x0, y0, x1, y1) = face.run(text, tracking=0.0)
    s = target_h / (y1 - y0)
    return ((target_w - (x1 - x0) * s) / (len(text) - 1)) / s / face.upem

display = Face(fonts / "HorusDisplay-Bold.ttf")
arabic = Face(fonts / "HorusArabic-Bold.ttf")

MARK_X0, MARK_X1, MARK_Y0, MARK_Y1 = 4.9, 115.1, 22.0, 112.0   # ink box of the mark in its own units
CAP_H, EN_W, AR_W = 34.2, 261.0, 160.0                          # measured from the briefing cover
TRACK = solve_tracking(display, "HORUS", CAP_H, EN_W)
GAP_MARK, GAP_RULE_A, GAP_RULE_B = 37.6, 42.4, 31.2
RULE_Y0, RULE_Y1 = 29.9, 101.6
PAD = 6.0

def lockup(kind: str, theme: str, arrangement: str = "ltr") -> str:
    word_col = WHITE if theme == "dark" else INK
    ar_col = GOLD if theme == "dark" else INK
    rule_col = RULE_DARK if theme == "dark" else RULE_LIGHT
    parts = []      # (element builder, width) laid out left to right
    en_y = 62.0 + 3.2 - CAP_H / 2          # optical centre of the eye, as on the cover
    def en(x):
        p, w, h = placed(display, "HORUS", target_h=CAP_H, x=x, y_top=en_y, tracking_em=TRACK)
        return p + f' fill="{word_col}"/>', w
    def ar(x):
        p, w, h = placed(arabic, "حورس", target_w=AR_W, x=x, y_top=0, direction="rtl", script="Arab", lang="ar")
        # re-place vertically centred on the same axis
        p2, w, h = placed(arabic, "حورس", target_w=AR_W, x=x, y_top=62.0 + 3.2 - h / 2 - 1.0, direction="rtl", script="Arab", lang="ar")
        return p2 + f' fill="{ar_col}"/>', w
    def rule(x):
        return f'<rect x="{x:.2f}" y="{RULE_Y0}" width="1.2" height="{RULE_Y1 - RULE_Y0:.1f}" fill="{rule_col}"/>', 1.2
    def mark(x):
        return f'<g transform="translate({x - MARK_X0:.2f} 0)">\n    {mark_body}\n  </g>', MARK_X1 - MARK_X0
    if kind == "bilingual":
        seq = [mark, GAP_MARK, en, GAP_RULE_A, rule, GAP_RULE_B, ar]
        if arrangement == "rtl":
            seq = [en, GAP_RULE_A, rule, GAP_RULE_B, ar, GAP_MARK, mark]
    elif kind == "en":
        seq = [mark, GAP_MARK, en]
    else:  # ar
        seq = [ar, GAP_MARK, mark] if arrangement == "rtl" else [mark, GAP_MARK, ar]
    x = 0.0; els = []
    for item in seq:
        if callable(item):
            el, w = item(x); els.append(el); x += w
        else:
            x += item
    label = {"bilingual": "Horus | حورس", "en": "Horus", "ar": "حورس"}[kind]
    vb = f"{-PAD:.1f} {MARK_Y0 - PAD:.1f} {x + 2 * PAD:.1f} {MARK_Y1 - MARK_Y0 + 2 * PAD:.1f}"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" role="img" aria-label="{label}">\n  '
            + "\n  ".join(els) + "\n</svg>\n")

for kind in ("bilingual", "en", "ar"):
    for theme in ("dark", "light"):
        for arr in (("ltr", "rtl") if kind != "en" else ("ltr",)):
            suffix = "" if (kind == "en" or arr == "ltr") else "-rtl"
            (out / f"horus-lockup-{kind}-on-{theme}{suffix}.svg").write_text(lockup(kind, theme, arr))

# wordmarks alone (outlined), for places that set the mark separately
p, w, h = placed(display, "HORUS", target_h=CAP_H, x=0, y_top=0, tracking_em=TRACK)
(out / "horus-wordmark-en.svg").write_text(
    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.1f} {h:.1f}" role="img" aria-label="Horus">\n  {p} fill="currentColor"/>\n</svg>\n')
p, w, h = placed(arabic, "حورس", target_w=AR_W, x=0, y_top=0, direction="rtl", script="Arab", lang="ar")
(out / "horus-wordmark-ar.svg").write_text(
    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.1f} {h:.1f}" role="img" aria-label="حورس">\n  {p} fill="currentColor"/>\n</svg>\n')

# favicon and app icon: gold mark on an obsidian tile
(out / "favicon.svg").write_text(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">\n'
    '  <rect width="128" height="128" rx="24" fill="#08090B"/>\n'
    f'  <g transform="translate(64 64) scale(0.86) translate(-60 -67)">\n    {mark_body}\n  </g>\n</svg>\n')
for f in sorted(out.glob("*.svg")):
    print(f"{f.name:44s} {f.stat().st_size:6d} bytes")
