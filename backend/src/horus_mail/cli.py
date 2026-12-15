"""`horus-mail`: read the Horus mailbox (inbox, thread, fetch with attachments and invites), parse .ics, and send raw.

Engagement email is sent with `horus send COM-…`, which applies the engagement's safeguards and records the result;
`horus-mail send` transmits exactly what it is given."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import typer

from .client import PERSONAL_MAILBOX_PROBLEM, MailClient, MailSettings, body_text, is_personal_address, mask_address, parse_ics, safe_filename, save_attachments, summarise

app = typer.Typer(help="The Horus mailbox over IMAP and SMTP: read the inbox, a conversation or one message with its attachments; parse .ics; send.", no_args_is_help=True)


def _mask(address: Optional[str]) -> str:
    return mask_address(address)


def parse_since(value: Optional[str]) -> Optional[datetime]:
    """`2026-12-13`, `2026-12-13T09:00:00+02:00`, or an age such as `90m`, `6h`, `2d` (minutes, hours, days ago)."""
    if not value:
        return None
    text = value.strip()
    m = re.fullmatch(r"(\d+)\s*([mhd])", text, re.IGNORECASE)
    if m:
        unit = {"m": "minutes", "h": "hours", "d": "days"}[m.group(2).lower()]
        return datetime.now(timezone.utc) - timedelta(**{unit: int(m.group(1))})
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise typer.BadParameter(f"{value!r} is not a date, a date and time (ISO 8601) or an age such as 6h or 2d")
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _fail(exc: Exception) -> None:
    typer.echo(f"error: {exc}", err=True)
    raise typer.Exit(code=1)


@app.command()
def check(connect: bool = typer.Option(False, "--connect", help="Also sign in to the IMAP and SMTP servers (reads and sends nothing)")) -> None:
    """Show whether the mailbox is configured (the password is never shown). Exit code 2: something is missing;
    4: the mailbox is a personal address (Horus must write from its own mailbox); 3: signing in failed."""
    s = MailSettings.load()
    personal = s.personal_address()

    def shown(address: Optional[str]) -> str:  # a personal address is never written out in full
        if not address:
            return "(not set)"
        return mask_address(address) if is_personal_address(address) else address

    typer.echo(f"mailbox: {shown(s.user)}  sender: {s.from_name} <{shown(s.address)}>")
    typer.echo(f"imap: {s.imap_host}:{s.imap_port}  smtp: {s.smtp_host}:{s.smtp_port}")
    typer.echo(f"blind copy to the operator: {_mask(s.operator_email)}" + ("" if s.operator_email else " (set HORUS_OPERATOR_EMAIL: emails at level notify are refused without it)"))
    missing = s.missing()
    if missing:
        typer.echo("missing: " + ", ".join(missing))
        raise typer.Exit(code=2)
    if personal and not s.allow_personal_mailbox:
        typer.echo(f"problem: {PERSONAL_MAILBOX_PROBLEM} (it is {mask_address(personal)}).")
        typer.echo("         Until then Horus sends no email on its own; the Supervisor can still approve one at a time with horus send COM-… --approve.")
    elif personal:
        typer.echo(f"warning: Horus writes from a personal address ({mask_address(personal)}) because HORUS_ALLOW_PERSONAL_MAILBOX is set. {PERSONAL_MAILBOX_PROBLEM}.")
    if connect:
        import imaplib
        import smtplib

        try:
            conn = imaplib.IMAP4_SSL(s.imap_host, s.imap_port)
            conn.login(s.user, s.app_password)
            conn.logout()
            typer.echo("imap sign-in: ok")
            if int(s.smtp_port) == 465:
                smtp = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=30)
            else:
                smtp = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=30)
                smtp.starttls()
            smtp.login(s.user, s.app_password)
            smtp.quit()
            typer.echo("smtp sign-in: ok")
        except Exception as exc:  # wrong password, app passwords disabled, IMAP switched off, no network
            typer.echo(f"sign-in failed: {type(exc).__name__}: {exc}")
            raise typer.Exit(code=3)
    if personal and not s.allow_personal_mailbox:
        raise typer.Exit(code=4)
    typer.echo("ready")


@app.command()
def inbox(
    since: Optional[str] = typer.Option(None, "--since", help="Only messages that arrived since: a date, an ISO 8601 date and time, or an age such as 90m, 6h, 2d"),
    limit: int = typer.Option(30, "--limit", help="At most this many messages (newest first)"),
    as_json: bool = typer.Option(False, "--json", help="Print the full records as JSON"),
    unseen: bool = typer.Option(False, "--unseen", help="Only messages not yet opened in the mailbox"),
    folder: str = typer.Option("INBOX", "--folder"),
) -> None:
    """The Horus inbox, newest first. Nothing is marked read. Use the id with `horus-mail fetch` or `horus-mail thread`."""
    try:
        messages = MailClient().inbox(parse_since(since), limit, folder=folder, unseen=unseen)
    except (RuntimeError, LookupError, OSError) as exc:
        _fail(exc)
    if as_json:
        typer.echo(json.dumps(messages, ensure_ascii=False, indent=2, default=str))
        return
    if not messages:
        typer.echo("no messages")
        return
    for m in messages:
        marks = ("  [attachments: " + ", ".join(m["attachments"]) + "]" if m["attachments"] else ("  [attachments]" if m["has_attachments"] else "")) + ("  [automatic]" if m["automatic"] else "")
        typer.echo(f"{m['id']}  {str(m['date'] or '')[:16]}  {m['from']}")
        typer.echo(f"    {m['subject'] or '(no subject)'}{marks}")
        typer.echo(f"    {m['snippet']}")
        typer.echo(f"    Message-ID {m['message_id'] or '(none)'}" + (f"  in reply to {m['in_reply_to']}" if m["in_reply_to"] else ""))


@app.command()
def thread(identifier: str = typer.Argument(..., help="A Message-ID, an inbox id, or a UID"), as_json: bool = typer.Option(False, "--json"), limit: int = typer.Option(50, "--limit")) -> None:
    """The whole conversation a message belongs to, oldest first, with the text of every message."""
    try:
        messages = MailClient().thread(identifier, limit)
    except (RuntimeError, LookupError, OSError) as exc:
        _fail(exc)
    if as_json:
        typer.echo(json.dumps(messages, ensure_ascii=False, indent=2, default=str))
        return
    for m in messages:
        typer.echo("=" * 72)
        typer.echo(f"From:    {m['from']}\nTo:      {', '.join(m['to'])}" + (f"\nCc:      {', '.join(m['cc'])}" if m["cc"] else "") + f"\nDate:    {m['date']}\nSubject: {m['subject']}\nMessage-ID: {m['message_id']}" + (f"\nAttachments: {', '.join(m['attachments'])}" if m["attachments"] else ""))
        typer.echo("")
        typer.echo(m.get("body") or "")


@app.command("list")
def list_recent(days: int = typer.Option(7), folder: str = typer.Option("INBOX"), limit: int = typer.Option(30)) -> None:
    """Recent messages, oldest first, one line each (`inbox` shows more)."""
    try:
        rows = MailClient().list_recent(folder, days, limit)
    except (RuntimeError, LookupError, OSError) as exc:
        _fail(exc)
    for m in rows:
        typer.echo(f"{m['gmail_id'] or m['uid']:<18} {str(m['date'])[:25]:<26} {str(m['from'])[:30]:<31} {m['subject']}")


@app.command()
def fetch(
    identifier: str = typer.Argument(..., help="A Message-ID, an inbox id (a Google message id in hex, as the Gmail connector also reports), or a UID"),
    out: Path = typer.Option(Path("inbox"), help="Folder for the message text and its attachments"),
    include_inline: bool = typer.Option(False),
    folder: Optional[str] = typer.Option(None, "--folder", help="Folder to look in (default: the whole mailbox for a Message-ID, INBOX for a UID)"),
) -> None:
    """Download one message: its text as message.txt and its attachments, into <out>/<id>/. Prints what was saved as JSON."""
    try:
        msg = MailClient().fetch(identifier, folder)
    except (RuntimeError, LookupError, OSError) as exc:
        _fail(exc)
    dest = out / safe_filename(identifier.strip("<>"), "message")
    saved = save_attachments(msg, dest, include_inline)
    info = summarise(msg)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "message.txt").write_text(f"From: {info['from']}\nTo: {', '.join(info['to'])}\nCc: {', '.join(info['cc'])}\nDate: {msg.get('Date')}\nSubject: {info['subject']}\nMessage-ID: {info['message_id']}\n\n{body_text(msg)}", encoding="utf-8")
    result = {
        "id": identifier,
        "gmail_id": identifier if re.fullmatch(r"[0-9a-fA-F]{11,20}", identifier) else None,
        "message_id": info["message_id"],
        "in_reply_to": info["in_reply_to"],
        "references": info["references"],
        "subject": info["subject"],
        "from": info["from"],
        "to": info["to"],
        "cc": info["cc"],
        "date": info["date"],
        "automatic": info["automatic"],
        "attachments": [str(p) for p in saved],
        "body": str(dest / "message.txt"),
    }
    for p in saved:
        if p.suffix.lower() == ".ics":
            result.setdefault("invites", []).append(parse_ics(p.read_text(encoding="utf-8", errors="ignore")))
    typer.echo(json.dumps(result, ensure_ascii=False, indent=2, default=str))


@app.command("parse-ics")
def parse_ics_cmd(path: Path) -> None:
    """Extract start, end, location, attendees and the meeting link from an .ics file."""
    typer.echo(json.dumps(parse_ics(path.read_text(encoding="utf-8", errors="ignore")), indent=2, default=str))


@app.command()
def send(
    to: list[str] = typer.Option(..., "--to"),
    subject: str = typer.Option(..., "--subject"),
    body_file: Path = typer.Option(..., "--body-file"),
    attach: list[Path] = typer.Option([], "--attach"),
    cc: list[str] = typer.Option([], "--cc"),
    in_reply_to: Optional[str] = typer.Option(None),
    bcc: list[str] = typer.Option([], "--bcc"),
    plain: bool = typer.Option(False, "--plain", help="Plain text only, even for an Arabic body"),
) -> None:
    """Send exactly this email over SMTP, with no engagement checks and no record. For engagement email use
    `horus send COM-…`: it applies the autonomy level and the safeguards, blind-copies the operator and records the result."""
    try:
        message_id = MailClient().send(to, subject, body_file.read_text(encoding="utf-8"), cc=cc, attachments=attach, in_reply_to=in_reply_to, bcc=bcc, html=False if plain else None)
    except (RuntimeError, ValueError, OSError) as exc:
        _fail(exc)
    typer.echo(json.dumps({"sent": True, "message_id": message_id, "to": to, "attachments": [str(a) for a in attach]}))


if __name__ == "__main__":
    app()
