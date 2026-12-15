"""`horus-intake`: the watcher that turns website requests into engagements, and the autopilot that keeps them moving.
Run through ~/Horus/intake and ~/Horus/autopilot."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import typer

from . import autopilot, frontdesk, reader, runner
from .client import IntakeSettings, SiteClient
from .engage import log, note_pull, notify_mac, pull

app = typer.Typer(help="Horus intake: pull requests from the website, open engagements, acknowledge them; and the autopilot that keeps engagements moving.", no_args_is_help=True)
ap = typer.Typer(help="The autopilot: wakes Horus on the engagements that are switched on.", no_args_is_help=True)
app.add_typer(ap, name="autopilot")


def _settings_and_client() -> tuple[IntakeSettings, SiteClient]:
    settings = IntakeSettings.load()
    missing = settings.missing()
    if missing:
        typer.echo("intake is not configured yet: " + "; ".join(missing))
        raise typer.Exit(code=2)
    return settings, SiteClient(settings.site_url, settings.token)


@app.command()
def check() -> None:
    """What is ready: site, token, claude sign-in, mail, settings."""
    settings = IntakeSettings.load()
    problems = 0
    typer.echo(f"site: {settings.site_url or '(not set yet: run ~/Horus/deploy-site)'}")
    if settings.site_url:
        try:
            h = SiteClient(settings.site_url, settings.token).health()
            typer.echo(f"  reachable, version {h.get('version')}, request store {'on' if h.get('storage') else 'OFF'}, email notifications {'on' if h.get('notifications') else 'off'}")
        except Exception as exc:  # noqa: BLE001
            typer.echo(f"  not reachable: {exc}")
            problems += 1
        if settings.token:
            try:
                n = len(SiteClient(settings.site_url, settings.token).pending())
                typer.echo(f"  intake token accepted; {n} request(s) waiting")
            except Exception as exc:  # noqa: BLE001
                typer.echo(f"  intake token rejected or API unavailable: {exc}")
                problems += 1
    else:
        problems += 1
    typer.echo(f"token: {'set' if settings.token else 'missing (run ~/Horus/configure-site)'}")
    typer.echo(f"claude: {settings.claude_bin or 'NOT FOUND (install the Claude app, or set HORUS_CLAUDE_BIN)'}")
    if settings.claude_bin:
        try:
            probe = runner.claude_signed_in(settings.claude_bin)
            typer.echo(f"  {'signed in' if probe.get('ok') else 'NOT signed in: run ~/Horus/intake login'}" + (f" ({probe.get('method')})" if probe.get("method") else ""))
            problems += 0 if probe.get("ok") else 1
        except Exception as exc:  # noqa: BLE001
            typer.echo(f"  sign-in unknown: {exc}")
    from horus_mail import MailSettings

    mail = MailSettings.load()
    typer.echo(f"acknowledgement emails: {'on' if settings.auto_ack else 'off'}; mail {'configured' if not mail.missing() else 'NOT configured (' + ', '.join(mail.missing()) + ')'}" + (f"; written from {mail.from_address or mail.user}" if mail.user else ""))
    typer.echo(f"automatic kick-off: {'on' if settings.autostart else 'off'} (max {settings.max_turns} turns); autopilot: {'paused' if autopilot.load_global().get('paused') else 'running'}")
    typer.echo(f"engagements folder: {settings.engagements_dir}")
    raise typer.Exit(code=1 if problems else 0)


@app.command()
def pending() -> None:
    """Requests waiting at the site."""
    _, client = _settings_and_client()
    rows = client.pending()
    if not rows:
        typer.echo("no requests waiting")
        return
    for r in rows:
        typer.echo(f"{r['id']}  {r.get('received_at', '')[:16]}  {r.get('kind', ''):<10} {r.get('organisation', '')[:40]:<40} {r.get('name', '')[:30]}  {'+file' if r.get('attachment') else ''}")


@app.command("pull")
def pull_cmd(no_kickoff: bool = typer.Option(False, "--no-kickoff", help="Create the engagement without starting Horus"), no_ack: bool = typer.Option(False, "--no-ack", help="Do not email the requester"), quiet: bool = typer.Option(False, "--quiet", help="Print nothing when there is nothing to do")) -> None:
    """One pass: take every new request, open its engagement, acknowledge, kick off."""
    settings, client = _settings_and_client()
    try:
        results = pull(client, settings, do_ack=not no_ack, do_kickoff=not no_kickoff)
    except Exception as exc:  # noqa: BLE001
        if note_pull(str(exc)[:200]):
            log(f"pull failed: {exc}")
        typer.echo(f"pull failed: {exc}")
        raise typer.Exit(code=1)
    if note_pull(None):
        log("the site can be read again")
    new = [r for r in results if "code" in r and not r.get("skipped")]
    if not results and quiet:
        return
    if not results:
        typer.echo("no new requests")
        return
    for r in results:
        if r.get("error"):
            typer.echo(f"{r.get('id')}: failed: {r['error']}")
        elif r.get("skipped"):
            typer.echo(f"{r['id']}: {r['skipped']} ({r.get('code')})")
        else:
            typer.echo(f"{r['id']}: engagement {r['code']} at {r['folder']}" + ("; acknowledged" if r.get("acknowledged") else "") + ("; autopilot on, kick-off at the next pass" if r.get("autopilot") else ""))
    if new:
        typer.echo(f"{len(new)} engagement(s) opened")


@app.command("kickoff")
def kickoff_cmd(code: str = typer.Argument(..., help="Engagement code under the engagements folder")) -> None:
    """Switch the autopilot on for an engagement opened from the website and have it start the kick-off at the next pass."""
    settings = IntakeSettings.load()
    try:
        folder = autopilot.find_engagement(settings.engagements_dir, code)
    except autopilot.NotFound as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=2)
    if not (folder / "inbox" / "request.json").exists():
        typer.echo(f"{folder.name} was not opened from a website request, so there is no kick-off to start. Use: ~/Horus/autopilot on")
        raise typer.Exit(code=2)
    autopilot.enable(folder, by="operator")
    with autopilot.state_txn(folder) as state:
        state["pending"]["kickoff"] = True
    typer.echo(f"The autopilot is on for {folder.name} and its kick-off starts at the next pass (within two minutes). Watch it with: ~/Horus/autopilot status")


@app.command("test-submit")
def test_submit(to: Optional[str] = typer.Option(None, "--to", help="Email the acknowledgement goes to (default: your own address)"), demo: bool = typer.Option(False, "--demo", help="Send a demo request instead of a scope of work")) -> None:
    """Send a fictional request to your own site, exactly as a client would; then `pull` processes it."""
    settings, client = _settings_and_client()
    email = to or settings.notify_email or settings.mail_user
    if not email:
        typer.echo("give --to EMAIL")
        raise typer.Exit(code=2)
    scope = (
        "Terms of reference: a national strategy for SME e-invoicing adoption.\n\n"
        "The Ministry of Finance seeks advice on how to bring 1.2 million small and medium enterprises onto the national e-invoicing "
        "system within three years without harming their liquidity. The engagement should assess adoption barriers, consult the chambers "
        "of commerce, the tax authority and software vendors, appraise phased mandate options against incentives and support schemes, and "
        "recommend a path with an implementation plan and a communication plan. Deliverables: a decision memo, an executive deck and an options appraisal."
    )
    fields = {"name": "Horus test, Supervisor", "email": email, "organisation": "Horus test", "country": "Egypt", "scope_text": scope, "page": f"{settings.site_url}/"}
    if demo:
        fields["preferred_week"] = "the week after next"
    result = client.submit("demo" if demo else "engagement", fields, file=("test-scope-of-work.md", scope.encode("utf-8"), "text/markdown"))
    if not result.get("ok"):
        typer.echo(f"the site refused the test request (HTTP {result.get('http_status')}): {result.get('error')}")
        raise typer.Exit(code=1)
    typer.echo(f"test request {result.get('id')} received by {settings.site_url}; now run: ~/Horus/intake pull")


# ---- the autopilot ----------------------------------------------------------------------------------------
def _folder(settings: IntakeSettings, code: Optional[str], action: str) -> Path:
    """The engagement the operator means; asks (with the list) when no code was given, so nothing is run on a placeholder."""
    folders = reader.list_engagements(settings.engagements_dir)
    if not code:
        if not folders:
            typer.echo("There are no engagements yet.")
            raise typer.Exit(code=1)
        if not sys.stdin.isatty():
            typer.echo(f"Which engagement? Give its code, for example: {folders[0].name}")
            raise typer.Exit(code=2)
        typer.echo("Engagements:")
        for i, f in enumerate(folders, 1):
            typer.echo(f"  {i}. {f.name}" + ("   (autopilot on)" if autopilot.is_enabled(f) else ""))
        code = typer.prompt(f"Which engagement do you want to {action}? Type its number or its code")
        if code.strip().isdigit() and 1 <= int(code) <= len(folders):
            return folders[int(code) - 1]
    if code.strip().lower() in (frontdesk.CODE.lower(), "frontdesk", "front-desk"):
        desk = frontdesk.folder_for(settings)
        if not frontdesk.exists(desk):
            typer.echo(f"The front desk has not been opened yet: it opens itself at {desk} when the first email for it arrives.")
            raise typer.Exit(code=2)
        return desk
    try:
        return autopilot.find_engagement(settings.engagements_dir, code)
    except autopilot.NotFound as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=2)


@ap.command("tick")
def ap_tick(quiet: bool = typer.Option(False, "--quiet", help="Print nothing unless a run was started"), heartbeat: bool = typer.Option(True, "--heartbeat/--no-heartbeat", hidden=True)) -> None:
    """One pass over the engagements that are switched on (the watcher does this every two minutes)."""
    settings = IntakeSettings.load()
    try:
        report = autopilot.tick(settings, heartbeat=heartbeat)
    except Exception as exc:  # noqa: BLE001
        autopilot.log(f"the pass failed: {type(exc).__name__}: {exc}")
        typer.echo(f"the autopilot pass failed: {exc}")
        raise typer.Exit(code=1)
    for started in report["started"]:
        typer.echo(f"{started['code']}: started a run ({started['reason']})")
    for note in report["notes"]:
        if not quiet:
            typer.echo(note)
    if not quiet and not report["started"] and not report["notes"]:
        typer.echo("nothing to start")


@ap.command("status")
def ap_status(code: Optional[str] = typer.Argument(None, help="One engagement (code or its start)")) -> None:
    """What each engagement is doing or waiting for, and why it is not moving."""
    settings = IntakeSettings.load()
    typer.echo(autopilot.render_status(settings, code=code), nl=False)


@ap.command("on")
def ap_on(code: Optional[str] = typer.Argument(None)) -> None:
    """Let Horus work on this engagement without being opened. Asks which one when no code is given."""
    settings = IntakeSettings.load()
    folder = _folder(settings, code, "switch on")
    autopilot.enable(folder, by="operator")
    typer.echo(f"The autopilot is on for {folder.name}. Horus will take up new email, meetings and unfinished work on it.")
    typer.echo("Quiet hours, daily limits and the rest can be set with: ~/Horus/autopilot budget")
    if not autopilot.watcher(autopilot._now())["running"]:
        typer.echo("The watcher is not running, so nothing starts by itself yet. Turn it on with: ~/Horus/intake on")


@ap.command("off")
def ap_off(code: Optional[str] = typer.Argument(None)) -> None:
    """Stop Horus working on this engagement by itself."""
    settings = IntakeSettings.load()
    folder = _folder(settings, code, "switch off")
    autopilot.disable(folder, by="operator")
    typer.echo(f"The autopilot is off for {folder.name}." + (" A run is in progress; it ends by itself, or stop it with: ~/Horus/autopilot stop" if autopilot.is_running(folder) else ""))


@ap.command("stop")
def ap_stop(code: Optional[str] = typer.Argument(None)) -> None:
    """Ask the run that is working on this engagement now to stop."""
    settings = IntakeSettings.load()
    folder = _folder(settings, code, "stop")
    if autopilot.request_stop(folder):
        typer.echo(f"Asked the run on {folder.name} to stop; it ends within a few seconds. The engagement stays held until you turn it on again.")
    else:
        typer.echo(f"Nothing is running on {folder.name}.")


@ap.command("pause")
def ap_pause() -> None:
    """Stop every engagement from being started until `resume`. Runs already going finish."""
    autopilot.pause()
    typer.echo("The autopilot is paused: no engagement is started until you run ~/Horus/autopilot resume")


@ap.command("resume")
def ap_resume() -> None:
    """Lift the pause and any hold (a missing sign-in, a usage limit) so the next pass looks again."""
    autopilot.resume()
    typer.echo("The autopilot is running again; the next pass looks at every engagement that is on.")


@ap.command("run")
def ap_run(code: Optional[str] = typer.Argument(None), foreground: bool = typer.Option(False, "--foreground", help="Wait for the run to end")) -> None:
    """One pass now on one engagement that is switched on: starts a run if there is a reason to."""
    settings = IntakeSettings.load()
    folder = _folder(settings, code, "run now")
    if not autopilot.is_enabled(folder):
        typer.echo(f"The autopilot is off for {folder.name}, so it will not be touched. Turn it on first: ~/Horus/autopilot on {folder.name}")
        raise typer.Exit(code=1)
    report = autopilot.tick(settings, only=folder, force=True, detach=not foreground)
    decision = report.get("decision")
    if report["started"]:
        s = report["started"][0]
        typer.echo(f"Started a run on {folder.name}: {decision.headline if decision else s['reason']}")
        typer.echo(f"Follow it with: ~/Horus/autopilot log {folder.name}")
    else:
        typer.echo(f"No run started on {folder.name}." + (f" {decision.headline}" if decision else ""))
        for note in report["notes"]:
            typer.echo("  " + note)


@ap.command("log")
def ap_log(code: Optional[str] = typer.Argument(None), count: int = typer.Option(12, "--count", "-n")) -> None:
    """What the autopilot did on this engagement, run by run."""
    settings = IntakeSettings.load()
    folder = _folder(settings, code, "see the log of")
    typer.echo(autopilot.render_log(folder, count), nl=False)


@ap.command("budget")
def ap_budget(
    code: Optional[str] = typer.Argument(None, help="An engagement; leave out to set the default for all"),
    max_runs_per_day: Optional[str] = typer.Option(None, "--max-runs-per-day"),
    max_continue_per_day: Optional[str] = typer.Option(None, "--max-continue-per-day"),
    max_turns: Optional[str] = typer.Option(None, "--max-turns"),
    continue_gap_minutes: Optional[str] = typer.Option(None, "--continue-gap-minutes"),
    quiet_hours: Optional[str] = typer.Option(None, "--quiet-hours"),
) -> None:
    """Show and change what the autopilot may spend. Without options it asks for each value (Enter keeps the current one)."""
    settings = IntakeSettings.load()
    g = autopilot.load_global()
    folder = None
    if code:
        folder = _folder(settings, code, "set the budget of")
    elif sys.stdin.isatty():
        answer = typer.prompt("Engagement code to set a budget for, or press Enter for the default of all engagements", default="", show_default=False)
        folder = _folder(settings, answer, "set the budget of") if answer.strip() else None
    current = autopilot.budget_for(folder, g) if folder else {**autopilot.DEFAULTS, **(g.get("defaults") or {})}
    given = {"max_runs_per_day": max_runs_per_day, "max_continue_per_day": max_continue_per_day, "max_turns": max_turns, "continue_gap_minutes": continue_gap_minutes, "quiet_hours": quiet_hours}
    changes = {k: v for k, v in given.items() if v is not None}
    if not changes and sys.stdin.isatty():
        for name, help_text in autopilot.BUDGET_HELP.items():
            while True:
                value = typer.prompt(f"{help_text}", default=str(current.get(name)))
                try:
                    autopilot.check_budget_value(name, value)
                    break
                except ValueError as exc:
                    typer.echo(f"  {exc}")
            if str(value) != str(current.get(name)):
                changes[name] = value
    if changes:
        try:
            saved = autopilot.set_budget(folder, changes)
        except ValueError as exc:
            typer.echo(str(exc))
            raise typer.Exit(code=2)
        typer.echo("Saved: " + ", ".join(f"{k} = {v}" for k, v in saved.items()))
    else:
        typer.echo(("Budget for " + folder.name if folder else "Default budget for every engagement") + ":")
        for name, help_text in autopilot.BUDGET_HELP.items():
            typer.echo(f"  {current.get(name)!s:<12} {help_text}")
        typer.echo(f"Across all engagements: {autopilot.limits(g)['max_runs_per_day']} runs a day, {autopilot.limits(g)['max_concurrent']} at the same moment.")


@ap.command("mail")
def ap_mail() -> None:
    """Emails the autopilot could not give to an engagement and left for you."""
    left = autopilot.unmatched(30)
    if not left:
        typer.echo("No emails were left for you in the last 30 days.")
        return
    for e in left:
        typer.echo(f"{str(e.get('date') or e.get('seen_at'))[:16]}  {str(e.get('from'))[:40]}  \"{str(e.get('subject'))[:60]}\": {e.get('why')}")


@ap.command("exec", hidden=True)
def ap_exec(spec: Path, lock_fd: int = typer.Option(-1, "--lock-fd")) -> None:
    """Internal: the supervisor of one run, started detached by the autopilot."""
    autopilot.exec_run(spec, detached=True)


if __name__ == "__main__":
    app()
