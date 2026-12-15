"""New mail in the Horus mailbox, and which engagement each message belongs to.

A message belongs to an engagement when, in this order:
1. it answers a message on that engagement's record (its In-Reply-To or References name a Message-ID stored on a
   communication there, or the acknowledgement the intake sent);
2. its subject carries the engagement's code (`EGY-2026-004-finance`, or the short form `EGY-2026-004`);
3. its sender is a person recorded in exactly one open engagement (a stakeholder's contact, a meeting participant,
   a party to a recorded communication, or the person who made the website request).

Anything else is left for the operator and logged; a message is never guessed onto an engagement. The mailbox itself
is read through `horus_mail.MailClient.inbox`; the reader is passed in, so tests and a missing mail setup never
reach a server."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from . import reader

Reader = Callable[[Optional[datetime], int], list]


class MailUnavailable(RuntimeError):
    """The mailbox cannot be read now (not configured, or the mail package cannot list the inbox)."""


def default_reader(since: Optional[datetime], limit: int = 200) -> list[dict]:
    from horus_mail import MailClient, MailSettings

    settings = MailSettings.load()
    missing = settings.missing()
    if missing:
        raise MailUnavailable("the Horus mailbox is not configured (" + ", ".join(m.split(" ")[0] for m in missing) + ")")
    client = MailClient(settings)
    read = getattr(client, "inbox", None)
    if read is None:
        raise MailUnavailable("this version of the mail package cannot list the inbox")
    return list(read(since=since, limit=limit) or [])


def own_addresses() -> set[str]:
    """Addresses that are Horus itself or the operator: never a stakeholder, whatever the records say."""
    import os

    names = ("HORUS_MAIL_USER", "HORUS_MAIL_FROM_ADDRESS", "HORUS_OPERATOR_EMAIL", "HORUS_INTAKE_NOTIFY_EMAIL")
    return {a for name in names for a in reader.addresses(os.environ.get(name))}


def horus_addresses() -> set[str]:
    import os

    return {a for name in ("HORUS_MAIL_USER", "HORUS_MAIL_FROM_ADDRESS") for a in reader.addresses(os.environ.get(name))}


@dataclass
class Message:
    key: str  # what makes it the same message on a later pass: its Message-ID, else the mailbox id
    id: str  # what `horus-mail fetch` takes
    sender: str  # bare address, lower case
    sender_display: str
    subject: str
    date: Optional[datetime]
    replies_to: set[str] = field(default_factory=set)
    has_attachments: bool = False
    automatic: bool = False

    def brief(self) -> dict:
        return {"key": self.key, "id": self.id, "from": self.sender_display or self.sender, "subject": self.subject[:200], "date": reader.iso(self.date), "has_attachments": self.has_attachments, "automatic": self.automatic}


def normalise(raw: dict) -> Optional[Message]:
    """One mailbox entry as the reader returns it (keys: id, message_id, in_reply_to, references, from, subject, date,
    has_attachments; optional: from_address, received_at, automatic). Returns None for an entry with no identity."""
    if not isinstance(raw, dict):
        return None
    mids = sorted(reader.message_ids(raw.get("message_id")))
    ident = str(raw.get("id") or "").strip()
    key = mids[0] if mids else (f"id:{ident}" if ident else "")
    if not key:
        return None
    sender_field = raw.get("from_address") or raw.get("from")
    senders = sorted(reader.addresses(sender_field))
    display = raw.get("from")
    if isinstance(display, dict):
        display = " ".join(str(v) for v in display.values() if v)
    return Message(
        key=key,
        id=ident or key,
        sender=senders[0] if senders else "",
        sender_display=" ".join(str(display or "").split())[:160],
        subject=" ".join(str(raw.get("subject") or "").split()),
        date=reader.parse_time(raw.get("received_at") or raw.get("date")),
        replies_to=reader.message_ids(raw.get("in_reply_to")) | reader.message_ids(raw.get("references")),
        has_attachments=bool(raw.get("has_attachments")),
        automatic=bool(raw.get("automatic")),
    )


@dataclass
class Match:
    code: Optional[str]
    how: str  # thread | subject | sender | none | ambiguous
    detail: str = ""


class Matcher:
    """Built once per pass from every engagement folder (enabled or not), so that mail for an engagement the autopilot
    leaves alone is recognised as that engagement's and not handed to another one."""

    def __init__(self, engagements: list[tuple[str, Path, str]], own: Optional[set[str]] = None) -> None:
        self.books = {code: reader.correspondence(folder, code) for code, folder, _ in engagements}
        self.open = {code for code, _, status in engagements if status != "closed"}
        self.own = {a.lower() for a in (own or set())}
        short: dict[str, list[str]] = {}
        for code in self.books:
            m = re.match(r"^([A-Za-z]+-\d{4}-\d{3})(?:-|$)", code)
            if m:
                short.setdefault(m.group(1).lower(), []).append(code)
        self.short = {k: v[0] for k, v in short.items() if len(v) == 1}

    def match(self, message: Message) -> Match:
        by_thread = {(code, book.threads[mid]) for code, book in self.books.items() for mid in message.replies_to if mid in book.threads}
        codes = {code for code, _ in by_thread}
        if len(codes) == 1:
            code, com = sorted(by_thread)[0]
            return Match(code, "thread", com)
        if len(codes) > 1:
            return Match(None, "ambiguous", "the thread is on record in " + ", ".join(sorted(codes)))

        subject = message.subject.lower()
        named = {code for code in self.books if _has_token(subject, code.lower())}
        named |= {code for short, code in self.short.items() if _has_token(subject, short)}
        if len(named) == 1:
            return Match(next(iter(named)), "subject", "")
        if len(named) > 1:
            return Match(None, "ambiguous", "the subject names " + ", ".join(sorted(named)))

        if message.sender and message.sender not in self.own:
            known = {code: book.people[message.sender] for code, book in self.books.items() if code in self.open and message.sender in book.people}
            if len(known) == 1:
                code, where = next(iter(known.items()))
                return Match(code, "sender", where)
            if len(known) > 1:
                return Match(None, "ambiguous", "the sender is recorded in " + ", ".join(sorted(known)))
        return Match(None, "none", "")


def _has_token(text: str, token: str) -> bool:
    """`token` in `text`, not as part of a longer code (EGY-2026-001 must not match inside EGY-2026-0012)."""
    return bool(re.search(r"(?<![a-z0-9])" + re.escape(token) + r"(?![a-z0-9])", text))
