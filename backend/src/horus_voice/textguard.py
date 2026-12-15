"""What may reach the voice, and what may reach the fast tier.

`speakable` cleans text on its way to speech: Arabic diacritics and tatweel are removed (the voices read
unvowelled text; stray vowel marks change the reading), markup, links, bracketed stage directions and
emoji are dropped, and so are names written with underscores (a tool's name said as text). `heard` cleans text on its way from speech to the model: angle brackets are replaced
so that nothing a participant says can pass for a backstage note.
"""

from __future__ import annotations

import re
import unicodedata

# Arabic vowel marks and Quranic annotation signs, the superscript alef, and tatweel (kashida).
_DIACRITICS = re.compile("[ؐ-ًؚ-ٰٟۖ-ۜ۟-۪ۨ-ۭـ]")
_ARABIC_LETTER = re.compile("[ء-يٱ-ۓ]")
_LATIN_LETTER = re.compile(r"[A-Za-z]")
_TAG = re.compile(r"</?[A-Za-z][^<>]{0,80}>")
_SQUARE = re.compile(r"\[[^\[\]]{0,80}\]")
_URL = re.compile(r"(?:https?://|www\.)\S+")
_MD_MARKS = re.compile(r"(\*\*|__|\*|`|~~|^#{1,6}\s+)", re.M)
_LIST_MARK = re.compile(r"^\s*(?:[-•▪◦]|\d{1,2}[.)])\s+", re.M)
_SPACES = re.compile(r"[ \t ]+")
# A tool's name or a label written out as text is never words for the room: the seventh live test spoke
# "mark_for_record" aloud (15 Dec 2026). Every such name has an underscore; no spoken word does.
_IDENTIFIER = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9]*(?:_+[A-Za-z0-9]+)+(?![A-Za-z0-9])")
_BACKSTAGE_OPEN, _BACKSTAGE_CLOSE = "<backstage>", "</backstage>"
# The one vowel mark speech keeps: a fatha or kasra on the letter before a final ك, which is the vowel of address
# (حضرتَك to a man, حضرتِك to a woman) written by address.mark_address. Every other mark is stripped.
_ADDRESS_VOWEL = re.compile("(?<=[\u0621-\u064a])([\u064e\u0650])(?=\u0643(?![\u0621-\u065f\u0670-\u06d3]))")
_KEEP = {"\u064e": "\ue000", "\u0650": "\ue001"}
_RESTORE = {v: k for k, v in _KEEP.items()}


def strip_diacritics(text: str) -> str:
    return _DIACRITICS.sub("", text or "")


def has_diacritics(text: str) -> bool:
    return bool(_DIACRITICS.search(text or ""))


def has_arabic(text: str) -> bool:
    return bool(_ARABIC_LETTER.search(text or ""))


def has_latin(text: str) -> bool:
    return bool(_LATIN_LETTER.search(text or ""))


def _drop_symbols(text: str) -> str:
    out = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat in ("So", "Sk", "Cs", "Co", "Cn") or (cat == "Cf" and ch not in "‌‍"):
            continue  # emoji, pictographs, modifiers, direction marks
        if cat == "Cc" and ch not in "\n":
            continue
        out.append(ch)
    return "".join(out)


def speakable(text: str) -> str:
    """Text as it should be sent to speech. Idempotent."""
    text = unicodedata.normalize("NFC", text or "")
    text = _TAG.sub(" ", text)
    text = _SQUARE.sub(" ", text)
    text = _URL.sub(" ", text)
    text = _IDENTIFIER.sub(" ", text)
    text = _MD_MARKS.sub("", text)
    text = _LIST_MARK.sub("", text)
    text = text.replace("(", " ").replace(")", " ").replace("«", " ").replace("»", " ").replace('"', " ")
    text = _ADDRESS_VOWEL.sub(lambda m: _KEEP[m.group(1)], text)
    text = strip_diacritics(text)
    text = "".join(_RESTORE.get(ch, ch) for ch in text)
    text = _drop_symbols(text)
    text = text.replace("\n", " ")
    text = _SPACES.sub(" ", text)
    text = re.sub(r"\s+([،,.؟?!؛;:])", r"\1", text)
    return text.strip()


async def speakable_transform(text: str, _text_type: object = None) -> str:
    """The same cleaning, in the shape the speech service's transform hook expects."""
    return speakable(text)


def heard(text: str) -> str:
    """Text as it should be shown to the model when it came from a microphone or the chat."""
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("<", "‹").replace(">", "›")
    text = "".join(ch for ch in text if unicodedata.category(ch) not in ("Cc", "Cs", "Co", "Cn") or ch == "\n")
    return _SPACES.sub(" ", text).strip()


def script_of(text: str) -> "str | None":
    """Which script a participant's words are mostly in: "ar", "en", or None when they are too short to tell or mixed.
    An Arabic sentence with an English term in it (الـ benchmarking) is not English."""
    arabic = len(_ARABIC_LETTER.findall(text or ""))
    latin = len(_LATIN_LETTER.findall(text or ""))
    if latin >= 8 and latin > 2 * arabic:
        return "en"
    if arabic >= 6 and arabic > 2 * latin:
        return "ar"
    return None


def backstage(note: str) -> str:
    """Wrap a note from the slow tier or the service. Only this function produces the wrapper."""
    body = (note or "").replace(_BACKSTAGE_OPEN, "").replace(_BACKSTAGE_CLOSE, "").strip()
    return f"{_BACKSTAGE_OPEN}\n{body}\n{_BACKSTAGE_CLOSE}"


def is_backstage(text: str) -> bool:
    return (text or "").lstrip().startswith(_BACKSTAGE_OPEN)
