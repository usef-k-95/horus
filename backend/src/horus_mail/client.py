"""The Horus mailbox over plain IMAP and SMTP with an app password.

Nothing here is tied to one provider: the hosts and ports are settings, so moving the mailbox is configuration
only. Where the server is Google's (Gmail or Google Workspace) two extras are used, each behind a check of what
the server announces: the stable message id (X-GM-MSGID, the hex id the Gmail connector reports) and the
conversation id (X-GM-THRID). Everywhere else the same calls work through Message-ID and References headers.

Reading never changes the mailbox: folders are opened read-only and messages are fetched with PEEK."""

from __future__ import annotations

import email
import email.header
import email.policy
import email.utils
import imaplib
import mimetypes
import os
import re
import smtplib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence, Union

from dotenv import load_dotenv

from .compose import build_message, html_to_text

SAFE = re.compile(r"[^A-Za-z0-9._ -]+")
WHOLE_MESSAGE_LIMIT = 2_000_000  # larger messages are listed from their headers and the start of their text
SNIPPET_LENGTH = 200

# Free personal mail services. Horus writes from its own mailbox on the company domain, never from a person's private
# account (the founder's instruction). A sending address on one of these domains is reported by `horus-mail check` and
# `~/Horus/check`, and `horus send` refuses to let an email leave from it without the Supervisor's approval.
CONSUMER_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "msn.com", "passport.com",
    "yahoo.com", "ymail.com", "rocketmail.com", "icloud.com", "me.com", "mac.com", "aol.com", "aim.com",
    "proton.me", "protonmail.com", "protonmail.ch", "pm.me", "gmx.com", "gmx.net", "gmx.de", "web.de", "mail.com",
    "yandex.com", "yandex.ru", "ya.ru", "mail.ru", "zoho.com", "zohomail.com", "tutanota.com", "tuta.io", "tutamail.com",
    "fastmail.com", "hey.com", "qq.com", "163.com", "126.com", "naver.com",
})
_CONSUMER_FAMILIES = re.compile(r"^(?:yahoo|hotmail|outlook|live|windowslive|gmx|yandex|aol)\.[a-z]{2,3}(?:\.[a-z]{2})?$")
PERSONAL_MAILBOX_PROBLEM = "Horus is set to write from a personal address; create the Horus mailbox and run ~/Horus/configure"


def is_personal_address(address: Optional[str]) -> bool:
    """True for an address on a free personal mail service (Gmail, Outlook.com, Yahoo, iCloud and the like)."""
    text = str(address or "").strip().lower()
    if "@" not in text:
        return False
    domain = text.rsplit("@", 1)[-1].strip(" >.")
    return domain in CONSUMER_DOMAINS or bool(_CONSUMER_FAMILIES.match(domain))


def mask_address(address: Optional[str]) -> str:
    """`y***@gmail.com`: enough to recognise an address without writing it out."""
    if not address or "@" not in address:
        return "(not set)"
    local, domain = address.strip().split("@", 1)
    return f"{local[:1]}***@{domain}"


@dataclass
class MailSettings:
    user: Optional[str] = None
    app_password: Optional[str] = None
    imap_host: str = "imap.gmail.com"
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    from_name: str = "Horus"
    from_address: Optional[str] = None  # an alias the mailbox may send as; defaults to the mailbox address
    operator_email: Optional[str] = None  # the operator's own address: blind-copied on every outbound email
    imap_port: int = 993
    allow_personal_mailbox: bool = False  # HORUS_ALLOW_PERSONAL_MAILBOX=1: the operator accepts sending from a personal address

    @classmethod
    def load(cls) -> "MailSettings":
        load_dotenv(override=False)
        return cls(
            user=(os.getenv("HORUS_MAIL_USER") or "").strip() or None,
            app_password=os.getenv("HORUS_MAIL_APP_PASSWORD") or None,
            imap_host=os.getenv("HORUS_MAIL_IMAP_HOST") or "imap.gmail.com",
            smtp_host=os.getenv("HORUS_MAIL_SMTP_HOST") or "smtp.gmail.com",
            smtp_port=int(os.getenv("HORUS_MAIL_SMTP_PORT") or "465"),
            from_name=os.getenv("HORUS_MAIL_FROM_NAME") or "Horus",
            from_address=(os.getenv("HORUS_MAIL_FROM_ADDRESS") or "").strip() or None,
            operator_email=(os.getenv("HORUS_OPERATOR_EMAIL") or os.getenv("HORUS_INTAKE_NOTIFY_EMAIL") or "").strip() or None,
            imap_port=int(os.getenv("HORUS_MAIL_IMAP_PORT") or "993"),
            allow_personal_mailbox=(os.getenv("HORUS_ALLOW_PERSONAL_MAILBOX") or "").strip().lower() in ("1", "true", "yes"),
        )

    @property
    def address(self) -> str:
        """The address mail is sent from: the alias when one is set, else the mailbox itself."""
        return self.from_address or self.user or ""

    def personal_address(self) -> Optional[str]:
        """The sending address (the From alias or the mailbox itself) when it is on a free personal mail service, else
        None. Anything that sends on Horus's behalf without a person's approval checks this first and stops unless
        `allow_personal_mailbox` is set (PERSONAL_MAILBOX_PROBLEM says what to do)."""
        for address in (self.from_address, self.user):
            if address and is_personal_address(address):
                return address
        return None

    def missing(self) -> list[str]:
        out = []
        if not self.user:
            out.append("HORUS_MAIL_USER")
        if not self.app_password:
            out.append("HORUS_MAIL_APP_PASSWORD (an app password for the Horus mailbox; never the account password)")
        return out


def safe_filename(name: str, fallback: str = "attachment") -> str:
    name = (name or "").strip().replace("/", "_")
    name = SAFE.sub("_", name)
    return name[:120] or fallback


def save_attachments(message: EmailMessage, dest: Path, include_inline: bool = False) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    for part in message.iter_attachments():
        disposition = part.get_content_disposition()
        if disposition == "inline" and not include_inline:
            continue
        filename = part.get_filename()
        if not filename:
            ext = mimetypes.guess_extension(part.get_content_type()) or ".bin"
            filename = f"attachment{ext}"
        target = dest / safe_filename(filename)
        counter = 1
        while target.exists():
            target = dest / f"{target.stem}-{counter}{target.suffix}"
            counter += 1
        target.write_bytes(part.get_payload(decode=True) or b"")
        saved.append(target)
    return saved


MEET_LINK = re.compile(r"https://meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}")
ZOOM_LINK = re.compile(r"https://[\w.-]*zoom\.us/j/\d+(?:\?pwd=[\w.-]+)?")
TEAMS_LINK = re.compile(r"https://teams\.microsoft\.com/l/meetup-join/[^\s\"<>]+")


def find_meeting_link(text: str) -> tuple[Optional[str], Optional[str]]:
    for platform, pattern in (("meet", MEET_LINK), ("zoom", ZOOM_LINK), ("teams", TEAMS_LINK)):
        m = pattern.search(text or "")
        if m:
            return platform, m.group(0)
    return None, None


def parse_ics(text: str) -> dict:
    """Minimal iCalendar parser: unfolds lines, returns the first VEVENT's key fields and the meeting link."""
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw.startswith((" ", "\t")) and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    event: dict = {"attendees": []}
    in_event = False
    for line in lines:
        if line.startswith("BEGIN:VEVENT"):
            in_event = True
            continue
        if line.startswith("END:VEVENT"):
            break
        if not in_event or ":" not in line:
            continue
        key_part, value = line.split(":", 1)
        key, *params = key_part.split(";")
        param_map = dict(p.split("=", 1) for p in params if "=" in p)
        if key in ("DTSTART", "DTEND"):
            event[key.lower()] = value
            if "TZID" in param_map:
                event[key.lower() + "_tzid"] = param_map["TZID"]
        elif key in ("SUMMARY", "LOCATION", "DESCRIPTION", "URL", "UID", "ORGANIZER", "STATUS"):
            event[key.lower()] = value.replace("\\n", "\n").replace("\\,", ",")
        elif key == "ATTENDEE":
            event["attendees"].append({"email": value.replace("mailto:", ""), "cn": param_map.get("CN"), "partstat": param_map.get("PARTSTAT")})
    blob = " ".join(str(event.get(k, "")) for k in ("location", "description", "url"))
    platform, link = find_meeting_link(blob)
    event["platform"] = platform
    event["meeting_link"] = link
    return event


# ---- reading helpers ---------------------------------------------------------------------------

def _decode(value: Optional[str]) -> str:
    """A header as readable text (encoded words decoded, folding removed)."""
    if value is None:
        return ""
    try:
        text = str(email.header.make_header(email.header.decode_header(str(value))))
    except Exception:
        text = str(value)
    return " ".join(text.split())


def _address_list(message: EmailMessage, name: str) -> list[str]:
    values = [str(v) for v in message.get_all(name, [])]
    return [addr.strip().lower() for _, addr in email.utils.getaddresses(values) if addr and "@" in addr]


def _message_ids(value: Optional[str]) -> list[str]:
    return re.findall(r"<[^<>\s]+>", str(value or ""))


def _utc_iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def message_date(message: EmailMessage) -> Optional[datetime]:
    try:
        parsed = email.utils.parsedate_to_datetime(str(message.get("Date")))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def body_text(message: EmailMessage) -> str:
    """The text of a message: the plain part, else the HTML part rendered as text."""
    try:
        part = message.get_body(preferencelist=("plain", "html"))
    except Exception:
        part = None
    if part is None:
        return ""
    try:
        content = part.get_content()
    except (LookupError, UnicodeError, ValueError):
        payload = part.get_payload(decode=True) or b""
        content = payload.decode("utf-8", errors="replace")
    if not isinstance(content, str):
        return ""
    return html_to_text(content) if part.get_content_type() == "text/html" else content


def attachment_names(message: EmailMessage) -> list[str]:
    names = []
    try:
        parts = list(message.iter_attachments())
    except Exception:
        parts = []
    for part in parts:
        if part.get_content_disposition() == "inline" and not part.get_filename():
            continue
        names.append(_decode(part.get_filename()) or f"attachment{mimetypes.guess_extension(part.get_content_type()) or ''}")
    return names


def is_automatic(message: EmailMessage) -> bool:
    """Out-of-office replies, bounces and list mail: nothing a person wrote to Horus. The autopilot should not wake for
    these, and Horus should never answer them (an answer to an auto-reply starts a loop)."""
    auto = str(message.get("Auto-Submitted") or "").strip().lower()
    if auto and auto != "no":
        return True
    if message.get("X-Autoreply") or message.get("X-Autorespond") or message.get("X-Auto-Response-Suppress") or message.get("List-Id") or message.get("List-Unsubscribe"):
        return True
    if str(message.get("Precedence") or "").strip().lower() in ("bulk", "junk", "list", "auto_reply"):
        return True
    sender = " ".join(_address_list(message, "From"))
    if re.match(r"(mailer-daemon|postmaster|no-?reply|do-?not-?reply|bounce)", sender):
        return True
    return str(message.get_content_type()).lower() == "multipart/report"


def summarise(message: EmailMessage, *, uid: Optional[str] = None, gmail_id: Optional[str] = None, folder: Optional[str] = None, received_at: Optional[datetime] = None, seen: Optional[bool] = None, truncated: bool = False) -> dict:
    """One message as the dictionary `MailClient.inbox` returns (see there for the keys)."""
    text = body_text(message)
    names = attachment_names(message)
    sender = email.utils.getaddresses([str(v) for v in message.get_all("From", [])])
    from_name, from_address = (_decode(sender[0][0]), sender[0][1].strip().lower()) if sender else ("", "")
    message_id = (_message_ids(message.get("Message-ID")) or [""])[0]
    in_reply_to = (_message_ids(message.get("In-Reply-To")) or [None])[0]
    date = message_date(message) or received_at
    return {
        "id": gmail_id or (str(uid) if uid is not None else message_id),
        "message_id": message_id,
        "in_reply_to": in_reply_to,
        "references": _message_ids(message.get("References")),
        "from": f"{from_name} <{from_address}>" if from_name else from_address,
        "to": _address_list(message, "To"),
        "cc": _address_list(message, "Cc"),
        "subject": _decode(message.get("Subject")),
        "date": _utc_iso(date),
        "has_attachments": bool(names) or (truncated and str(message.get_content_type()).lower() == "multipart/mixed"),
        "snippet": " ".join(text.split())[:SNIPPET_LENGTH],
        # beyond the contract
        "from_name": from_name,
        "from_address": from_address,
        "attachments": names,
        "automatic": is_automatic(message),
        "received_at": _utc_iso(received_at),
        "seen": seen,
        "uid": str(uid) if uid is not None else None,
        "gmail_id": gmail_id,
        "folder": folder,
    }


def _quote(folder: str) -> str:
    return '"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"'


class MailClient:
    def __init__(self, settings: Optional[MailSettings] = None) -> None:
        self.settings = settings or MailSettings.load()

    # -- IMAP ------------------------------------------------------------------------------
    def _imap(self) -> imaplib.IMAP4_SSL:
        missing = self.settings.missing()
        if missing:
            raise RuntimeError("mail not configured: " + ", ".join(missing))
        # a dead connection must not hang the watcher's pass for ever: give up after a minute without an answer
        conn = imaplib.IMAP4_SSL(self.settings.imap_host, self.settings.imap_port, timeout=60)
        conn.login(self.settings.user, self.settings.app_password)
        return conn

    @staticmethod
    def _google(conn) -> bool:
        """Whether the server announces Google's IMAP extensions (stable message ids and conversation ids)."""
        caps = getattr(conn, "capabilities", ()) or ()
        return any(str(c.decode() if isinstance(c, bytes) else c).upper() == "X-GM-EXT-1" for c in caps)

    @staticmethod
    def _special_folder(conn, flag: str) -> Optional[str]:
        """The folder the server marks with a special-use flag such as \\All or \\Sent (RFC 6154), whatever its name."""
        try:
            status, rows = conn.list()
        except Exception:
            return None
        if status != "OK":
            return None
        for row in rows or []:
            line = row.decode("utf-8", errors="replace") if isinstance(row, bytes) else str(row)
            m = re.match(r'\((?P<flags>[^)]*)\)\s+(?:"[^"]*"|NIL)\s+(?P<name>.+)$', line)
            if m and flag.lower() in m.group("flags").lower().split():
                return m.group("name").strip().strip('"')
        return None

    def _select(self, conn, folder: str) -> None:
        status, _ = conn.select(_quote(folder), readonly=True)
        if status != "OK":
            raise LookupError(f"folder {folder!r} cannot be opened")

    def _search(self, conn, *criteria: str) -> list[bytes]:
        status, data = conn.uid("SEARCH", None, *criteria)
        if status != "OK":
            return []
        return (data[0] or b"").split() if data else []

    @staticmethod
    def _fetch_parts(conn, uid: bytes, spec: str) -> tuple[str, list[bytes]]:
        """The metadata line and the literal payloads of one FETCH response."""
        status, parts = conn.uid("FETCH", uid, spec)
        if status != "OK" or not parts:
            raise LookupError(f"message {uid!r} cannot be fetched")
        meta, payloads = "", []
        for part in parts:
            if isinstance(part, tuple):
                meta += " " + part[0].decode("utf-8", errors="replace")
                payloads.append(part[1])
            elif isinstance(part, bytes):
                meta += " " + part.decode("utf-8", errors="replace")
        return meta, payloads

    def _read(self, conn, uid: bytes, folder: str, google: bool, whole: bool = False) -> tuple[EmailMessage, dict]:
        """Fetch one message (or, for a very large one, its headers and the start of its text) with its metadata."""
        extra = " X-GM-MSGID" if google else ""
        meta, _ = self._fetch_parts(conn, uid, f"(RFC822.SIZE INTERNALDATE FLAGS{extra})")
        size = int((re.search(r"RFC822\.SIZE (\d+)", meta) or [0, 0])[1])
        truncated = not whole and size > WHOLE_MESSAGE_LIMIT
        if truncated:
            _, payloads = self._fetch_parts(conn, uid, "(BODY.PEEK[HEADER] BODY.PEEK[TEXT]<0.20000>)")
            raw = b"".join(payloads)
        else:
            _, payloads = self._fetch_parts(conn, uid, "(BODY.PEEK[])")
            raw = payloads[0] if payloads else b""
        message = email.message_from_bytes(raw, policy=email.policy.default)
        received = None
        m = re.search(r'INTERNALDATE "([^"]+)"', meta)
        if m:
            try:
                received = datetime.strptime(m.group(1).strip(), "%d-%b-%Y %H:%M:%S %z")
            except ValueError:
                received = None
        gm = re.search(r"X-GM-MSGID (\d+)", meta)
        flags = re.search(r"FLAGS \(([^)]*)\)", meta)
        info = {
            "uid": uid.decode(),
            "gmail_id": format(int(gm.group(1)), "x") if gm else None,
            "folder": folder,
            "received_at": received,
            "seen": ("\\seen" in flags.group(1).lower()) if flags else None,
            "truncated": truncated,
        }
        return message, info

    def inbox(self, since: Optional[datetime] = None, limit: int = 50, *, folder: str = "INBOX", unseen: bool = False) -> list[dict]:
        """The most recent messages in the Horus inbox, newest first, without marking anything read.

        `since` keeps only messages that arrived at or after that moment (a naive datetime is taken as UTC).
        Each message is a dict with: `id` (pass it to `fetch`; the Google message id in hex where the server has
        one, else the IMAP UID), `message_id`, `in_reply_to` (or None), `references` (list of Message-IDs), `from`
        ("Name <address>"), `to` and `cc` (lists of bare lower-case addresses), `subject`, `date` (ISO 8601, UTC),
        `has_attachments`, `snippet` (the first 200 characters of the text). Also: `from_name`, `from_address`,
        `attachments` (file names), `automatic` (an auto-reply, bounce or list mail), `received_at`, `seen`, `uid`,
        `gmail_id`, `folder`."""
        if since is not None and since.tzinfo is None:
            since = since.replace(tzinfo=timezone.utc)
        conn = self._imap()
        try:
            self._select(conn, folder)
            google = self._google(conn)
            criteria = []
            if since is not None:
                criteria.append("SINCE " + (since.astimezone(timezone.utc) - timedelta(days=1)).strftime("%d-%b-%Y"))  # the server compares dates only
            if unseen:
                criteria.append("UNSEEN")
            uids = self._search(conn, " ".join(criteria) or "ALL")
            out: list[dict] = []
            for uid in reversed(uids):  # newest first
                message, info = self._read(conn, uid, folder, google)
                if since is not None:
                    arrived = info["received_at"] or message_date(message)
                    if arrived is not None and arrived < since:
                        continue
                out.append(summarise(message, **info))
                if len(out) >= max(1, int(limit)):
                    break
            return out
        finally:
            self._logout(conn)

    @staticmethod
    def _logout(conn) -> None:
        try:
            conn.logout()
        except Exception:
            pass

    def _locate(self, conn, identifier: str, folder: Optional[str], google: bool) -> tuple[str, bytes]:
        """Find a message by Message-ID (anything with an @), IMAP UID (digits) or Google message id (hex).
        Returns the folder it was found in and its UID there."""
        ident = identifier.strip()
        folders = [folder] if folder else []
        if "@" in ident:
            wanted = ident if ident.startswith("<") else f"<{ident}>"
            if not folders:
                everything = self._special_folder(conn, "\\All")
                sent = self._special_folder(conn, "\\Sent")
                folders = [f for f in (everything, "INBOX", sent) if f]
            for name in dict.fromkeys(folders):
                try:
                    self._select(conn, name)
                except LookupError:
                    continue
                uids = self._search(conn, f'HEADER Message-ID "{wanted}"')
                if uids:
                    return name, uids[-1]
            raise LookupError(f"no message with Message-ID {wanted} in {', '.join(folders) or 'the mailbox'}")
        if ident.isdigit() and len(ident) <= 10:
            name = folders[0] if folders else "INBOX"
            self._select(conn, name)
            uids = self._search(conn, f"UID {ident}")
            if not uids:
                raise LookupError(f"no message with UID {ident} in {name}")
            return name, uids[-1]
        if re.fullmatch(r"[0-9a-fA-F]{8,20}", ident):
            if not google:
                raise LookupError(f"{ident} looks like a Google message id, but this mail server does not offer them: use the Message-ID or the UID")
            name = folders[0] if folders else (self._special_folder(conn, "\\All") or "[Gmail]/All Mail")
            self._select(conn, name)
            uids = self._search(conn, f"X-GM-MSGID {int(ident, 16)}")
            if not uids:
                raise LookupError(f"message {ident} not found in {name}")
            return name, uids[-1]
        raise LookupError(f"{identifier!r} is not a Message-ID, a UID or a Google message id")

    def fetch(self, identifier: str, folder: Optional[str] = None) -> EmailMessage:
        """One whole message, by Message-ID, IMAP UID (with its folder, default INBOX) or Google message id (hex)."""
        conn = self._imap()
        try:
            name, uid = self._locate(conn, identifier, folder, self._google(conn))
            message, _ = self._read(conn, uid, name, False, whole=True)
            return message
        finally:
            self._logout(conn)

    def thread(self, identifier: str, limit: int = 50) -> list[dict]:
        """The conversation a message belongs to, oldest first, received and sent. Each entry is an `inbox` dict plus
        `body` (the full text). On Google's servers the server's own conversation id is used; elsewhere the thread is
        rebuilt from Message-ID and References headers across the inbox and the sent folder."""
        conn = self._imap()
        try:
            google = self._google(conn)
            name, uid = self._locate(conn, identifier, None, google)
            found: dict[str, dict] = {}

            def add(folder_name: str, uids: list[bytes]) -> None:
                for u in uids[-limit:]:
                    message, info = self._read(conn, u, folder_name, google, whole=True)
                    entry = summarise(message, **info)
                    entry["body"] = body_text(message)
                    found.setdefault(entry["message_id"] or f"{folder_name}:{entry['uid']}", entry)

            if google:
                meta, _ = self._fetch_parts(conn, uid, "(X-GM-THRID)")
                thrid = re.search(r"X-GM-THRID (\d+)", meta)
                everything = self._special_folder(conn, "\\All") or name
                if thrid:
                    self._select(conn, everything)
                    add(everything, self._search(conn, f"X-GM-THRID {thrid.group(1)}"))
            if not found:
                seed, _ = self._read(conn, uid, name, google, whole=True)
                ids = list(dict.fromkeys(_message_ids(seed.get("References")) + _message_ids(seed.get("In-Reply-To")) + _message_ids(seed.get("Message-ID"))))
                folders = list(dict.fromkeys(f for f in (name, "INBOX", self._special_folder(conn, "\\Sent")) if f))
                for folder_name in folders:
                    try:
                        self._select(conn, folder_name)
                    except LookupError:
                        continue
                    uids: list[bytes] = []
                    for mid in ids:
                        for criterion in (f'HEADER Message-ID "{mid}"', f'HEADER References "{mid}"', f'HEADER In-Reply-To "{mid}"'):
                            uids += self._search(conn, criterion)
                    add(folder_name, sorted(set(uids), key=int))
            return sorted(found.values(), key=lambda e: (e.get("date") or e.get("received_at") or "", e.get("uid") or ""))[-limit:]
        finally:
            self._logout(conn)

    def fetch_by_gmail_id(self, gmail_message_id_hex: str, folder: str = "[Gmail]/All Mail") -> EmailMessage:
        """Kept for callers that hold the hex ids the Gmail connector reports. Works only where the server is Google's."""
        conn = self._imap()
        try:
            if not self._google(conn):
                raise LookupError("this mail server does not offer Google message ids: fetch by Message-ID or UID instead")
            try:
                self._select(conn, folder)
            except LookupError:
                self._select(conn, self._special_folder(conn, "\\All") or "INBOX")
            uids = self._search(conn, f"X-GM-MSGID {int(gmail_message_id_hex, 16)}")
            if not uids:
                raise LookupError(f"message {gmail_message_id_hex} not found in {folder}")
            _, payloads = self._fetch_parts(conn, uids[-1], "(BODY.PEEK[])")
            return email.message_from_bytes(payloads[0], policy=email.policy.default)
        finally:
            self._logout(conn)

    def list_recent(self, folder: str = "INBOX", days: int = 7, limit: int = 50) -> list[dict]:
        """Headers of recent messages, oldest first (kept for `horus-mail list`; `inbox` returns more)."""
        from datetime import date

        conn = self._imap()
        try:
            self._select(conn, folder)
            google = self._google(conn)
            since = (date.today() - timedelta(days=days)).strftime("%d-%b-%Y")
            uids = self._search(conn, f"SINCE {since}")[-limit:]
            out = []
            for uid in uids:
                meta, payloads = self._fetch_parts(conn, uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID)]" + (" X-GM-MSGID" if google else "") + ")")
                header = email.message_from_bytes(payloads[0] if payloads else b"", policy=email.policy.default)
                m = re.search(r"X-GM-MSGID (\d+)", meta)
                out.append({"uid": uid.decode(), "gmail_id": format(int(m.group(1)), "x") if m else None, "message_id": (_message_ids(header.get("Message-ID")) or [None])[0], "from": _decode(header.get("From")), "subject": _decode(header.get("Subject")), "date": header.get("Date")})
            return out
        finally:
            self._logout(conn)

    # -- SMTP ------------------------------------------------------------------------------
    def compose(
        self,
        to: Iterable[str],
        subject: str,
        body: str,
        *,
        cc: Iterable[str] = (),
        html: Union[str, bool, None] = None,
        attachments: Iterable[Path] = (),
        in_reply_to: Optional[str] = None,
        bcc: Iterable[str] = (),
        headers: Optional[Mapping[str, str]] = None,
        references: Union[str, Sequence[str], None] = None,
        reply_to: Optional[str] = None,
    ) -> EmailMessage:
        """The message `send` would transmit, without sending it."""
        address = self.settings.address
        if not address:
            raise RuntimeError("mail not configured: HORUS_MAIL_USER")
        return build_message(sender_name=self.settings.from_name, sender_address=address, to=to, subject=subject, body=body, cc=cc, bcc=bcc, html=html, attachments=attachments, in_reply_to=in_reply_to, references=references, headers=headers, reply_to=reply_to)

    def deliver(self, message: EmailMessage) -> str:
        """Hand a composed message to the SMTP server. Port 465 is TLS from the first byte; any other port upgrades with STARTTLS."""
        missing = self.settings.missing()
        if missing:
            raise RuntimeError("mail not configured: " + ", ".join(missing))
        if int(self.settings.smtp_port) == 465:
            with smtplib.SMTP_SSL(self.settings.smtp_host, self.settings.smtp_port, timeout=60) as smtp:
                smtp.login(self.settings.user, self.settings.app_password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=60) as smtp:
                smtp.starttls()
                smtp.login(self.settings.user, self.settings.app_password)
                smtp.send_message(message)
        return str(message["Message-ID"] or "")

    def send(
        self,
        to: Iterable[str],
        subject: str,
        body: str,
        *,
        cc: Iterable[str] = (),
        html: Union[str, bool, None] = None,
        attachments: Iterable[Path] = (),
        in_reply_to: Optional[str] = None,
        bcc: Iterable[str] = (),
        headers: Optional[Mapping[str, str]] = None,
        references: Union[str, Sequence[str], None] = None,
        reply_to: Optional[str] = None,
    ) -> str:
        """Send an email and return its Message-ID. Recipients are bare addresses or `Name <address>`.
        A body that is mostly Arabic goes out as right-to-left HTML with a plain-text alternative unless `html` says
        otherwise (a string is used as the HTML part; False forces plain text). `bcc` recipients receive the message
        without appearing in it."""
        missing = self.settings.missing()
        if missing:
            raise RuntimeError("mail not configured: " + ", ".join(missing))
        message = self.compose(to, subject, body, cc=cc, html=html, attachments=attachments, in_reply_to=in_reply_to, bcc=bcc, headers=headers, references=references, reply_to=reply_to)
        return self.deliver(message)
