"""The exhibit gallery: every example spec on a slide-size page, in both themes and both languages.

    python -m horus_render.charts.gallery --out <folder> [--only name,name] [--theme obsidian] [--lang ar] [--no-shots]

Writes one HTML page per theme and language (each example as a 1920 by 1080 slide with its action
title, the exhibit, and the source line, set in the brand fonts), a PNG of every slide and a
contact sheet per page. Screenshots need Google Chrome; cropping them needs Pillow. This is a
review tool: it is how the exhibits were designed, and how a change to them should be checked.
"""

from __future__ import annotations

import argparse
import html
import json
import shutil
import subprocess
from pathlib import Path

from . import render_chart
from .text import FONT_STACKS

EXAMPLES = Path(__file__).parent / "examples"
REPO = Path(__file__).resolve().parents[4]
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SLIDE_W, SLIDE_H = 1920, 1080
BOXES = {"wide": (1748, 640), "std": (1100, 640), "half": (860, 640)}

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{background:#000}
.slide{width:1920px;height:1080px;position:relative;background:var(--bg);color:var(--body);font-family:var(--h-font-sans);overflow:hidden}
.eyebrow{position:absolute;top:56px;inset-inline-start:86px;font:500 22px/1 var(--h-font-mono);letter-spacing:.3em;text-transform:uppercase;color:var(--accent)}
.title{position:absolute;top:104px;inset-inline:86px 200px;font:700 52px/1.14 var(--h-font-sans);color:var(--title);letter-spacing:-.005em}
.exhead{position:absolute;top:262px;inset-inline:86px;display:flex;align-items:baseline;gap:22px}
.exhead b{font:600 25px/1.2 var(--h-font-sans);color:var(--title)}
.exhead span{font:400 18px/1.2 var(--h-font-mono);color:var(--label);letter-spacing:.04em}
.exhibit{position:absolute;top:322px;inset-inline-start:86px;line-height:0}
.foot{position:absolute;bottom:38px;inset-inline:86px;display:flex;align-items:center;gap:60px;font:400 18px/1 var(--h-font-mono);color:var(--muted)}
.foot img{height:22px}.foot .src{flex:1}.foot .conf{letter-spacing:.3em}.foot .pg{font-weight:500;color:var(--accent)}
[lang=ar] .eyebrow{font:500 24px/1 var(--h-font-ar);letter-spacing:0}
[lang=ar] .title{font:700 46px/1.4 var(--h-font-ar-display);top:96px;letter-spacing:0}
[lang=ar] .exhead b{font:600 25px/1.3 var(--h-font-ar-display)}
[lang=ar] .exhead span{font:500 18px/1.3 var(--h-font-ar);letter-spacing:0}
[lang=ar] .foot{font:400 18px/1 var(--h-font-ar)}[lang=ar] .foot .conf{letter-spacing:0}
[lang=ar] .foot .pg{font-family:var(--h-font-mono)}
.sheet{padding:60px 86px;background:var(--bg);width:1920px}
.sheet h2{font:600 30px/1.2 var(--h-font-sans);color:var(--title);margin:0 0 30px}
.sheet .cell{display:inline-block;vertical-align:top;margin:0 40px 60px 0;line-height:0}
"""


def load_examples(only: list[str] | None = None) -> list[dict]:
    out = []
    for path in sorted(EXAMPLES.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        data["name"] = path.stem
        if only and not any(o in path.stem for o in only):
            continue
        out.append(data)
    return out


def _copy_brand(out: Path) -> None:
    brand = REPO / "brand"
    (out / "brand" / "fonts").mkdir(parents=True, exist_ok=True)
    (out / "brand" / "assets").mkdir(parents=True, exist_ok=True)
    for src in list((brand / "fonts").glob("*.woff2")) + [brand / "fonts" / "fonts.css"]:
        shutil.copy2(src, out / "brand" / "fonts" / src.name)
    for name in ("tokens.css", "horus-lockup-en-on-dark.svg", "horus-lockup-en-on-light.svg", "horus-lockup-ar-on-dark-rtl.svg", "horus-lockup-ar-on-light-rtl.svg"):
        if (brand / "assets" / name).exists():
            shutil.copy2(brand / "assets" / name, out / "brand" / "assets" / name)


def slide_html(example: dict, theme: str, lang: str, page: int, numerals: str = "latn") -> str:
    spec = example[lang]
    meta = example.get("slide", {}).get(lang, {})
    w, h = BOXES[example.get("box", "wide")]
    svg = render_chart(spec, width=w, height=h, theme=theme, lang=lang, numerals=numerals, header=False)
    lockup = {
        ("en", "obsidian"): "horus-lockup-en-on-dark.svg", ("en", "paper"): "horus-lockup-en-on-light.svg",
        ("ar", "obsidian"): "horus-lockup-ar-on-dark-rtl.svg", ("ar", "paper"): "horus-lockup-ar-on-light-rtl.svg",
    }[(lang, theme)]
    source = spec.get("source", "")
    src = (("المصدر: " if lang == "ar" else "Source: ") + source) if source else ""
    conf = "توضيحي" if lang == "ar" else "ILLUSTRATIVE"
    e = html.escape
    return (
        f'<section class="slide h-theme-{theme}" lang="{lang}" dir="{"rtl" if lang == "ar" else "ltr"}" data-name="{e(example["name"])}">'
        f'<div class="eyebrow">{e(meta.get("eyebrow", example["name"]))}</div>'
        f'<h1 class="title">{e(meta.get("title", ""))}</h1>'
        f'<div class="exhead"><b>{e(spec.get("title", ""))}</b><span>{e(spec.get("unit", ""))}</span></div>'
        f'<div class="exhibit">{svg}</div>'
        f'<div class="foot"><img src="brand/assets/{lockup}" alt=""><span class="src">{e(src)}</span><span class="conf">{conf}</span><span class="pg">{page}</span></div>'
        "</section>"
    )


def page_html(body: str, title: str) -> str:
    return (
        '<!doctype html><html><head><meta charset="utf-8"><title>' + html.escape(title) + "</title>"
        '<link rel="stylesheet" href="brand/fonts/fonts.css"><link rel="stylesheet" href="brand/assets/tokens.css">'
        f"<style>{CSS}</style></head><body>{body}</body></html>"
    )


def screenshot(page: Path, png: Path, width: int, height: int) -> bool:
    if not Path(CHROME).exists():
        return False
    cmd = [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--allow-file-access-from-files",
           "--virtual-time-budget=4000", f"--window-size={width},{height}", f"--screenshot={png}", page.as_uri()]
    subprocess.run(cmd, capture_output=True, timeout=180, check=False)
    return png.exists()


def build(out: Path, themes=("obsidian", "paper"), langs=("ar", "en"), only: list[str] | None = None, shots: bool = True, numerals: str = "latn") -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    _copy_brand(out)
    examples = load_examples(only)
    made: list[Path] = []
    for theme in themes:
        for lang in langs:
            tag = f"{theme}-{lang}" + ("-arab" if numerals == "arab" else "")
            slides = [slide_html(ex, theme, lang, i + 1, numerals) for i, ex in enumerate(examples)]
            page = out / f"gallery-{tag}.html"
            page.write_text(page_html("".join(slides), f"Horus exhibits, {theme}, {lang}"), encoding="utf-8")
            made.append(page)
            if not shots:
                continue
            folder = out / tag
            folder.mkdir(exist_ok=True)
            chunk = 12
            for start in range(0, len(examples), chunk):
                part = examples[start : start + chunk]
                part_page = out / f".part-{tag}-{start}.html"
                part_page.write_text(page_html("".join(slides[start : start + chunk]), "part"), encoding="utf-8")
                tall = out / f".part-{tag}-{start}.png"
                if screenshot(part_page, tall, SLIDE_W, SLIDE_H * len(part)):
                    made += _crop(tall, folder, [f"{start + i + 1:02d}-{ex['name']}" for i, ex in enumerate(part)])
                    tall.unlink(missing_ok=True)
                part_page.unlink(missing_ok=True)
            sheet = _contact_sheet(folder, out / f"sheet-{tag}.png")
            if sheet:
                made.append(sheet)
    return made


def _crop(tall: Path, folder: Path, names: list[str]) -> list[Path]:
    from PIL import Image

    out = []
    with Image.open(tall) as im:
        for i, name in enumerate(names):
            target = folder / f"{name}.png"
            im.crop((0, i * SLIDE_H, SLIDE_W, (i + 1) * SLIDE_H)).save(target)
            out.append(target)
    return out


def _contact_sheet(folder: Path, target: Path, cols: int = 3, thumb_w: int = 960) -> Path | None:
    from PIL import Image

    files = sorted(folder.glob("*.png"))
    if not files:
        return None
    thumb_h = int(thumb_w * SLIDE_H / SLIDE_W)
    rows = (len(files) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * thumb_w + (cols + 1) * 12, rows * thumb_h + (rows + 1) * 12), (40, 40, 40))
    for i, path in enumerate(files):
        with Image.open(path) as im:
            small = im.convert("RGB").resize((thumb_w, thumb_h), Image.LANCZOS)
        sheet.paste(small, (12 + (i % cols) * (thumb_w + 12), 12 + (i // cols) * (thumb_h + 12)))
    sheet.save(target)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the exhibit gallery.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--only", default="")
    parser.add_argument("--theme", default="")
    parser.add_argument("--lang", default="")
    parser.add_argument("--numerals", default="latn")
    parser.add_argument("--no-shots", action="store_true")
    args = parser.parse_args(argv)
    made = build(
        args.out,
        themes=tuple(args.theme.split(",")) if args.theme else ("obsidian", "paper"),
        langs=tuple(args.lang.split(",")) if args.lang else ("ar", "en"),
        only=[o for o in args.only.split(",") if o] or None,
        shots=not args.no_shots,
        numerals=args.numerals,
    )
    print(f"{len(made)} files in {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
