#!/usr/bin/env python3
"""Assemble the Horus brand manual into one self-contained HTML file.

    python3 brand/tools/build_manual.py                 writes brand/horus-brand-manual.html
    python3 brand/tools/build_manual.py --out FILE      writes somewhere else (for a preview)

Source:  brand/tools/manual-src/   manual.html, sections/*.html, css/*.css, manual.js, files.json
Kit:     brand/README.md, brand/assets/tokens.css, brand/assets/*.svg, brand/fonts/fonts.css + *.woff2

Standard library only. The output makes no external request: the fonts are inlined as base64, the
kit's SVG files are inlined once as a sprite, and every colour value, contrast ratio, positioning
line and file entry is read from the kit when the manual is built. Rebuild after any change to the
kit and the manual follows it. The script prints what it inlined and warns where the kit and the
manual's source have drifted apart.

Directives in the source (double curly braces):

    include PATH              another source file, processed the same way
    css PATH [slide|doc]      a stylesheet. "slide": lower-case px become units of the 1920 px slide
                              canvas, so the sheet is written in the canvas's own pixels. "doc": pt and
                              mm become units of the A4 page. Write PX (capitals) for a true pixel.
    tokens | fonts | script   the kit's tokens.css, its fonts.css with the fonts inlined, manual.js
    sprite                    the kit SVGs used on the page, as symbols
    kit NAME [attributes]     one kit SVG drawn from the sprite (NAME is the file name without .svg)
    need NAME                 puts a kit SVG in the sprite without drawing it (for a part that refers to it)
    hex TOKEN                 the value of a token in tokens.css, for example: hex --h-gold
    cr FG BG                  measured WCAG 2 contrast ratio of FG on BG, for example: cr --h-gold --h-obsidian
    use FG BG                 what that ratio allows FG to carry on BG
    swatch TOKEN on GROUND... :: role [:: verdict]
                              one row of the colour tables: value, role, measured contrast, verdict
    positioning LANG PART     the positioning line from brand/README.md (LANG en|ar, PART lead|rest)
    files                     the kit's file index (descriptions in manual-src/files.json)
    chart-vars | chart-source the exhibit palette as CSS variables, and where it was read from
    chart-rules               the rules stated in the renderer's chart-theme.json, as list items
    chart NAME LANG           an example exhibit from manual-src/charts.json, drawn in en or ar
    chart-swatches THEME      the exhibit palette of one theme (obsidian|paper) as swatches
"""
import base64
import html
import json
import pathlib
import re
import sys

TOOLS = pathlib.Path(__file__).resolve().parent
BRAND = TOOLS.parent
SRC = TOOLS / "manual-src"
ASSETS, FONTS = BRAND / "assets", BRAND / "fonts"
CHART_THEME = BRAND.parent / "plugin/skills/horus-deliverables/assets/chart-theme.json"
OUT = BRAND / "horus-brand-manual.html"

warnings = []


def warn(message):
    warnings.append(message)


def read(path):
    return pathlib.Path(path).read_text(encoding="utf-8")


# ---- tokens and contrast ------------------------------------------------------------------------

TOKENS_CSS = read(ASSETS / "tokens.css")
TOKENS = dict(re.findall(r"(--h-[\w-]+)\s*:\s*([^;]+);", TOKENS_CSS))
COLOUR_TOKENS = {k for k, v in TOKENS.items() if re.match(r"#|rgba\(", v.strip())}
tokens_shown = set()


def token(name, shown=False):
    if name not in TOKENS:
        sys.exit(f"build_manual: token {name} is not in tokens.css")
    if shown:
        tokens_shown.add(name)
    return TOKENS[name].strip()


def rgb(value, ground=None):
    """Colour as (r, g, b) in 0..255. An rgba() value is composited over `ground`."""
    value = value.strip()
    m = re.fullmatch(r"#([0-9A-Fa-f]{6})", value)
    if m:
        return tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4))
    m = re.fullmatch(r"rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([\d.]+)\s*\)", value)
    if m and ground is not None:
        a = float(m.group(4))
        return tuple(round(int(m.group(i + 1)) * a + ground[i] * (1 - a)) for i in range(3))
    sys.exit(f"build_manual: cannot read the colour {value!r}")


def luminance(colour):
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in colour)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def resolve(value):
    """A token name (--h-gold) or a literal colour."""
    return token(value) if value.startswith("--") else value


def contrast(fg, bg):
    ground = rgb(resolve(bg))
    a, b = luminance(rgb(resolve(fg), ground)), luminance(ground)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def allowance(ratio):
    """What a foreground colour may carry at this ratio (WCAG 2.2: 4.5 for text, 3 for large text and graphics)."""
    if ratio >= 4.5:
        return ("text", "Any text")
    if ratio >= 3:
        return ("large", "Large text and lines only")
    return ("none", "No text")


def swatch(arg):
    """One row of the colour tables. Source form:
           swatch TOKEN on GROUND [GROUND ...] :: role [:: verdict in our own words]
    The hex value, the contrast on each ground and (unless given) the verdict are computed."""
    head, _, rest = arg.partition("::")
    role, _, verdict = (part.strip() for part in rest.partition("::"))
    names = head.split()
    name, grounds = names[0], [n for n in names[1:] if n != "on"]
    value = token(name, shown=True)
    ratios = "".join(
        f'<span><b>{contrast(name, g):.1f}</b> on {g[4:].replace("-", " ")}</span>' for g in grounds)
    if verdict:
        use = f'<span class="use use-own">{verdict}</span>'
    else:
        cls, words = allowance(contrast(name, grounds[0]))
        use = f'<span class="use use-{cls}">{words}</span>'
    return (f'<div class="tok"><i class="sw" style="background:var({name})"></i>'
            f'<div class="tok-id"><code>{name}</code><span>{html.escape(value)}</span></div>'
            f'<p class="tok-role">{role}</p><div class="tok-side"><div class="tok-cr">{ratios}</div>{use}</div></div>')


# ---- fonts --------------------------------------------------------------------------------------

def unicode_ranges(block):
    m = re.search(r"unicode-range\s*:\s*([^;}]+)", block)
    ranges = []
    for part in (m.group(1).split(",") if m else []):
        lo, _, hi = part.strip()[2:].partition("-")
        ranges.append((int(lo, 16), int(hi or lo, 16)))
    return ranges


def fonts_css(page):
    """fonts.css with each file the page needs inlined as base64. A face whose unicode-range the page
    never touches is left out (its rule would never load the file anyway)."""
    used = {ord(ch) for ch in html.unescape(page)}
    out, kept, dropped, size = [], [], [], 0
    for block in re.findall(r"@font-face\s*\{[^}]*\}", read(FONTS / "fonts.css")):
        name = re.search(r'url\("([^"]+)"\)', block).group(1)
        ranges = unicode_ranges(block)
        if ranges and not any(lo <= cp <= hi for cp in used for lo, hi in ranges):
            dropped.append(name)
            continue
        data = (FONTS / name).read_bytes()
        size += len(data)
        kept.append(name)
        uri = "data:font/woff2;base64," + base64.b64encode(data).decode("ascii")
        out.append(block.replace(f'url("{name}")', f"url({uri})"))
    print(f"  fonts inlined: {len(kept)} files, {size / 1024:.0f} KB before base64")
    if dropped:
        print("  fonts left out (no character on the page needs them): " + ", ".join(dropped))
    return "\n".join(out)


# ---- kit SVGs -----------------------------------------------------------------------------------

sprite_names = []


def kit_svg(name):
    path = ASSETS / f"{name}.svg"
    if not path.exists():
        sys.exit(f"build_manual: the kit has no {name}.svg")
    text = read(path)
    m = re.search(r"<svg\b([^>]*)>(.*)</svg>", text, re.S)
    x, y, w, h = (float(v) for v in re.search(r'viewBox="([^"]+)"', m.group(1)).group(1).split())
    label = re.search(r'aria-label="([^"]*)"', m.group(1))
    inner = re.sub(r">\s+<", "><", m.group(2).strip())
    return (x, y, w, h), (label.group(1) if label else ""), inner


def kit(name, attrs=""):
    if name not in sprite_names:
        sprite_names.append(name)
    (_, _, w, h), label, _ = kit_svg(name)
    if "aria-" not in attrs and "role=" not in attrs:
        attrs += f' role="img" aria-label="{label or "Horus"}"'
    return (f'<svg {attrs.strip()} viewBox="0 0 {w:g} {h:g}" style="aspect-ratio:{w:g}/{h:g}">'
            f'<use href="#kit-{name}" width="{w:g}" height="{h:g}"/></svg>')


def sprite():
    symbols = []
    for name in sprite_names:
        (x, y, w, h), _, inner = kit_svg(name)
        symbols.append(f'<symbol id="kit-{name}" viewBox="{x:g} {y:g} {w:g} {h:g}">{inner}</symbol>')
    print(f"  kit SVGs inlined: {len(symbols)} ({', '.join(sprite_names)})")
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" aria-hidden="true" '
            'style="position:absolute;overflow:hidden">' + "".join(symbols) + "</svg>")


# ---- positioning, file index, exhibit palette ---------------------------------------------------

def positioning(lang, part):
    lines = re.findall(r"^> \*\*(.+?)\*\*\s*(.+?)\s*$", read(BRAND / "README.md"), re.M)
    by_lang = {("ar" if re.search(r"[؀-ۿ]", lead) else "en"): (lead, rest) for lead, rest in lines}
    if lang not in by_lang:
        sys.exit(f"build_manual: no {lang} positioning line in brand/README.md")
    return html.escape(by_lang[lang][0 if part == "lead" else 1], quote=False)


def file_index():
    notes = json.loads(read(SRC / "files.json"))
    found = sorted(str(p.relative_to(BRAND)) for p in BRAND.rglob("*")
                   if p.is_file() and "manual-src" not in p.parts and not p.name.startswith("."))
    rows = []
    for group in notes["groups"]:
        entries = [f for f in found if re.fullmatch(group["match"], f)]
        if not entries:
            warn(f"file index: nothing in the kit matches {group['match']}")
            continue
        rows.append(f'<tr class="grp"><th colspan="2" scope="colgroup">{group["title"]}</th></tr>')
        for f in entries:
            found.remove(f)
            note = notes["files"].get(f) or next((v for k, v in notes["patterns"].items() if re.fullmatch(k, f)), None)
            if note is None:
                warn(f"file index: {f} has no description in manual-src/files.json")
                note = "New in the kit. Not yet described in this manual."
            rows.append(f'<tr><td><code>{f}</code></td><td>{note}</td></tr>')
    for f in found:
        warn(f"file index: {f} is in brand/ but in no group of manual-src/files.json")
    return "\n".join(rows)


HEX6 = re.compile(r"#[0-9A-Fa-f]{6}$")


def chart_theme():
    """The exhibit theme of the deliverables skill, when it carries the two brand themes; else None."""
    try:
        theme = json.loads(read(CHART_THEME))
    except (OSError, ValueError):
        return None
    themes = theme.get("themes")
    if isinstance(themes, dict) and all(isinstance(themes.get(n), dict) for n in ("obsidian", "paper")):
        return theme
    return None


def chart_palette():
    """Exhibit colours for the two themes as {theme: {name: hex}}, and whether they came from
    chart-theme.json (True) or had to be derived from tokens.css (False)."""
    t = token
    pal = {
        "obsidian": {"hi": t("--h-gold"), "hi-text": t("--h-gold"), "on-hi": t("--h-obsidian"),
                     "n1": t("--h-text"), "n2": t("--h-label"), "n3": t("--h-label"), "n4": t("--h-muted"), "n5": t("--h-rule-strong"),
                     "context": t("--h-muted"), "track": t("--h-rule"), "axis": t("--h-rule-strong"), "grid": t("--h-rule"),
                     "title": t("--h-white"), "body": t("--h-text"), "label": t("--h-label"), "muted": t("--h-muted"),
                     "pos": t("--h-positive"), "neg": t("--h-negative"), "caution": t("--h-caution")},
        "paper": {"hi": t("--h-gold-deep"), "hi-text": t("--h-gold-deep"), "on-hi": t("--h-paper"),
                  "n1": t("--h-ink-2"), "n2": t("--h-ink-3"), "n3": t("--h-ink-3"), "n4": t("--h-ink-4"), "n5": t("--h-rule-paper-strong"),
                  "context": t("--h-ink-4"), "track": t("--h-rule-paper"), "axis": t("--h-rule-paper-strong"), "grid": t("--h-rule-paper"),
                  "title": t("--h-ink"), "body": t("--h-ink-2"), "label": t("--h-ink-3"), "muted": t("--h-ink-4"),
                  "pos": t("--h-positive-paper"), "neg": t("--h-negative-paper"), "caution": t("--h-gold-deep")},
    }
    theme = chart_theme()
    if not theme:
        print("  chart-theme.json does not carry obsidian and paper themes: exhibit palette derived from tokens.css")
        return pal, False
    keys = {"hi": "accent", "hi-text": "accent_text", "on-hi": "on_accent", "context": "context", "track": "track",
            "axis": "rule_strong", "grid": "rule", "pos": "positive", "neg": "negative", "caution": "caution"}
    for name in pal:
        d = theme["themes"][name]
        found = {k: d.get(v) for k, v in keys.items()}
        ink = d.get("ink") if isinstance(d.get("ink"), dict) else {}
        found.update({k: ink.get(k) for k in ("title", "body", "label", "muted")})
        for i, v in enumerate((d.get("neutral") or [])[:5]):
            found[f"n{i + 1}"] = v
        for i, v in enumerate((d.get("categorical") or [])[:4]):
            found[f"c{i + 1}"] = v
        for k, v in found.items():
            if isinstance(v, str) and HEX6.match(v):
                pal[name][k] = v.upper()
    return pal, True


def chart_vars():
    pal, _ = chart_palette()
    rule = lambda sel, d: sel + "{" + ";".join(f"--x-{k}:{v}" for k, v in d.items()) + "}"
    return rule(":root,.h-theme-obsidian", pal["obsidian"]) + "\n" + rule(".h-theme-paper", pal["paper"])


def chart_source():
    _, from_theme = chart_palette()
    theme = chart_theme() or {}
    if from_theme:
        return ("The exhibit palette on this page is read from <code>chart-theme.json</code> "
                f"(<code>{html.escape(str(theme.get('name', 'unnamed')))}</code>) in the deliverables skill, the file the chart renderer "
                "draws from. It is derived from <code>tokens.css</code>.")
    return "The exhibit palette on this page is derived from <code>tokens.css</code>; the deliverables skill carries no brand theme yet."


def chart_rules():
    """The rules the renderer's theme states, as list items; a short list of our own when it states none."""
    theme = chart_theme() or {}
    rules = [r for r in theme.get("rules", []) if isinstance(r, str)] or [
        "Gold marks the one thing the title is about; everything else is drawn in the neutral ramp.",
        "Labels sit on the data. A legend appears only when direct labels cannot carry the series names.",
        "Bars start at zero.",
        "Every exhibit carries its unit and its source.",
        "Corners are square. No gradients, shadows, 3D, rotated text or dual axes.",
    ]
    out = []
    for i, r in enumerate(rules, 1):
        lead, _, rest = r.partition(". ")
        lead = lead if rest else r.rstrip(".")
        out.append(f'<li><span class="n">{i:02d}</span><span class="v"><b>{html.escape(lead.rstrip("."))}.</b> {html.escape(rest)}</span></li>')
    return "\n".join(out)


def chart_swatches(theme_name):
    """Swatch strip of the exhibit palette for one theme: role, colour, hex."""
    pal, _ = chart_palette()
    d = pal[theme_name]
    theme = chart_theme() or {}
    ground = (theme.get("themes", {}).get(theme_name, {}) or {}).get("surface") or token("--h-obsidian" if theme_name == "obsidian" else "--h-paper")
    groups = [("Highlight", ["hi"]), ("Neutral ramp", ["n1", "n2", "n3", "n4", "n5"]), ("Context", ["context"]),
              ("Gain, loss", ["pos", "neg"]), ("Equal series", [k for k in ("c1", "c2", "c3", "c4") if k in d])]
    out = []
    for title, names in groups:
        if not names:
            continue
        chips = "".join(
            f'<i style="background:{d[n]}" title="{contrast(d[n], ground):.1f} to 1 on the ground"></i>' for n in names)
        codes = " ".join(d[n] for n in names) if len(names) < 3 else f"{d[names[0]]} to {d[names[-1]]}"
        out.append(f'<div class="xsw" style="--k:{len(names)}"><div class="xsw-chips">{chips}</div><span class="xsw-t">{title}</span><span class="xsw-c">{codes}</span></div>')
    return "\n".join(out)


# ---- example exhibits ---------------------------------------------------------------------------
# Three small charts drawn from manual-src/charts.json, once in Arabic and once in English, in the
# exhibit palette above (CSS variables --x-*, so the same drawing serves obsidian and paper).
# Arabic mirrors the category order; a time axis never mirrors.

def chart(name, lang):
    spec = json.loads(read(SRC / "charts.json")).get(name)
    if not spec:
        sys.exit(f"build_manual: no chart '{name}' in charts.json")
    rtl = lang == "ar"
    W, H = 720, 372
    out = []
    num = lambda v: ("−" if v < 0 else "") + f"{abs(v):g}"
    ltr = lambda t: ("‎" + t) if rtl else t            # keeps a sign or a per cent on its own side

    def text(x, y, value, cls, align="center"):
        anchor = {"center": "middle", "left": "end" if rtl else "start", "right": "start" if rtl else "end"}[align]
        out.append(f'<text class="{cls}" x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}">{html.escape(value)}</text>')

    def labels(cx, y, lines, hi):
        for i, line in enumerate(lines):
            text(cx, y + i * 19, line, "xc" + (" hi" if hi and i == 0 else "") if i == 0 else "xc2")

    x0, x1, base = 28, W - 28, 286
    if spec["type"] in ("bar", "waterfall"):
        items = spec["bars"] if spec["type"] == "bar" else spec["steps"]
        n = len(items)
        slot = (x1 - x0) / n
        bw = min(118, slot * 0.6)
        centre = lambda i: x0 + slot * ((n - 1 - i if rtl else i) + 0.5)
        top = 62 if spec.get("bracket") else 34
        y = lambda v: base - (base - top) * v / spec["max"]
        tops, level = [], 0.0
        for i, it in enumerate(items):
            v, hi, cx = it["v"], it.get("hi"), centre(i)
            if spec["type"] == "bar" or it.get("total"):
                a, b, level = y(v), base, v
                tone = "hi" if hi else ("n2" if spec["type"] == "waterfall" else "ctx")
            else:
                a, b = sorted((y(level), y(level + v)))
                prev = centre(i - 1)
                edge = (bw / 2) * (-1 if rtl else 1)
                out.append(f'<path class="xk" d="M{prev + edge:.1f} {y(level):.1f}H{cx + edge:.1f}"/>')
                level, tone = level + v, "n4"
            if spec["type"] == "waterfall" and it.get("total") and i:
                prev, edge = centre(i - 1), (bw / 2) * (-1 if rtl else 1)
                out.append(f'<path class="xk" d="M{prev + edge:.1f} {a:.1f}H{cx + edge:.1f}"/>')
            out.append(f'<rect class="xb {tone}" x="{cx - bw / 2:.1f}" y="{a:.1f}" width="{bw:.1f}" height="{b - a:.1f}"/>')
            text(cx, a - 10, ltr(num(v)), "xv hi" if hi else "xv")
            labels(cx, base + 26, it[lang], hi)
            tops.append(a)
        br = spec.get("bracket")
        if br:
            xa, xb = centre(br["from"]), centre(br["to"])
            ya, yb, yl = tops[br["from"]] - 34, tops[br["to"]] - 34, min(tops) - 50
            mid = (xa + xb) / 2
            out.append(f'<path class="xbr" d="M{xa:.1f} {ya:.1f}V{yl:.1f}H{xb:.1f}V{yb:.1f}"/>')
            out.append(f'<rect class="xbx" x="{mid - 31:.1f}" y="{yl - 12:.1f}" width="62" height="24"/>')
            text(mid, yl + 5, ltr(br["label"]), "xbl")
        out.append(f'<path class="xa" d="M{x0} {base}.5H{x1}"/>')
    else:
        years, suffix = spec["years"], spec.get("suffix", "")
        xa, xb, top = 66, 536, 30
        x = lambda i: xa + (xb - xa) * i / (len(years) - 1)
        y = lambda v: base - (base - top) * v / spec["max"]
        for g in range(0, 5):
            v = spec["max"] * g / 4
            out.append(f'<path class="{"xa" if g == 0 else "xg"}" d="M{xa - 14} {y(v):.1f}H{xb + 14}"/>')
            text(xa - 22, y(v) + 4, ltr(f"{v:g}{suffix if g == 4 else ''}"), "xt", "right")
        for i, year in enumerate(years):
            text(x(i), base + 24, str(year), "xt")
        for sr in spec["series"]:
            hi = sr.get("hi")
            cls = "hi" if hi else ("ref" if sr.get("ref") else sr.get("tone", "n3"))
            pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(sr["v"]))
            out.append(f'<polyline class="xl {cls}" points="{pts}"/>')
            ex, ey = x(len(years) - 1), y(sr["v"][-1])
            out.append(f'<rect class="xm {cls}" x="{ex - 4:.1f}" y="{ey - 4:.1f}" width="8" height="8"/>')
            text(ex + 16, ey + 5, ltr(f"{sr['v'][-1]:g}{suffix}"), "xv sm" + (" hi" if hi else ""), "left")
            text(ex + 62, ey + 5, sr[lang], "xc" + (" hi" if hi else ""), "left")
        start = spec.get("start")
        if start:
            out.append(f'<rect class="xm n1" x="{xa - 4:.1f}" y="{y(spec["series"][0]["v"][0]) - 4:.1f}" width="8" height="8"/>')
            text(xa + 2, y(spec["series"][0]["v"][0]) + 22, start[lang], "xc2", "left")
    attrs = f'class="xch" viewBox="0 0 {W} {H}" lang="{lang}" preserveAspectRatio="x{"Max" if rtl else "Min"}YMid meet" role="img"'
    if rtl:
        attrs += ' direction="rtl"'
    return f'<svg {attrs}>' + "".join(out) + "</svg>"


# ---- stylesheets written in canvas or page units ------------------------------------------------

def canvas_units(css, mode):
    if mode == "slide":      # 1 px of the 1920 px canvas
        return re.sub(r"(?<![\w.#])(-?\d*\.?\d+)px\b", r"calc(\1 * var(--u))", css)
    if mode == "doc":        # points and millimetres of the A4 page
        css = re.sub(r"(?<![\w.#])(-?\d*\.?\d+)pt\b", r"calc(\1 * var(--pt))", css)
        return re.sub(r"(?<![\w.#])(-?\d*\.?\d+)mm\b", r"calc(\1 * var(--mm))", css)
    return css


# ---- assembly -----------------------------------------------------------------------------------

DIRECTIVE = re.compile(r"\{\{\s*([a-z-]+)((?:\s+[^{}]*?)?)\s*\}\}")


def expand(text, depth=0):
    if depth > 8:
        sys.exit("build_manual: includes nested too deeply")

    def run(m):
        name, arg = m.group(1), m.group(2).strip()
        args = arg.split()
        if name == "include":
            return expand(read(SRC / arg), depth + 1)
        if name == "css":
            return expand(canvas_units(read(SRC / args[0]), args[1] if len(args) > 1 else ""), depth + 1)
        if name == "tokens":
            return TOKENS_CSS
        if name == "script":
            return read(SRC / "manual.js")
        if name == "kit":
            return kit(args[0], arg[len(args[0]):].strip())
        if name == "need":
            kit(args[0])
            return ""
        if name == "hex":
            return token(args[0], shown=True)
        if name == "cr":
            return f"{contrast(args[0], args[1]):.1f}"
        if name == "swatch":
            return swatch(arg)
        if name == "token-count":
            return str(len(COLOUR_TOKENS))
        if name == "use":
            cls, words = allowance(contrast(args[0], args[1]))
            return f'<span class="use use-{cls}">{words}</span>'
        if name == "positioning":
            return positioning(args[0], args[1])
        if name == "files":
            return file_index()
        if name == "chart":
            return chart(args[0], args[1])
        if name == "chart-vars":
            return chart_vars()
        if name == "chart-source":
            return chart_source()
        if name == "chart-rules":
            return chart_rules()
        if name == "chart-swatches":
            return chart_swatches(arg.strip())
        return m.group(0)        # fonts and sprite are filled in last
    return DIRECTIVE.sub(run, text)


def lint(page):
    """Checks that hold for a public, self-contained brand artefact."""
    body = re.sub(r"url\(data:[^)]*\)", "", page)
    for m in re.finditer(r'(?:src|href)\s*=\s*"(?!#|data:)([^"]*)"', body):
        if not m.group(1).startswith("https://horushq.ai"):
            warn(f"external reference: {m.group(1)[:80]}")
    for m in re.finditer(r"url\(\s*['\"]?(?!data:|#)([^)'\"]+)", body):
        warn(f"external url() in CSS: {m.group(1)[:80]}")
    if "@import" in body:
        warn("an @import survived in the output")
    for ch, name in (("—", "em-dash"), ("–", "en-dash")):
        if ch in body:
            at = body.index(ch)
            warn(f"{name} in the text near: {body[max(0, at - 40):at + 20]!r}")
    for m in re.finditer(r"[\w.+-]+@[\w-]+\.[\w.-]+", body):
        if not m.group(0).endswith(("@horushq.ai", "@ministry.example")):
            warn(f"an email address outside horushq.ai: {m.group(0)}")
    for m in re.finditer(r"\+\d[\d  -]{8,}\d", re.sub(r"<(style|script|svg)\b.*?</\1>", "", body, flags=re.S)):
        warn(f"something that reads as a phone number: {m.group(0)}")
    for m in re.finditer(r"\{\{[^}]*\}\}", body):
        warn(f"unresolved directive: {m.group(0)[:60]}")
    for missing in sorted(COLOUR_TOKENS - tokens_shown):
        warn(f"colour token {missing} is in tokens.css but the manual does not show it")


def build(out):
    print("Building the Horus brand manual")
    page = expand(read(SRC / "manual.html"))
    page = page.replace("{{sprite}}", sprite())
    page = page.replace("{{fonts}}", fonts_css(page))
    lint(page)
    out.write_text(page, encoding="utf-8")
    print(f"  wrote {out} ({out.stat().st_size / 1024:.0f} KB)")
    for w in warnings:
        print("  WARNING " + w)
    return 1 if warnings else 0


if __name__ == "__main__":
    target = OUT
    if "--out" in sys.argv:
        target = pathlib.Path(sys.argv[sys.argv.index("--out") + 1]).resolve()
    sys.exit(build(target))
