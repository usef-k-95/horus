"""Command line for scheduling: `python -m horus_calendar …` (console script: `horus-calendar`).

  check    what is configured, what is missing, and a harmless read-only test of the credentials
  slots    free times on the Horus calendar inside working hours
  create   create the meeting (Google Meet or Zoom) and send the invitations
  update   move the meeting, or change its invitation or guest list; guests are told
  cancel   cancel the meeting; guests are told
  status   who has accepted
  login    the one-time Google sign-in (used by ~/Horus/configure-calendar)

`create`, `update` and `cancel` always print one JSON object. The other commands print plain text, or JSON
with --json. Exit codes: 0 done, 1 could not be done, 3 stopped for the Supervisor (approval or pause)."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Callable, Optional

import typer

from . import checks, oauth_login
from .config import CalendarSettings, write_private_text
from .errors import ApprovalRequired, CalendarError
from .google import read_oauth_client_file, read_service_account_file
from .net import Http
from .service import Scheduler

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Horus creates its meetings itself (Google Meet, Zoom) and sends the invitations.")

WORKSPACE = typer.Option(None, "--workspace", "-w", help="Engagement folder (default: $HORUS_WORKSPACE, else the current folder)")
MEETING = typer.Option(..., "--meeting", "-m", help="Meeting id, for example MTG-001")
JSON = typer.Option(False, "--json", help="Print one JSON object and nothing else")


def _print_json(data: Any) -> None:
    typer.echo(json.dumps(data, default=str, ensure_ascii=False, indent=2))


def _fail(exc: CalendarError, as_json: bool) -> "typer.Exit":
    if as_json:
        _print_json({"ok": False, "error": exc.as_dict()})
    typer.echo(f"\n  ✗ {exc.message}", err=True)
    if exc.hint:
        typer.echo(f"    What to do: {exc.hint}\n", err=True)
    return typer.Exit(3 if isinstance(exc, ApprovalRequired) else 1)


def _workspace(workspace: Optional[Path]) -> Path:
    folder = Path(workspace or os.environ.get("HORUS_WORKSPACE") or Path.cwd()).expanduser()
    if not (folder / ".horus").is_dir():
        raise CalendarError(
            f"{folder} is not an engagement folder (it has no .horus folder).",
            hint="Pass --workspace with the path of the engagement folder, for example the folder under ~/Horus/engagements.",
            code="not_an_engagement",
        )
    return folder


def _run(as_json: bool, work: Callable[[], dict], human: Optional[Callable[[dict], str]] = None) -> None:
    try:
        result = work()
    except CalendarError as exc:
        raise _fail(exc, as_json)
    except Exception as exc:  # rules of the engagement state (pause, write scope) and anything unforeseen: still plain words
        name = type(exc).__name__
        if name in ("RuleViolation", "StoreError", "NotFound", "ValidationError"):
            raise _fail(CalendarError(f"The engagement state refused: {exc}", code="state"), as_json)
        raise
    if as_json or human is None:
        _print_json(result)
    else:
        typer.echo(human(result))
    for warning in result.get("warnings") or []:
        typer.echo(f"  ! {warning}", err=True)


# ---- check, login, credential files ------------------------------------------------------------------
@app.command()
def check(offline: bool = typer.Option(False, "--offline", help="Only look at what is configured; make no call to Google or Zoom"), as_json: bool = JSON) -> None:
    """Say what is configured and what is missing; test the credentials with harmless read-only calls."""
    settings = CalendarSettings.load()
    report = checks.run_check(settings, Http(), live=not offline)
    if as_json:
        _print_json(report)
    else:
        typer.echo(checks.render(report))
    raise typer.Exit(0 if report["ok"] else 1)


@app.command()
def login(timeout: int = typer.Option(300, help="Seconds to wait for the sign-in in the browser"), no_browser: bool = typer.Option(False, "--no-browser", help="Print the address instead of opening the browser"), as_json: bool = JSON) -> None:
    """The one-time Google sign-in: opens the browser, you sign in as the Horus mailbox user and allow access."""
    settings = CalendarSettings.load()

    def work() -> dict:
        return oauth_login.run_login(settings, Http(), timeout=float(timeout), use_browser=not no_browser, say=lambda text: typer.echo(text, err=as_json))

    def human(result: dict) -> str:
        return f"  ✓ Google sign-in saved for {result.get('account') or 'the account you chose'} (file: {result['token_file']}, readable only by you)."

    _run(as_json, work, human)


@app.command("install-file")
def install_file(kind: str = typer.Argument(..., help="oauth-client or service-account"), path: Path = typer.Argument(..., help="The file downloaded from Google")) -> None:
    """Check a credential file downloaded from Google and store it in ~/.horus (readable only by you). Used by ~/Horus/configure-calendar."""
    settings = CalendarSettings.load()
    try:
        source = Path(str(path).strip()).expanduser()
        if not source.is_file():
            raise CalendarError(f"There is no file at {source}.", hint="Drag the downloaded file into the Terminal window to get its exact path, then press Enter.", code="file")
        if kind == "oauth-client":
            read_oauth_client_file(source)
            target = settings.google_oauth_client_file
        elif kind == "service-account":
            read_service_account_file(source)
            target = settings.google_sa_file
        else:
            raise CalendarError(f"'{kind}' is not a kind of file this command knows.", hint="Use oauth-client or service-account.", code="file")
        if source.resolve() != target.resolve():
            write_private_text(target, source.read_text(encoding="utf-8"))
        else:
            os.chmod(target, 0o600)
    except CalendarError as exc:
        raise _fail(exc, False)
    typer.echo(f"  ✓ Stored as {target} (readable only by you). The copy in your Downloads folder can be deleted.")


# ---- the scheduling commands ---------------------------------------------------------------------------
@app.command()
def slots(
    workspace: Optional[Path] = WORKSPACE,
    meeting: Optional[str] = typer.Option(None, "--meeting", "-m", help="Meeting id; its planned length is used"),
    duration: Optional[int] = typer.Option(None, "--duration", help="Length in minutes"),
    days: int = typer.Option(10, "--days", help="How many days ahead to look"),
    start_from: Optional[str] = typer.Option(None, "--from", help="First day to consider, for example 2026-12-20"),
    count: int = typer.Option(3, "--count", help="How many times to propose"),
    hours: Optional[str] = typer.Option(None, "--hours", help="Working hours, default 09:00-17:00"),
    weekdays: Optional[str] = typer.Option(None, "--weekdays", help="Working days, default sun,mon,tue,wed,thu"),
    timezone: Optional[str] = typer.Option(None, "--timezone", help="Time zone, default Africa/Cairo"),
    exclude: list[str] = typer.Option([], "--exclude", help="A date to skip (a public holiday), for example 2027-01-07; repeat for more"),
    notice: int = typer.Option(24, "--notice", help="Earliest proposal, in hours from now"),
    save: bool = typer.Option(False, "--save", help="Record the proposals on the meeting"),
    as_json: bool = JSON,
) -> None:
    """Propose free times on the Horus calendar inside working hours (Sunday to Thursday, 09:00 to 17:00, Cairo, unless told otherwise)."""

    def human(result: dict) -> str:
        lines = [f"Free times ({result['duration_min']} minutes, {result['timezone']}):"]
        lines += [f"  {index}. {slot['text']}    [{slot['start']}]" for index, slot in enumerate(result["slots"], start=1)] or ["  none found"]
        return "\n".join(lines)

    _run(as_json, lambda: Scheduler(_workspace(workspace)).slots(meeting, duration_min=duration, days=days, start_from=start_from, count=count, hours=hours, weekdays=weekdays, timezone_name=timezone, exclude_dates=exclude, min_notice_hours=notice, save=save), human)


@app.command()
def create(
    workspace: Optional[Path] = WORKSPACE,
    meeting: str = MEETING,
    platform: Optional[str] = typer.Option(None, "--platform", help="meet or zoom (default: the meeting record, else Google Meet)"),
    start: Optional[str] = typer.Option(None, "--start", help="Date and time, for example \"2026-12-20 10:00\" (Cairo time unless --timezone or an offset is given)"),
    duration: Optional[int] = typer.Option(None, "--duration", help="Length in minutes"),
    timezone: Optional[str] = typer.Option(None, "--timezone", help="Time zone, default Africa/Cairo"),
    title: Optional[str] = typer.Option(None, "--title", help="The title guests see, in the engagement's language"),
    message: Optional[str] = typer.Option(None, "--message", help="One short paragraph for the guests: what the meeting is for"),
    agenda: Optional[list[str]] = typer.Option(None, "--agenda", help="One agenda item; repeat for more"),
    language: Optional[str] = typer.Option(None, "--language", help="ar or en (default: the engagement's language)"),
    signature: Optional[str] = typer.Option(None, "--signature", help="The name under the closing line (default: Horus)"),
    access: Optional[str] = typer.Option(None, "--access", help="Google Meet room access: open (default), trusted or restricted"),
    allow_missing_email: bool = typer.Option(False, "--allow-missing-email", help="Invite the others when a participant has no email address"),
    replace_existing: bool = typer.Option(False, "--replace-existing", help="Create a Horus meeting although the record already carries someone else's link"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show what would be created and sent; create and send nothing"),
    as_json: bool = JSON,
) -> None:
    """Create the meeting and send the invitations. Prints JSON with join_url, event_id, platform and invites_sent."""
    _run(True, lambda: Scheduler(_workspace(workspace)).schedule(
        meeting, platform=platform, start=start, duration_min=duration, timezone_name=timezone, title=title, message=message, agenda=agenda or None, language=language,
        signature=signature, access_type=access, allow_missing_email=allow_missing_email, replace_existing=replace_existing, dry_run=dry_run,
    ))


@app.command()
def update(
    workspace: Optional[Path] = WORKSPACE,
    meeting: str = MEETING,
    start: Optional[str] = typer.Option(None, "--start", help="New date and time, for example \"2026-12-21 11:00\""),
    duration: Optional[int] = typer.Option(None, "--duration", help="New length in minutes"),
    timezone: Optional[str] = typer.Option(None, "--timezone", help="Time zone, default the one used at creation"),
    title: Optional[str] = typer.Option(None, "--title", help="New title"),
    message: Optional[str] = typer.Option(None, "--message", help="New paragraph for the guests"),
    agenda: Optional[list[str]] = typer.Option(None, "--agenda", help="New agenda item; repeat for more"),
    signature: Optional[str] = typer.Option(None, "--signature", help="The name under the closing line"),
    reason: Optional[str] = typer.Option(None, "--reason", help="One sentence for the guests on why the time changed, in the invitation's language"),
    allow_missing_email: bool = typer.Option(False, "--allow-missing-email", help="Go ahead when a participant has no email address"),
    as_json: bool = JSON,
) -> None:
    """Move the meeting, or change its invitation; the guest list follows the meeting record. Guests are told."""
    _run(True, lambda: Scheduler(_workspace(workspace)).update(
        meeting, start=start, duration_min=duration, timezone_name=timezone, title=title, message=message, agenda=agenda or None, signature=signature, reason=reason, allow_missing_email=allow_missing_email,
    ))


@app.command()
def cancel(
    workspace: Optional[Path] = WORKSPACE,
    meeting: str = MEETING,
    reason: Optional[str] = typer.Option(None, "--reason", help="One sentence for the guests, in the invitation's language"),
    as_json: bool = JSON,
) -> None:
    """Cancel the meeting Horus created. Guests are told."""
    _run(True, lambda: Scheduler(_workspace(workspace)).cancel(meeting, reason=reason))


@app.command()
def status(
    workspace: Optional[Path] = WORKSPACE,
    meeting: str = MEETING,
    reply: Optional[Path] = typer.Option(None, "--reply", help="For email invitations: the .ics file attached to a guest's answer"),
    as_json: bool = JSON,
) -> None:
    """Show who has accepted, declined or not answered."""

    def work() -> dict:
        text = None
        if reply is not None:
            try:
                text = Path(reply).expanduser().read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                raise CalendarError(f"The file {reply} could not be read ({type(exc).__name__}).", code="file") from exc
        return Scheduler(_workspace(workspace)).status(meeting, reply_ics=text)

    def human(result: dict) -> str:
        if not result.get("scheduled_by_horus"):
            return f"{result['meeting']}: {result.get('note')}"
        words = {"accepted": "accepted", "declined": "declined", "tentative": "maybe", "needsAction": "no answer yet"}
        lines = [f"{result['meeting']} on {result['platform']}: {result['start']} ({result['timezone']})", f"  Link: {result['join_url']}"]
        lines += [f"  {words.get(a['response'], a['response']):14} {a.get('name') or ''} <{a['email']}>" for a in result["attendees"]]
        lines.append("  Confirmed: yes" if result["confirmed"] else "  Confirmed: not yet")
        return "\n".join(lines)

    _run(as_json, work, human)


if __name__ == "__main__":  # pragma: no cover
    app()
