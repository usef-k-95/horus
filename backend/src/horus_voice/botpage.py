"""The pages the meeting bot runs for Horus, beyond the deck: its camera tile, which also carries the voice, and
the closing card of its shared screen.

The tile is Horus's own page inside the bot (voice "page", the default since 15 Dec 2026). It shows the Horus
lockup, the words "AI agent" and a recording notice in the meeting language, and it runs the voice client in
`assets/voice-page.js`: the meeting's sound in, Horus's voice out, over its own WebRTC link to this service,
which it reopens by itself whenever it fails. Recall.ai's own voice client, the fallback, hung up again and
again in the live tests of 15 Dec 2026.

The words are set in subsets of the brand fonts embedded in the page (built by brand/tools/build_voice_fonts.py
from TILE_TEXT), so they render the same whatever fonts the bot's browser has.
"""

from __future__ import annotations

import base64
import functools
import json
from pathlib import Path
from typing import Optional

ASSETS = Path(__file__).parent / "assets"
OBSIDIAN, GOLD, WHITE, TEXT, LABEL, RECORDING = "#08090B", "#D4AE5A", "#F1F2F4", "#D3D6DB", "#9AA0AA", "#E07A66"

# Every word the bot's own pages show. Change them here, then rebuild the fonts (the tests check the glyphs).
TILE_TEXT = {
    "ar": {"role": "وكيل ذكاء اصطناعي", "recording": "جارٍ التسجيل", "reconnecting": "جارٍ إعادة الاتصال", "discussion": "أسئلة ونقاش"},
    "en": {"role": "AI agent", "recording": "Recording", "reconnecting": "Reconnecting audio", "discussion": "Questions and discussion"},
}
# The subsets embedded in the pages, and the brand font each is cut from (with the weight of a variable font).
FONTS = {
    "arabic": {"file": "tile-arabic.woff2", "family": "Horus Tile Arabic", "source": "ibm-plex-sans-arabic-arabic-500.woff2", "weight": None, "languages": ("ar",)},
    "latin": {"file": "tile-latin.woff2", "family": "Horus Tile Latin", "source": "archivo-latin-var.woff2", "weight": 500, "languages": ("en",)},
}


def lang(language: Optional[str]) -> str:
    return "en" if (language or "ar").lower().startswith("en") else "ar"


def font_text(name: str) -> str:
    """The characters a font subset must hold."""
    keys = FONTS[name]["languages"]
    return "".join(sorted({ch for key in keys for words in TILE_TEXT[key].values() for ch in words} | {" "}))


@functools.lru_cache(maxsize=1)
def font_faces() -> str:
    """The @font-face rules of the embedded subsets; empty for a subset that is missing (the browser's own font
    is used, which may lack Arabic letters: the tests make sure the subsets are there)."""
    rules = []
    for spec in FONTS.values():
        path = ASSETS / spec["file"]
        if not path.is_file():
            continue
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        rules.append(f'@font-face{{font-family:"{spec["family"]}";src:url(data:font/woff2;base64,{data}) format("woff2");font-weight:400 700;font-display:block}}')
    return "".join(rules)


def families(language: str) -> str:
    first, second = ("Horus Tile Latin", "Horus Tile Arabic") if lang(language) == "en" else ("Horus Tile Arabic", "Horus Tile Latin")
    return f'"{first}","{second}",system-ui,sans-serif'


@functools.lru_cache(maxsize=2)
def lockup_svg(language: str) -> str:
    """The brand lockup on dark: the mark with حورس to its left for Arabic, with HORUS to its right for English."""
    svg = (ASSETS / f"horus-lockup-{lang(language)}.svg").read_text(encoding="utf-8")
    return svg[svg.index("<svg") :].strip()


@functools.lru_cache(maxsize=1)
def voice_script() -> str:
    return (ASSETS / "voice-page.js").read_text(encoding="utf-8")


def _json_for_script(value: object) -> str:
    """JSON that cannot close the script element it sits in."""
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def voice_page(language: str = "ar", ice_servers: Optional[list] = None) -> str:
    """The bot's camera tile and its voice. `ice_servers` are the ones the service itself uses."""
    key = lang(language)
    words = TILE_TEXT[key]
    direction = "ltr" if key == "en" else "rtl"
    ice = [{k: v for k, v in s.items() if k in ("urls", "username", "credential")} for s in (ice_servers or [])]
    style = (
        font_faces()
        + f"html,body{{margin:0;height:100%;background:{OBSIDIAN};overflow:hidden}}"
        + f"body{{display:flex;flex-direction:column;align-items:center;justify-content:center;color:{TEXT};font-family:{families(key)};-webkit-font-smoothing:antialiased}}"
        + ".lockup svg{display:block;width:40vw;height:auto}"
        + f".role{{margin-top:5vh;font-size:5.6vh;font-weight:500;color:{WHITE};letter-spacing:0}}"
        + f".status{{position:fixed;left:0;right:0;bottom:8vh;display:flex;align-items:center;justify-content:center;gap:1.6vh;font-size:3.4vh;color:{LABEL}}}"
        + f".dot{{width:1.4vh;height:1.4vh;border-radius:50%;background:{RECORDING}}}"
        + ".status .down{display:none}"
        + f"body.down .status .rec{{display:none}}body.down .status .down{{display:inline}}body.down .dot{{background:{GOLD}}}"
    )
    return (
        f'<!doctype html><html lang="{key}" dir="{direction}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">'
        f"<title>Horus</title><style>{style}</style></head><body>"
        f'<div class="lockup">{lockup_svg(key)}</div>'
        f'<div class="role">{words["role"]}</div>'
        f'<div class="status"><span class="dot"></span><span class="rec">{words["recording"]}</span><span class="down">{words["reconnecting"]}</span></div>'
        '<audio id="voice" autoplay></audio>'
        f'<script type="application/json" id="horus-config">{_json_for_script({"ice": ice})}</script>'
        f"<script>\n{voice_script()}\n</script></body></html>"
    )


def closing_card_style(language: str) -> str:
    """The style of the closing card the shared screen shows once the presentation is over, until Horus leaves."""
    return (
        font_faces()
        + f".closing{{position:fixed;inset:0;display:none;flex-direction:column;align-items:center;justify-content:center;background:{OBSIDIAN};color:{GOLD};font-family:{families(language)}}}"
        + ".closing svg{width:16vmin;height:auto}"
        + f".closing .words{{margin-top:6vmin;font-size:6vmin;font-weight:500;color:{WHITE}}}"
    )


def closing_card(language: str, mark: str) -> str:
    key = lang(language)
    return f'<div class="closing" id="closing" dir="{"ltr" if key == "en" else "rtl"}">{mark}<div class="words">{TILE_TEXT[key]["discussion"]}</div></div>'
