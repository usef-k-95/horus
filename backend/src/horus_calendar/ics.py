"""Email invitations that calendars understand (iCalendar RFC 5545, iTIP RFC 5546, iMIP RFC 6047).

Used when Google Calendar is not available to send the invitation: the message itself is built here
(text, HTML and a `text/calendar; method=REQUEST` part, plus the same calendar as an attachment) and sent
through the Horus mailbox with the SMTP settings of `horus_mail`.

Rules kept here: one stable UID per meeting, SEQUENCE grows with every change, times in UTC, the ORGANIZER
is the sending address, every ATTENDEE is asked to reply, lines are folded at 75 octets without ever cutting
a UTF-8 character (Arabic text survives), and line ends are CRLF."""

from __future__ import annotations

import re
import smtplib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, make_msgid
from typing import Any, Callable, Iterable, Optional, Sequence

from .errors import CalendarError, NotConfigured

PRODID = "-//Horus//horus_calendar 1.0//EN"
MAIL_SETUP_COMMAND = "~/Horus/configure"
_EMAIL = re.compile(r"^[^@\s<>\"',;:]+@[^@\s<>\"',;:]+\.[^@\s<>\"',;:]+$")


def valid_email(address: Optional[str]) -> bool:
    return bool(address and _EMAIL.match(address.strip()))


@dataclass
class Attendee:
    email: str
    name: Optional[str] = None
    role: str = "REQ-PARTICIPANT"
    partstat: str = "NEEDS-ACTION"


@dataclass
class CalendarObject:
    """Everything one iTIP message says about one meeting."""

    uid: str
    sequence: int
    start: datetime
    end: datetime
    summary: str
    organizer_email: str
    organizer_name: Optional[str] = None
    attendees: Sequence[Attendee] = field(default_factory=list)
    description: str = ""
    html_description: Optional[str] = None
    location: Optional[str] = None
    url: Optional[str] = None
    created: Optional[datetime] = None
    stamp: Optional[datetime] = None


# ---- text level ---------------------------------------------------------------------------------
def escape_text(value: str) -> str:
    """TEXT values: backslash, semicolon and comma are escaped, line breaks become \\n."""
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def clean_param(value: str) -> str:
    """A parameter value such as CN: no quotes, colons, semicolons, commas or control characters."""
    return re.sub(r"\s+", " ", re.sub(r'[\x00-\x1f\x7f";:,]', " ", value)).strip()


def fold(line: str, limit: int = 75) -> list[str]:
    """Split one content line into physical lines of at most `limit` octets; continuation lines start with a space.
    The cut always falls between two characters, never inside the bytes of one."""
    if len(line.encode("utf-8")) <= limit:
        return [line]
    pieces: list[str] = []
    current, size = "", 0
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > limit:
            pieces.append(current)
            current, size = " ", 1
        current += char
        size += width
    pieces.append(current)
    return pieces


def utc(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _person(prefix: str, email: str, name: Optional[str], params: Iterable[str] = ()) -> str:
    parts = [prefix, *params]
    cn = clean_param(name or "")
    if cn:
        parts.append(f"CN={cn}")
    return ";".join(parts) + f":mailto:{email}"


def _calendar(method: str, obj: CalendarObject, *, cancelled: bool) -> str:
    stamp = obj.stamp or datetime.now(timezone.utc)
    lines = [
        "BEGIN:VCALENDAR",
        f"PRODID:{PRODID}",
        "VERSION:2.0",
        "CALSCALE:GREGORIAN",
        f"METHOD:{method}",
        "BEGIN:VEVENT",
        f"UID:{obj.uid}",
        f"SEQUENCE:{int(obj.sequence)}",
        f"DTSTAMP:{utc(stamp)}",
        f"DTSTART:{utc(obj.start)}",
        f"DTEND:{utc(obj.end)}",
        f"SUMMARY:{escape_text(obj.summary)}",
    ]
    if obj.created and not cancelled:
        lines.append(f"CREATED:{utc(obj.created)}")
        lines.append(f"LAST-MODIFIED:{utc(stamp)}")
    if obj.description and not cancelled:
        lines.append(f"DESCRIPTION:{escape_text(obj.description)}")
    if obj.html_description and not cancelled:
        html = re.sub(r"\s*\n\s*", "", obj.html_description)
        lines.append(f"X-ALT-DESC;FMTTYPE=text/html:{html}")
    if obj.location:
        lines.append(f"LOCATION:{escape_text(obj.location)}")
    if obj.url and not cancelled:
        lines.append(f"URL:{obj.url}")
    lines.append(_person("ORGANIZER", obj.organizer_email, obj.organizer_name))
    for attendee in obj.attendees:
        params = ["CUTYPE=INDIVIDUAL", f"ROLE={attendee.role}"]
        if not cancelled:
            params += [f"PARTSTAT={attendee.partstat}", "RSVP=TRUE"]
        lines.append(_person("ATTENDEE", attendee.email, attendee.name or attendee.email, params))
    lines.append("STATUS:CANCELLED" if cancelled else "STATUS:CONFIRMED")
    if not cancelled:
        lines.append("TRANSP:OPAQUE")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    physical: list[str] = []
    for line in lines:
        physical.extend(fold(line))
    return "\r\n".join(physical) + "\r\n"


def build_request(obj: CalendarObject) -> str:
    """METHOD:REQUEST: a new invitation, or an update when SEQUENCE is higher than before."""
    if not obj.attendees:
        raise CalendarError("An invitation needs at least one guest with an email address.", code="no_guests")
    return _calendar("REQUEST", obj, cancelled=False)


def build_cancel(obj: CalendarObject) -> str:
    """METHOD:CANCEL for the whole meeting: same UID, a higher SEQUENCE, STATUS:CANCELLED."""
    return _calendar("CANCEL", obj, cancelled=True)


def unfold(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw.startswith((" ", "\t")) and lines:
            lines[-1] += raw[1:]
        elif raw:
            lines.append(raw)
    return lines


def read_reply(text: str) -> dict:
    """The parts of a guest's answer (METHOD:REPLY) that Horus records: {"method", "uid", "sequence", "replies": [{email, partstat}]}."""
    out: dict[str, Any] = {"method": None, "uid": None, "sequence": None, "replies": []}
    for line in unfold(text):
        head, _, value = line.partition(":")
        name, *params = head.split(";")
        name = name.upper()
        if name == "METHOD":
            out["method"] = value.strip().upper()
        elif name == "UID" and out["uid"] is None:
            out["uid"] = value.strip()
        elif name == "SEQUENCE" and value.strip().isdigit():
            out["sequence"] = int(value.strip())
        elif name == "ATTENDEE":
            found = {p.split("=", 1)[0].upper(): p.split("=", 1)[1] for p in params if "=" in p}
            address = re.sub(r"(?i)^mailto:", "", value.strip())
            out["replies"].append({"email": address.lower(), "partstat": found.get("PARTSTAT", "NEEDS-ACTION").upper()})
    return out


# ---- message level ------------------------------------------------------------------------------
def address_lines(attendees: Sequence[Attendee]) -> str:
    """An address list folded by hand, one address to a line, each name encoded on its own (RFC 2047). The email
    package's own folder puts the space after a comma inside the next encoded name, so mail programs showed the second
    guest as " م. كريم النجار", with a leading space."""
    entries = []
    for a in attendees:
        text = formataddr((a.name or "", a.email))
        name, _, address = text.rpartition(" <")
        entries.append(f"{name}\n <{address}" if name and len(text) > 72 else text)  # a long one: the address on the next line
    return ",\n ".join(entries)


def build_email(
    *,
    calendar_text: str,
    method: str,
    subject: str,
    plain: str,
    html: Optional[str],
    from_address: str,
    from_name: Optional[str],
    to: Sequence[Attendee],
    language: str = "ar",
    message_id_domain: Optional[str] = None,
    date: Optional[datetime] = None,
) -> EmailMessage:
    """multipart/mixed [ multipart/alternative [ text, html, text/calendar; method=… ], invite.ics ].

    Every part is base64, so the message is plain ASCII on the wire whatever the language."""
    msg = EmailMessage(policy=policy.SMTP.clone(refold_source="none"))  # only the To header below is stored raw, already folded
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name or "", from_address))
    msg.set_raw("To", address_lines(to))
    msg["Date"] = format_datetime(date or datetime.now(timezone.utc))
    msg["Message-ID"] = make_msgid(domain=message_id_domain or from_address.rsplit("@", 1)[-1])
    msg.set_content(plain, subtype="plain", charset="utf-8", cte="base64")
    if html:
        msg.add_alternative(html, subtype="html", charset="utf-8", cte="base64")
    msg.add_alternative(calendar_text, subtype="calendar", charset="utf-8", cte="base64", params={"method": method})
    name = "cancel.ics" if method == "CANCEL" else "invite.ics"
    msg.add_attachment(calendar_text.encode("utf-8"), maintype="application", subtype="ics", filename=name)
    msg["Content-Language"] = language  # set last: building the multipart moves Content-* headers into the first part
    return msg


def load_mail_settings() -> Any:
    """The SMTP settings of the Horus mailbox, read by `horus_mail` (the one place that knows them)."""
    from horus_mail.client import MailSettings

    return MailSettings.load()


def sender_of(mail_settings: Any) -> tuple[str, str]:
    """(address, display name) that Horus sends from."""
    address = getattr(mail_settings, "from_address", None) or getattr(mail_settings, "user", None) or ""
    return address, (getattr(mail_settings, "from_name", None) or "Horus")


def mail_missing(mail_settings: Any) -> list[str]:
    try:
        return list(mail_settings.missing())
    except Exception:
        return [name for name, value in (("HORUS_MAIL_USER", getattr(mail_settings, "user", None)), ("HORUS_MAIL_APP_PASSWORD", getattr(mail_settings, "app_password", None))) if not value]


def _starttls_smtp(host: str, port: int, timeout: float = 30.0) -> smtplib.SMTP:
    """A connection on any port but 465: plain at first, upgraded with STARTTLS before the password is sent, as
    `horus_mail.client.MailClient.deliver` does (port 587 on most providers)."""
    smtp = smtplib.SMTP(host, port, timeout=timeout)
    try:
        smtp.starttls()
    except BaseException:
        smtp.close()
        raise
    return smtp


def send_email(mail_settings: Any, msg: EmailMessage, recipients: Sequence[str], *, smtp_factory: Optional[Callable[..., Any]] = None, timeout: float = 30.0) -> dict:
    """Send through the Horus mailbox. Returns {"accepted": [...], "refused": {address: reason}}."""
    missing = mail_missing(mail_settings)
    if missing:
        raise NotConfigured(
            f"The Horus mailbox is not set up for sending ({', '.join(missing)}).",
            hint=f"Run {MAIL_SETUP_COMMAND} and enter the mailbox address and its app password.",
        )
    personal = getattr(mail_settings, "personal_address", None)
    if callable(personal) and personal() and not getattr(mail_settings, "allow_personal_mailbox", False):
        # the founder's rule: Horus never writes from a personal address on its own (horus_mail.client.personal_address)
        from horus_mail.client import PERSONAL_MAILBOX_PROBLEM

        raise NotConfigured(PERSONAL_MAILBOX_PROBLEM + ".", hint=f"Run {MAIL_SETUP_COMMAND} once the Horus mailbox exists.")
    recipients = [r for r in dict.fromkeys(recipients) if r]
    if not recipients:
        raise CalendarError("There is nobody to send the email to.", code="no_guests")
    sender, _ = sender_of(mail_settings)
    host = getattr(mail_settings, "smtp_host", None) or "smtp.gmail.com"
    port = int(getattr(mail_settings, "smtp_port", None) or 465)
    factory = smtp_factory or (smtplib.SMTP_SSL if port == 465 else _starttls_smtp)  # 465 is TLS from the first byte; any other port upgrades
    try:
        with factory(host, port, timeout=timeout) as smtp:
            smtp.login(mail_settings.user, mail_settings.app_password)
            refused = smtp.send_message(msg, from_addr=sender, to_addrs=list(recipients)) or {}
    except smtplib.SMTPAuthenticationError as exc:
        raise CalendarError(
            "The mail server refused the Horus mailbox's app password.",
            hint=f"Create a new app password for the mailbox and run {MAIL_SETUP_COMMAND} to enter it.",
            code="mail_auth",
        ) from exc
    except smtplib.SMTPRecipientsRefused as exc:
        raise CalendarError(
            "The mail server refused every guest address: " + ", ".join(sorted(exc.recipients)) + ".",
            hint="Correct the email addresses on the meeting record and run the command again.",
            code="mail_refused",
        ) from exc
    except smtplib.SMTPException as exc:
        raise CalendarError(f"The mail server did not accept the invitation ({type(exc).__name__}).", hint="Run the same command again in a few minutes.", code="mail_error") from exc
    except OSError as exc:
        raise CalendarError(f"The mail server could not be reached ({type(exc).__name__}).", hint="Check the internet connection of this Mac and run the same command again.", code="network") from exc
    refused_map = {address: str(reason) for address, reason in dict(refused).items()}
    return {"accepted": [r for r in recipients if r not in refused_map], "refused": refused_map}
