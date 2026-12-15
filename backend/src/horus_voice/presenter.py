"""Presenting a deck in a meeting.

The deliverables engine writes a self-contained `deck.html` (every slide a
`<section class="slide" data-n="N">`, navigable with `#N`, `postMessage({type: "horus:goto", n})` and
`window.horusDeck`) and, beside it, `deck.notes.json` with the speaker notes per slide. The meeting bot
shares a page served here at an unguessable address. That page frames the deck in presenting mode and
follows the slide number this module holds, so a slide change needs no call to the bot provider. The
notes never reach the page: they go to the fast tier as its narration brief.

When no deck is loaded, the shared page shows the idle screen: the obsidian ground and the Horus mark,
nothing else. Once the presentation is over, the shared page shows a closing card until Horus leaves: the
screen share is never stopped mid-meeting, because stopping it cut the bot's voice in the seventh live test
(15 Dec 2026). The bot's camera tile, which also carries the voice, is in botpage.py.
"""

from __future__ import annotations

import asyncio
import functools
import io
import json
import re
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator, Optional, Union

OBSIDIAN = "#08090B"
GOLD = "#D4AE5A"
_SLIDE = re.compile(r"<section\b[^>]*\bclass\s*=\s*([\"'])(?:[^\"']*\s)?slide(?:\s[^\"']*)?\1[^>]*>", re.I)
_DATA_N = re.compile(r"\bdata-n\s*=\s*[\"']?(\d+)", re.I)
_MARK_FILE = Path(__file__).parent / "assets" / "horus-mark.svg"
MAX_DECK_BYTES = 40 * 1024 * 1024


class PresenterError(ValueError):
    pass


def mark_svg() -> str:
    """The Horus mark as inline SVG (drawn in currentColor)."""
    svg = _MARK_FILE.read_text(encoding="utf-8")
    return svg[svg.index("<svg") :].strip()


def slide_numbers(html: str) -> list[int]:
    """Slide numbers found in a deck, in document order, per the deck contract."""
    numbers = []
    for match in _SLIDE.finditer(html or ""):
        n = _DATA_N.search(match.group(0))
        if n:
            numbers.append(int(n.group(1)))
    return numbers


def load_notes(raw: Union[str, dict, None]) -> dict[int, str]:
    if raw is None or raw == "":
        return {}
    data = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(data, dict):
        raise PresenterError("deck.notes.json must be an object keyed by slide number")
    notes: dict[int, str] = {}
    for key, value in data.items():
        try:
            n = int(key)
        except (TypeError, ValueError):
            continue
        if isinstance(value, str) and value.strip():
            notes[n] = value.strip()
    return notes


@dataclass
class Deck:
    html: str
    notes: dict[int, str] = field(default_factory=dict)
    title: Optional[str] = None
    count: int = 0

    @classmethod
    def build(cls, html: str, notes: Union[str, dict, None] = None, title: Optional[str] = None) -> "Deck":
        if not html or not html.strip():
            raise PresenterError("the deck is empty")
        if len(html.encode("utf-8")) > MAX_DECK_BYTES:
            raise PresenterError("the deck is larger than 40 MB; render it again with compressed images")
        numbers = slide_numbers(html)
        if not numbers:
            raise PresenterError('no slides found: a presenting deck has <section class="slide" data-n="N"> for every slide (render it with horus-render deck)')
        if numbers != list(range(1, len(numbers) + 1)):
            raise PresenterError(f"slides must be numbered 1 to {len(numbers)} in order (found {numbers[:12]})")
        return cls(html=html, notes=load_notes(notes), title=title, count=len(numbers))

    @classmethod
    def from_files(cls, deck_html: Path, notes_json: Optional[Path] = None, title: Optional[str] = None) -> "Deck":
        deck_html = Path(deck_html)
        if not deck_html.is_file():
            raise PresenterError(f"deck not found: {deck_html}")
        notes_path = Path(notes_json) if notes_json else deck_html.with_name("deck.notes.json")
        notes = notes_path.read_text(encoding="utf-8") if notes_path.is_file() else None
        return cls.build(deck_html.read_text(encoding="utf-8"), notes, title or deck_html.parent.name)


class Presenter:
    """Slide state of one meeting and the pages the bot shows."""

    def __init__(self, token: Optional[str] = None) -> None:
        self.token = token or secrets.token_urlsafe(32)
        self.deck: Optional[Deck] = None
        self.slide = 0
        self.version = 0  # bumps when a new deck is loaded, so the shared page reloads the frame
        self.sharing = False  # the deck is in front of the room
        self.screen_up = False  # the bot's screen share is running: the deck, or the closing card once it is over
        self.shown_version = 0  # the deck the shared page last reported on its screen, by version
        self.language = "ar"  # of the closing card
        self._listeners: set[asyncio.Queue] = set()

    # ------------------------------------------------------------------ deck and navigation
    def load(self, deck: Deck, slide: int = 1) -> dict:
        self.deck = deck
        self.version += 1
        self.slide = min(max(1, int(slide)), deck.count)
        self._publish()
        return self.state()

    def clear(self) -> dict:
        self.deck = None
        self.slide = 0
        self.version += 1
        self.sharing = False
        self._publish()
        return self.state()

    def mark_shown(self, version: int) -> bool:
        """The shared page reports the deck of `version` on its screen: its frame has loaded, so the bot has fetched
        it. Any other version is an old or a future page, and changes nothing."""
        if self.deck is None or int(version) != self.version:
            return False
        self.shown_version = self.version
        return True

    def shown(self) -> bool:
        return self.deck is not None and self.shown_version == self.version

    async def wait_shown(self, timeout_s: float) -> bool:
        """Wait, at most timeout_s, until the shared page reports the current deck on its screen."""
        deadline = time.monotonic() + max(0.0, float(timeout_s))
        while not self.shown():
            if time.monotonic() >= deadline:
                return False
            await asyncio.sleep(0.05)
        return True

    def show(self, showing: bool) -> None:
        """The deck in front of the room, or (False) the closing card, while the screen share stays up."""
        if showing != self.sharing:
            self.sharing = showing
            self._publish()

    def goto(self, to: Union[int, str]) -> int:
        """Move to a slide: a number, 'next', 'previous', 'first' or 'last'. Stays within the deck."""
        if self.deck is None:
            raise PresenterError("no deck is loaded for this meeting")
        target = self.resolve(to)
        if target != self.slide:
            self.slide = target
            self._publish()
        return self.slide

    def resolve(self, to: Union[int, str]) -> int:
        if self.deck is None:
            raise PresenterError("no deck is loaded for this meeting")
        word = str(to).strip().lower()
        if word in ("next", "forward", "التالي"):
            target = self.slide + 1
        elif word in ("previous", "prev", "back", "السابق"):
            target = self.slide - 1
        elif word == "first":
            target = 1
        elif word == "last":
            target = self.deck.count
        else:
            digits = re.sub(r"\D", "", word)
            if not digits:
                raise PresenterError(f"cannot tell which slide {to!r} is; use next, previous or a number")
            target = int(digits)
        return min(max(1, target), self.deck.count)

    def notes_for(self, n: Optional[int] = None) -> Optional[str]:
        if self.deck is None:
            return None
        return self.deck.notes.get(self.slide if n is None else n)

    def closing(self) -> bool:
        return self.screen_up and not self.sharing

    def state(self) -> dict:
        screen = "deck" if self.screen_up and self.sharing else "closing card" if self.closing() else "not shared"
        return {"loaded": self.deck is not None, "slide": self.slide, "count": self.deck.count if self.deck else 0, "version": self.version, "sharing": self.sharing, "screen": screen, "title": self.deck.title if self.deck else None}

    def page_state(self) -> dict:
        """What the shared page needs, and nothing more (no notes, no title)."""
        return {"loaded": self.deck is not None, "slide": self.slide, "version": self.version, "closing": self.closing()}

    # ------------------------------------------------------------------ pages
    def paths(self) -> dict:
        base = f"/stage/{self.token}"
        return {"screen": f"{base}/screen", "camera": f"{base}/camera", "deck": f"{base}/deck.html", "events": f"{base}/events", "state": f"{base}/state", "shown": f"{base}/shown"}

    def screen_url(self, public_url: str) -> str:
        return public_url.rstrip("/") + self.paths()["screen"]

    def camera_url(self, public_url: str) -> str:
        return public_url.rstrip("/") + self.paths()["camera"]

    # ------------------------------------------------------------------ live updates to the shared page
    def _publish(self) -> None:
        payload = self.page_state()
        for queue in list(self._listeners):
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=32)
        self._listeners.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._listeners.discard(queue)

    async def events(self) -> AsyncIterator[dict]:
        """Yields the page state now and after every change."""
        queue: asyncio.Queue = asyncio.Queue(maxsize=32)
        self._listeners.add(queue)
        try:
            yield self.page_state()
            while True:
                yield await queue.get()
        finally:
            self._listeners.discard(queue)

    def listeners(self) -> int:
        return len(self._listeners)


_IDLE_STYLE = (
    f"html,body{{margin:0;height:100%;background:{OBSIDIAN};overflow:hidden}}"
    f".idle{{position:fixed;inset:0;display:flex;align-items:center;justify-content:center;background:{OBSIDIAN};color:{GOLD}}}"
    ".idle svg{width:22vmin;height:auto}"
)


def idle_page() -> str:
    """The camera tile and the waiting screen: obsidian ground and the mark."""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta name="robots" content="noindex"><title>Horus</title><style>{_IDLE_STYLE}</style></head>'
        f'<body><div class="idle">{mark_svg()}</div></body></html>'
    )


TILE_SIZE = (1280, 720)  # the bot's video in the meeting


@functools.lru_cache(maxsize=1)
def camera_tile_jpeg() -> bytes:
    """The bot's camera tile as a still JPEG: the gold mark on obsidian, drawn as the idle page draws it (22% of
    the shorter side). Recall.ai shows it as the bot's video while the voice agent talks: with a voice agent it
    documents a still picture, not a camera webpage (15 Dec 2026)."""
    import pymupdf
    from PIL import Image

    width, height = TILE_SIZE
    doc = pymupdf.open(stream=mark_svg().replace("currentColor", GOLD).encode("utf-8"), filetype="svg")
    try:
        page = doc[0]
        zoom = round(min(width, height) * 0.22) / page.rect.width
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=True)
        mark = Image.frombytes("RGBA", (pix.width, pix.height), pix.samples)
    finally:
        doc.close()
    tile = Image.new("RGB", (width, height), OBSIDIAN)
    tile.paste(mark, ((width - mark.width) // 2, (height - mark.height) // 2), mark)
    out = io.BytesIO()
    tile.save(out, "JPEG", quality=92, optimize=True)
    return out.getvalue()


def screen_page(language: str = "ar") -> str:
    """The page the bot shares. It frames deck.html in presenting mode and follows the slide number; once the
    presentation is over it shows the closing card over the deck."""
    from .botpage import closing_card, closing_card_style

    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="robots" content="noindex"><title>Horus</title><style>'
        + _IDLE_STYLE
        + f"#deck{{position:fixed;inset:0;width:100%;height:100%;border:0;background:{OBSIDIAN};display:none}}"
        + closing_card_style(language)
        + "</style></head><body>"
        f'<div class="idle" id="idle">{mark_svg()}</div>'
        '<iframe id="deck" title="deck" allow="autoplay"></iframe>'
        + closing_card(language, mark_svg())
        + "<script>\n"
        "(function(){\n"
        "var frame=document.getElementById('deck'),idle=document.getElementById('idle'),closing=document.getElementById('closing');\n"
        "var version=-1,slide=0,ready=false;\n"
        "function shown(v){try{fetch('shown?v='+v,{method:'POST',cache:'no-store'}).catch(function(){});}catch(e){}}\n"
        "function send(){if(!ready||!slide)return;try{frame.contentWindow.postMessage({type:'horus:goto',n:slide},'*');}catch(e){}\n"
        " try{if(frame.contentWindow.horusDeck&&frame.contentWindow.horusDeck.current!==slide){frame.contentWindow.horusDeck.goto(slide);}}catch(e){}}\n"
        "frame.addEventListener('load',function(){ready=true;send();setTimeout(send,300);if(frame.getAttribute('src'))shown(version);});\n"
        "function apply(s){if(!s)return;\n"
        " closing.style.display=s.closing?'flex':'none';\n"
        " if(!s.loaded){version=s.version;slide=0;ready=false;frame.style.display='none';idle.style.display='flex';frame.removeAttribute('src');return;}\n"
        " if(s.version!==version){version=s.version;slide=s.slide;ready=false;frame.src='deck.html?present=1&v='+version+'#'+slide;frame.style.display='block';idle.style.display='none';return;}\n"
        " if(s.slide!==slide){slide=s.slide;send();}}\n"
        "function poll(){fetch('state',{cache:'no-store'}).then(function(r){return r.json();}).then(apply).catch(function(){});}\n"
        "try{var es=new EventSource('events');es.onmessage=function(e){try{apply(JSON.parse(e.data));}catch(x){}};}catch(e){}\n"
        "poll();setInterval(poll,2000);\n"
        "})();\n"
        "</script></body></html>"
    )
