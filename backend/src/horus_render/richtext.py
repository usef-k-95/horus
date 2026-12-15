"""Text that reaches a page: escaping, the small inline markup, Arabic bidi isolation, numerals.

Inline markup (slides, labels, cells): `**bold**` and `` `code` `` only. Document blocks take
Markdown (paragraphs, lists, bold, `###` sub-headings) through markdown-it with raw HTML off.

Arabic. A Latin fragment inside right-to-left text (an acronym, a record id, a link, a number with
its unit, a signed number, a range) is wrapped in `<bdi dir="ltr">` so the bidirectional algorithm
cannot reorder its parts. Inside it, a token joined by a hyphen, a slash or a dash (EVD-0002, 2026–2027)
is kept on one line: a browser may break after the hyphen, and the two halves of an isolate on two lines
reorder with the brackets around them, "(EVD-0002)" showing as "(-EVD" over "(0002". Plain numbers are
left to the algorithm, which already sets them left to right. With `numerals="arab"` digits outside
Latin fragments become Arabic-Indic.
"""

from __future__ import annotations

import html as _html
import re

from markupsafe import Markup, escape

_L = "A-Za-z\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u024F"   # Latin letters, without the multiplication and division signs
# a joiner continues a fragment only when a Latin letter or a digit follows it
_INNER = rf"[{_L}0-9]|[._:/@#&+\-'’=*^,–](?=[{_L}0-9])"
_WORD = rf"[{_L}0-9](?:{_INNER})*"
_FRAGMENT = re.compile(
    rf"(?:(?<![^\s(\[«“\"])[+\-−±~<>$€£](?=[0-9]))?"   # a sign or currency mark that opens a number
    rf"{_WORD}(?:[ \u00A0]{_WORD})*"                # words joined by single spaces (or no-break spaces)
    rf"(?:\s?[×°%‰])?"
)
_HAS_LATIN = re.compile(rf"[{_L}]")
_NEEDS_ISOLATE = re.compile(r"^[+\-−±~<>$€£]|[0-9%]\s?[–\-]\s?[0-9]|[×°]$")
_NUMBER = re.compile(r"[0-9][0-9.,:/%]*[0-9%]|[0-9]")
_AR = "\u0600-\u06FF\u0750-\u077F"
_ARABIC_RUN = re.compile(rf"[{_AR}][{_AR}\s]*[{_AR}]|[{_AR}]")
_ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
_INLINE = re.compile(r"(\*\*.+?\*\*|`[^`\n]+`)", re.S)
_JOINER = re.compile(r"[._:/@#&+\-'’=*^,–]")
_UNBROKEN_MAX = 32  # a longer token (a link) may still wrap rather than run out of its box


def _unbroken(frag: str) -> str:
    """The fragment escaped, each token that holds a joiner wrapped so that no line ends inside it."""
    parts = re.split(r"([ \u00A0])", frag)
    return "".join(f'<span class="nobr">{escape(p)}</span>' if 1 < len(p) <= _UNBROKEN_MAX and _JOINER.search(p) else str(escape(p)) for p in parts)


def has_arabic(text: str) -> bool:
    return bool(re.search(rf"[{_AR}]", text or ""))


def _arab_number(token: str) -> str:
    out = token.translate(_ARABIC_DIGITS)
    out = re.sub(r"(?<=[٠-٩])\.(?=[٠-٩])", "٫", out)
    out = re.sub(r"(?<=[٠-٩]),(?=[٠-٩])", "٬", out)
    return out.replace("%", "٪")


def _numbers(text: str, numerals: str) -> str:
    """Escape a run of Arabic-context text; wrap its numbers so labels can set them in mono."""
    out, pos = [], 0
    for m in _NUMBER.finditer(text):
        out.append(str(escape(text[pos:m.start()])))
        token = m.group(0)
        shown = _arab_number(token) if numerals == "arab" else token
        out.append(f'<span class="num">{escape(shown)}</span>')
        pos = m.end()
    out.append(str(escape(text[pos:])))
    return "".join(out)


def _plain_ar(text: str, numerals: str) -> str:
    out, pos = [], 0
    for m in _FRAGMENT.finditer(text):
        frag = m.group(0)
        latin = bool(_HAS_LATIN.search(frag))
        percent = numerals != "arab" and frag.rstrip()[-1:] in ("%", "‰")
        if not latin and not percent and not _NEEDS_ISOLATE.search(frag):
            continue  # a plain number: the bidi algorithm handles it
        # A percentage in Western digits is held left to right like a range: left to the algorithm, "97%" after an
        # Arabic word shows its sign on the left and at the start of a cell on the right, two forms in one table.
        out.append(_numbers(text[pos:m.start()], numerals))
        if latin:
            out.append(f'<bdi dir="ltr" class="lat">{_unbroken(frag)}</bdi>')
        else:
            shown = _arab_number(frag) if numerals == "arab" else frag
            out.append(f'<bdi dir="ltr" class="num">{_unbroken(shown)}</bdi>')
        pos = m.end()
    out.append(_numbers(text[pos:], numerals))
    return "".join(out)


def _plain_en(text: str) -> str:
    if not has_arabic(text):
        return str(escape(text))
    out, pos = [], 0
    for m in _ARABIC_RUN.finditer(text):
        out.append(str(escape(text[pos:m.start()])))
        out.append(f'<bdi dir="rtl" lang="ar">{escape(m.group(0))}</bdi>')
        pos = m.end()
    out.append(str(escape(text[pos:])))
    return "".join(out)


def plain(text, lang: str = "ar", numerals: str = "latn") -> str:
    """Escaped text with direction isolation; no markup is interpreted."""
    text = "" if text is None else str(text)
    body = _plain_ar(text, numerals) if lang == "ar" else _plain_en(text)
    return body.replace("\n", "<br>")


def inline(text, lang: str = "ar", numerals: str = "latn") -> Markup:
    """Inline text for a slide or a cell: `**bold**` and `` `code` ``, everything else escaped."""
    if text is None:
        return Markup("")
    parts = _INLINE.split(str(text))
    out: list[str] = []
    for part in parts:
        if not part:
            continue
        if len(part) > 4 and part.startswith("**") and part.endswith("**"):
            out.append("<strong>" + plain(part[2:-2], lang, numerals) + "</strong>")
        elif len(part) > 2 and part.startswith("`") and part.endswith("`"):
            out.append(f'<bdi dir="ltr" class="code">{escape(part[1:-1])}</bdi>')
        else:
            out.append(plain(part, lang, numerals))
    return Markup("".join(out))


def strip_markup(text) -> str:
    """The words only: for counting, for notes files, for alt text."""
    if text is None:
        return ""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", str(text), flags=re.S)
    return re.sub(r"`([^`\n]+)`", r"\1", text)


_AR_MARKS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")  # Arabic vowel and Quranic marks


def word_count(text) -> int:
    # vowel marks are not letters to the regex engine, so «يُفضي» would count as two words without this
    return len(re.findall(r"[^\W_]+(?:['’\-][^\W_]+)*", _AR_MARKS.sub("", strip_markup(text)), flags=re.UNICODE))


# ---- Markdown blocks (documents) --------------------------------------------------------------

_TAG_SPLIT = re.compile(r"(<[^>]+>)")
_md = None


def _markdown():
    global _md
    if _md is None:
        from markdown_it import MarkdownIt

        _md = MarkdownIt("commonmark", {"html": False, "linkify": False, "typographer": False}).enable("table")
    return _md


def markdown(text, lang: str = "ar", numerals: str = "latn", *, heading_shift: int = 0) -> Markup:
    """Markdown to HTML with raw HTML off, then the same direction isolation as inline text."""
    if text is None:
        return Markup("")
    rendered = _markdown().render(str(text))
    out: list[str] = []
    in_code = False
    for piece in _TAG_SPLIT.split(rendered):
        if not piece:
            continue
        if piece.startswith("<"):
            low = piece.lower()
            if low.startswith("<code"):
                in_code = True
                piece = '<bdi dir="ltr" class="code">'
            elif low.startswith("</code"):
                in_code = False
                piece = "</bdi>"
            elif low.startswith("<a ") or low == "</a>":
                piece = ""  # a printed page has no links; the text stays
            elif heading_shift and re.match(r"</?h[1-6]\b", low):
                level = min(6, int(re.search(r"h([1-6])", low).group(1)) + heading_shift)
                piece = re.sub(r"h[1-6]", f"h{level}", piece, count=1)
            out.append(piece)
        elif in_code:
            out.append(piece)
        else:
            raw = _html.unescape(piece)
            out.append(_plain_ar(raw, numerals) if lang == "ar" else _plain_en(raw))
    return Markup("".join(out))
