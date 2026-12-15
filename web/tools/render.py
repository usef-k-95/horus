#!/usr/bin/env python3
"""Render the website's share images (Open Graph, 1200 x 630) from the brand kit and the page text.

    python3 web/tools/render.py og

Writes web/assets/og/og-ar.png and og-en.png: the lockup, the hero line and lead of each language (from web/content),
the address, and the seal, on obsidian, in the brand fonts. Needs Google Chrome. web/build.py copies the results; run
this again after changing the hero text and commit the two files."""
import html
import importlib.util
import re
import subprocess
import sys
import tempfile
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent
BRAND = WEB.parent / "brand"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def load(name):
    spec = importlib.util.spec_from_file_location("horus_site_" + name, WEB / "content" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def og_html(lang):
    c = load(lang).C
    ar = lang == "ar"
    fonts = (BRAND / "fonts" / "fonts.css").read_text(encoding="utf-8")
    fonts = re.sub(r"url\((['\"]?)([^)'\"]+\.woff2)\1\)", lambda m: "url('%s')" % (BRAND / "fonts" / Path(m.group(2)).name).as_uri(), fonts)
    lockup = BRAND / "assets" / ("horus-lockup-bilingual-on-dark-rtl.svg" if ar else "horus-lockup-bilingual-on-dark.svg")
    seal = BRAND / "assets" / "horus-seal-gold.svg"
    title_font = '"Alexandria", "Archivo", sans-serif' if ar else '"Archivo", sans-serif'
    text_font = '"IBM Plex Sans Arabic", "Archivo", sans-serif' if ar else '"Archivo", sans-serif'
    return """<!doctype html><html lang="%s" dir="%s"><head><meta charset="utf-8"><style>
%s
html,body{margin:0;width:1200px;height:630px;overflow:hidden;background:#08090B}
body{position:relative;font-family:%s;-webkit-font-smoothing:antialiased}
:lang(ar){letter-spacing:0!important}
.lock{position:absolute;inset-block-start:64px;inset-inline-start:72px;height:40px}
.seal{position:absolute;inset-block-start:105px;inset-inline-end:72px;width:420px;height:420px}
.text{position:absolute;inset-block-start:178px;inset-inline-start:72px;width:620px}
h1{margin:0;font:600 60px/1.08 %s;color:#F1F2F4;letter-spacing:-.01em;text-wrap:balance}
html[lang=ar] h1{font-size:50px;line-height:1.4}
p{margin:26px 0 0;font:400 23px/1.45 %s;color:#9AA0AA;text-wrap:pretty}
html[lang=ar] p{font-size:22px;line-height:1.75}
.foot{position:absolute;inset-block-end:56px;inset-inline-start:72px;width:620px;border-top:1px solid #3A3F48;padding-top:16px;
  font:500 17px/1 "IBM Plex Mono",monospace;letter-spacing:.06em;color:#D4AE5A;text-align:start}
html[lang=ar] .text,html[lang=ar] .foot{width:640px}
.nb{white-space:nowrap}
</style></head><body>
<img class="lock" src="%s" alt="">
<div class="text"><h1>%s</h1><p>%s</p></div>
<div class="foot">horushq.ai</div>
<img class="seal" src="%s" alt="">
</body></html>""" % (lang, "rtl" if ar else "ltr", fonts, text_font, title_font, text_font,
                     lockup.as_uri(), c["hero"]["h1"], c["hero"]["lead"], seal.as_uri())


def og():
    out = WEB / "assets" / "og"
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        for lang in ("ar", "en"):
            page = Path(td) / ("og-%s.html" % lang)
            page.write_text(og_html(lang), encoding="utf-8")
            png = out / ("og-%s.png" % lang)
            subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--force-device-scale-factor=1",
                            "--virtual-time-budget=5000", "--window-size=1200,630", "--screenshot=%s" % png, page.as_uri()],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
            print("%-12s %6.1f KB" % (png.name, png.stat().st_size / 1024))


if __name__ == "__main__":
    if sys.argv[1:] != ["og"]:
        sys.exit(__doc__)
    og()
