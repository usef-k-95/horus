"""Composing outbound email: plain English mail, and Arabic mail as right-to-left HTML with a plain-text alternative.

Arabic text is right-to-left, but the links, record ids, acronyms, numbers with units and English terms inside it
are left-to-right. Left alone, such fragments scramble ("25 MB" shows as "MB 25", a closing bracket jumps to the
wrong side). Each one is therefore isolated: `<span dir="ltr">` in the HTML part, Unicode isolates in the
plain-text part. The HTML is deliberately plain: one container, paragraphs, a system Arabic font stack, no
colours, no images, no layout tables. It should read like an email a person wrote.

Everything here is pure text processing; nothing connects to a server."""

from __future__ import annotations

import html as html_lib
import mimetypes
import re
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, getaddresses, localtime, make_msgid
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence, Union

# A system font stack: what Windows, macOS, iOS, Android and Linux each ship for Arabic text.
ARABIC_FONT_STACK = "'Segoe UI', Tahoma, 'Geeza Pro', 'SF Arabic', 'Noto Naskh Arabic', 'Noto Sans Arabic', 'Arabic Typesetting', Arial, sans-serif"

LRI, RLI, PDI, RLM, LRM = "⁦", "⁧", "⁩", "‏", "‎"
BIDI_CONTROLS = re.compile("[‎‏‪-‮⁦-⁩]")

_ARABIC = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LATIN = re.compile(r"[A-Za-zÀ-ɏ]")
_NOT_PROSE = re.compile(r"https?://\S+|www\.\S+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+|\b[A-Z]{2,5}-\d{1,8}\b")
URL = re.compile(r"(?:https?://|www\.)[^\s<>\"'؀-ۿ]+", re.IGNORECASE)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")

_OPENERS = {"(": ")", "[": "]", "{": "}"}
_CLOSERS = {v: k for k, v in _OPENERS.items()}
# Characters that may sit inside a left-to-right run, between its letters and digits.
_JOINERS = set("  -–.,:;/\\_%+&'’#@=?!*~$€£°×<>|^") | set(_OPENERS) | set(_CLOSERS)

DEFAULT_SIGNATURES = {
    "ar": "حورس\nوكيل ذكاء اصطناعي لدعم اتخاذ القرار الحكومي",
    "en": "Horus\nAI agent for government decision-making",
}


# ---- script and direction -----------------------------------------------------------------------

def arabic_share(text: str) -> float:
    """Share of Arabic letters among the Arabic and Latin letters of a text, ignoring links, addresses and record ids."""
    prose = _NOT_PROSE.sub(" ", text or "")
    arabic = len(_ARABIC.findall(prose))
    latin = len(_LATIN.findall(prose))
    return arabic / (arabic + latin) if (arabic + latin) else 0.0


def is_mostly_arabic(text: str) -> bool:
    return arabic_share(text) >= 0.5


def _is_ltr_char(ch: str) -> bool:
    return ch.isascii() and ch.isalnum() or bool(_LATIN.match(ch))


def strip_bidi_controls(text: str) -> str:
    return BIDI_CONTROLS.sub("", text or "")


# ---- left-to-right runs --------------------------------------------------------------------------

def _trim(line: str, start: int, end: int) -> Optional[tuple[int, int]]:
    """Shrink a candidate span to what belongs to the run: it starts and ends on a letter or digit, plus a small set of
    signs that are part of the token (a leading + or currency sign, a trailing %, the + of C++, a URL's last slash)."""
    while start < end and not _is_ltr_char(line[start]):
        start += 1
    while end > start and not _is_ltr_char(line[end - 1]):
        end -= 1
    if start >= end:
        return None
    if start > 0 and line[start - 1] in "+#@$€£" and (start < 2 or not _is_ltr_char(line[start - 2])):
        start -= 1
    while end < len(line) and (line[end] == "%" and line[end - 1].isdigit() or line[end] == "+" and line[end - 1] in "+CcGg" or line[end] == "/" and "://" in line[start:end]):
        end += 1
    return start, end


def ltr_runs(line: str) -> list[tuple[int, int]]:
    """The spans of one line that read left to right: links, addresses, record ids, acronyms, English terms, numbers.
    A bracket pair belongs to a run only when both brackets and everything between them are left-to-right; an
    unmatched bracket never does, because it belongs to the Arabic sentence around the run."""
    spans: list[tuple[int, int]] = []
    protected = [m.span() for m in URL.finditer(line)] + [m.span() for m in EMAIL.finditer(line)]
    i, n = 0, len(line)
    while i < n:
        hit = next(((a, b) for a, b in protected if a <= i < b), None)
        if hit:
            a, b = hit
            while b > a and line[b - 1] in ".,;:!?)]}'\"" and not (line[b - 1] in ")]}" and line[a:b].count(_CLOSERS[line[b - 1]]) >= line[a:b].count(line[b - 1])):
                b -= 1  # sentence punctuation after a link is not part of the link
            spans.append((a, b))
            i = hit[1]
            continue
        ch = line[i]
        if not (_is_ltr_char(ch) or ch in _OPENERS and i + 1 < n and _is_ltr_char(line[i + 1])):
            i += 1
            continue
        j = i
        while j < n and (_is_ltr_char(line[j]) or line[j] in _JOINERS) and not any(a <= j < b for a, b in protected):
            j += 1
        # split the candidate at brackets that have no partner inside it
        stack: list[int] = []
        unmatched: list[int] = []
        for k in range(i, j):
            c = line[k]
            if c in _OPENERS:
                stack.append(k)
            elif c in _CLOSERS:
                if stack and line[stack[-1]] == _CLOSERS[c]:
                    stack.pop()
                else:
                    unmatched.append(k)
        cuts = sorted(unmatched + stack)
        pieces, begin = [], i
        for cut in cuts:
            pieces.append((begin, cut))
            begin = cut + 1
        pieces.append((begin, j))
        for a, b in pieces:
            trimmed = _trim(line, a, b)
            if not trimmed:
                continue
            a, b = trimmed
            # a balanced pair hugging the run comes along: "(Regulatory Impact Assessment)" stays whole
            if a > 0 and b < len(line) and line[a - 1] in _OPENERS and line[b] == _OPENERS[line[a - 1]] and (a - 1) not in cuts and b not in cuts and a - 1 >= i and b < j:
                a, b = a - 1, b + 1
            elif b < len(line) and line[b] in _CLOSERS and b < j and b not in cuts and line[a:b].count(_CLOSERS[line[b]]) > line[a:b].count(line[b]):
                b += 1  # "f(x)" keeps its closing bracket
            spans.append((a, b))
        i = max(j, i + 1)
    return _merge(spans)


def _merge(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for a, b in sorted(spans):
        if out and a < out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _needs_isolation(run: str) -> bool:
    """In plain text only the runs that would actually scramble are wrapped: those with a space in them
    ("25 MB", "13 December 2026", "+20 2 0000 0000") or with a sign at either edge."""
    return bool(re.search(r"\s", run)) or not run[0].isalnum() or not run[-1].isalnum()


def isolate_plain(text: str) -> str:
    """The plain-text alternative of an Arabic email: left-to-right runs that would scramble are wrapped in Unicode
    isolates (U+2066 … U+2069), and a line that starts with a Latin letter or a digit but is Arabic gets a
    right-to-left mark so that it still aligns to the right. Links and addresses are left bare so every client
    recognises them."""
    out = []
    for line in strip_bidi_controls(text).split("\n"):
        if not _ARABIC.search(line):
            out.append(line)
            continue
        pieces, last = [], 0
        for a, b in ltr_runs(line):
            run = line[a:b]
            pieces.append(line[last:a])
            pieces.append(run if (URL.fullmatch(run) or EMAIL.fullmatch(run) or not _needs_isolation(run)) else f"{LRI}{run}{PDI}")
            last = b
        pieces.append(line[last:])
        rebuilt = "".join(pieces)
        first_strong = next((c for c in line if _ARABIC.match(c) or _is_ltr_char(c) and not c.isdigit()), "")
        if (first_strong and not _ARABIC.match(first_strong)) or line.lstrip()[:1].isdigit():
            rebuilt = RLM + rebuilt
        out.append(rebuilt)
    return "\n".join(out)


# ---- HTML ----------------------------------------------------------------------------------------

def _inline_html(line: str, isolate: bool) -> str:
    """One line as HTML: text escaped, links and addresses made clickable, left-to-right runs isolated."""
    pieces, last = [], 0
    for a, b in ltr_runs(line):
        run = line[a:b]
        pieces.append(html_lib.escape(line[last:a], quote=False))
        escaped = html_lib.escape(run, quote=False)
        if URL.fullmatch(run):
            href = run if run.lower().startswith("http") else "https://" + run
            pieces.append(f'<a href="{html_lib.escape(href, quote=True)}" dir="ltr">{escaped}</a>')
        elif EMAIL.fullmatch(run):
            pieces.append(f'<a href="mailto:{html_lib.escape(run, quote=True)}" dir="ltr">{escaped}</a>')
        elif isolate:
            pieces.append(f'<span dir="ltr">{escaped}</span>')
        else:
            pieces.append(escaped)
        last = b
    pieces.append(html_lib.escape(line[last:], quote=False))
    return "".join(pieces)


def _paragraphs(text: str) -> list[str]:
    return [p.strip("\n") for p in re.split(r"\n[ \t]*\n+", strip_bidi_controls(text).strip("\n")) if p.strip()]


def to_html(letter: str, signature: Optional[str] = None, direction: Optional[str] = None, lang: Optional[str] = None) -> str:
    """A letter as a simple HTML email. Direction defaults to right-to-left for an Arabic letter. Every paragraph
    carries its own direction (a paragraph written in English inside an Arabic letter reads left to right), and the
    signature is the last block."""
    if direction is None:
        direction = "rtl" if arabic_share(letter) >= 0.3 else "ltr"
    lang = lang or ("ar" if direction == "rtl" else "en")
    align = "right" if direction == "rtl" else "left"
    font = ARABIC_FONT_STACK if direction == "rtl" else "-apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
    size, leading = ("16px", "1.9") if direction == "rtl" else ("15px", "1.6")

    def block(paragraph: str, top: str = "0") -> str:
        para_dir = direction
        if direction == "rtl" and arabic_share(paragraph) < 0.3 and _LATIN.search(paragraph) and not _ARABIC.search(paragraph):
            para_dir = "ltr"  # a paragraph wholly in English
        para_align = "right" if para_dir == "rtl" else "left"
        lines = "<br>\n".join(_inline_html(line, isolate=para_dir == "rtl") for line in paragraph.split("\n"))
        return f'<p dir="{para_dir}" style="margin:{top} 0 14px 0;direction:{para_dir};text-align:{para_align};">{lines}</p>'

    blocks = [block(p) for p in _paragraphs(letter)]
    if signature and signature.strip():
        blocks.append(block(signature.strip("\n"), top="22px"))
    body = "\n".join(blocks)
    return (
        f'<!DOCTYPE html>\n<html lang="{lang}" dir="{direction}">\n<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head>\n'
        f'<body style="margin:0;padding:0;">\n'
        f'<div dir="{direction}" lang="{lang}" style="direction:{direction};text-align:{align};font-family:{font};font-size:{size};line-height:{leading};color:#1f1f1f;">\n'
        f"{body}\n</div>\n</body>\n</html>\n"
    )


def html_to_text(markup: str) -> str:
    """A readable text rendering of an HTML email (for snippets and for messages that have no plain part)."""
    text = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", markup or "")
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|tr|li|h[1-6]|blockquote)>", "\n", text)
    text = re.sub(r"(?s)<[^>]+>", "", text)
    text = html_lib.unescape(text)
    text = re.sub(r"[ \t ]+", " ", text)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()


# ---- signature -----------------------------------------------------------------------------------

def signature_block(language: str, custom: Optional[Mapping[str, str]] = None, address: Optional[str] = None, site: Optional[str] = None) -> str:
    """The signature for an email in `language`: the engagement's own block when it has one, else the built-in block
    with the mailbox address and the site (the address's domain) on the last line."""
    lang = "ar" if str(language).lower().startswith("ar") else "en"
    own = ((custom or {}).get(lang) or "").strip("\n")
    if own.strip():
        return own
    lines = [DEFAULT_SIGNATURES[lang]]
    contact = " | ".join(x for x in (address, site or (address.split("@")[-1] if address and "@" in address else None)) if x)
    if contact:
        lines.append(contact)
    return "\n".join(lines)


def sign(letter: str, signature: str) -> str:
    """The letter with the signature below it, unless the letter already ends with that signature's first line."""
    letter = (letter or "").rstrip("\n")
    signature = (signature or "").strip("\n")
    if not signature.strip():
        return letter + "\n"
    if already_signed(letter, signature):
        return letter + "\n"
    return letter + "\n\n" + signature + "\n"


def already_signed(letter: str, signature: str) -> bool:
    def norm(s: str) -> str:
        return re.sub(r"\s+", " ", strip_bidi_controls(s)).strip().lower()

    first = norm(signature.strip("\n").split("\n")[0]) if signature.strip() else ""
    tail = [norm(x) for x in (letter or "").rstrip().split("\n")[-6:] if x.strip()]
    return bool(first) and first in tail


# ---- the message ---------------------------------------------------------------------------------

Recipient = Union[str, tuple]


def _addresses(entries: Iterable[Recipient]) -> list[Address]:
    """`Name <address>` strings, bare addresses or (name, address) pairs, as header addresses. Arabic display names are
    encoded on the wire by the email library (RFC 2047)."""
    out: list[Address] = []
    for entry in entries or ():
        if isinstance(entry, (tuple, list)):
            name, addr = (str(entry[0] or ""), str(entry[1] or "")) if len(entry) >= 2 else ("", str(entry[0]))
            pairs = [(name, addr)]
        else:
            pairs = getaddresses([str(entry)])
        for name, addr in pairs:
            addr = addr.strip()
            if not addr:
                continue
            if "@" not in addr or re.search(r"\s", addr):
                raise ValueError(f"{entry!r} is not an email address")
            try:
                out.append(Address(display_name=name.strip(), addr_spec=addr))
            except Exception as exc:  # the header registry rejects malformed addresses
                raise ValueError(f"{entry!r} is not an email address: {exc}") from exc
    return out


def bare_addresses(entries: Iterable[Recipient]) -> list[str]:
    return [a.addr_spec for a in _addresses(entries)]


def _set_text(msg: EmailMessage, text: str, subtype: str = "plain", alternative: bool = False) -> None:
    """Text parts are UTF-8. Arabic (or any mostly non-ASCII text) travels as base64, which every relay passes intact;
    text with the odd non-ASCII character as quoted-printable; plain ASCII as it is (7bit, readable in any mail
    source view), unless a line is longer than the 998 characters RFC 5322 allows on the wire."""
    kwargs: dict = {"subtype": subtype, "charset": "utf-8"}
    if not text.isascii():
        non_ascii = sum(1 for c in text if not c.isascii())
        kwargs["cte"] = "base64" if _ARABIC.search(text) or non_ascii > len(text) * 0.15 else "quoted-printable"
    elif any(len(line) > 900 for line in text.split("\n")):
        kwargs["cte"] = "quoted-printable"
    else:
        kwargs["cte"] = "7bit"  # Python would pick quoted-printable for any line over 78 characters, which is every paragraph
    if alternative:
        msg.add_alternative(text, **kwargs)
    else:
        msg.set_content(text, **kwargs)


def build_message(
    *,
    sender_name: str,
    sender_address: str,
    to: Iterable[Recipient],
    subject: str,
    body: str,
    cc: Iterable[Recipient] = (),
    bcc: Iterable[Recipient] = (),
    html: Union[str, bool, None] = None,
    attachments: Iterable[Union[str, Path, tuple]] = (),
    in_reply_to: Optional[str] = None,
    references: Union[str, Sequence[str], None] = None,
    headers: Optional[Mapping[str, str]] = None,
    reply_to: Optional[str] = None,
    message_id: Optional[str] = None,
) -> EmailMessage:
    """The complete message. `html=None` adds a right-to-left HTML alternative when the body is mostly Arabic and
    sends anything else as plain text; `html=False` forces plain text; a string is used as the HTML part as given.
    An attachment is a file path, or a (path, file name) pair when the recipient should see another name than the
    file has on disk (Arabic names are encoded on the wire by the email library, RFC 2231)."""
    msg = EmailMessage()
    msg["From"] = Address(display_name=sender_name or "", addr_spec=sender_address)
    to_list = _addresses(to)
    if not to_list:
        raise ValueError("an email needs at least one recipient")
    msg["To"] = to_list
    cc_list = _addresses(cc)
    if cc_list:
        msg["Cc"] = cc_list
    seen = {a.addr_spec.lower() for a in to_list + cc_list}
    bcc_list = [a for a in _addresses(bcc) if a.addr_spec.lower() not in seen]
    if bcc_list:
        msg["Bcc"] = bcc_list  # smtplib uses it for the envelope and removes it from what is transmitted
    msg["Subject"] = " ".join(str(subject or "").split())
    msg["Date"] = format_datetime(localtime())
    msg["Message-ID"] = message_id or make_msgid(domain=sender_address.split("@")[-1])
    if reply_to:
        msg["Reply-To"] = _addresses([reply_to])
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        chain = [references] if isinstance(references, str) else list(references or [])
        chain = [r for r in chain if r and r != in_reply_to] + [in_reply_to]
        msg["References"] = " ".join(dict.fromkeys(chain))
    for key, value in (headers or {}).items():
        if key.lower() in ("from", "to", "cc", "bcc", "subject", "date", "message-id", "in-reply-to", "references", "content-type", "mime-version"):
            raise ValueError(f"header {key} is set by the mail client and cannot be overridden")
        msg[key] = str(value)

    if html is None and is_mostly_arabic(body):
        html = to_html(body)
    plain = isolate_plain(body) if _ARABIC.search(body or "") else (body or "")
    _set_text(msg, plain)
    if html:
        _set_text(msg, str(html), subtype="html", alternative=True)

    for item in attachments or ():
        if isinstance(item, (tuple, list)):
            path, name = Path(item[0]), str(item[1] or "") or Path(item[0]).name
        else:
            path, name = Path(item), Path(item).name
        if not path.is_file():
            raise ValueError(f"attachment {path} is not a file")
        ctype, encoding = mimetypes.guess_type(path.name)
        if ctype is None or encoding is not None:
            ctype = "application/octet-stream"
        maintype, subtype = ctype.split("/", 1)
        msg.add_attachment(path.read_bytes(), maintype=maintype, subtype=subtype, filename=name)
    return msg
