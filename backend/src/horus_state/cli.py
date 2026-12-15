"""`horus`: the console for the engagement state. The Supervisor uses it to see, approve, pause and change settings;
Horus uses it to send email (`horus send COM-…`) and to write checkpoints.

Who is acting: `--actor`, else the HORUS_ACTOR environment variable (Horus sessions set it to `principal`), else
`supervisor:<user>` for a person at a terminal."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Optional

import typer

from .models import COLLECTIONS, model_for
from .service import Service
from .views import VIEWS, MissingParam, render

app = typer.Typer(help="Horus engagement state: Supervisor console, views, validation, maintenance.", no_args_is_help=True)


@app.callback()
def _main(workspace: Optional[Path] = typer.Option(None, "--workspace", "-w", help="Engagement folder (default: current directory or $HORUS_WORKSPACE)")) -> None:
    """Horus engagement state console."""
    if workspace is not None:
        os.environ["HORUS_WORKSPACE"] = str(Path(workspace).resolve())
meet_app = typer.Typer(help="Live-meeting controls (forwarded to the horus-meet runtime's control channel).")
settings_app = typer.Typer(help="Engagement settings.")
schema_app = typer.Typer(help="Schema utilities.")
app.add_typer(meet_app, name="meet")
app.add_typer(settings_app, name="settings")
app.add_typer(schema_app, name="schema")

WORKSPACE_OPT = typer.Option(None, "--workspace", "-w", help="Engagement folder (default: current directory or $HORUS_WORKSPACE)")
ACTOR_OPT = typer.Option(None, "--actor", help="Actor id (default: $HORUS_ACTOR, else supervisor:<user>)")


def default_actor() -> str:
    return (os.environ.get("HORUS_ACTOR") or "").strip() or f"supervisor:{os.environ.get('USER', 'supervisor')}"


def _svc(workspace: Optional[Path], actor: Optional[str] = None) -> Service:
    ws = workspace or Path(os.environ.get("HORUS_WORKSPACE") or os.getcwd())
    return Service(ws, actor=actor or default_actor())


def _fail(exc: Exception) -> None:
    """Say what went wrong in one line (no traceback) and stop with exit code 1."""
    name = "" if type(exc).__name__ in ("RuleViolation", "SendError", "ValueError", "NotFound", "ValidationError") else f"{type(exc).__name__}: "
    typer.echo(f"error: {name}{exc}", err=True)
    raise typer.Exit(code=1)


def _echo_json(data) -> None:
    typer.echo(json.dumps(data, default=str, ensure_ascii=False, indent=2))


@app.command()
def init(
    code: str = typer.Argument(..., help="Engagement code, for example EGY-2026-003-sme-digital"),
    name: str = typer.Option(..., help="Engagement name"),
    entity: str = typer.Option(..., help="Client entity"),
    country: str = typer.Option(..., help="ISO country code"),
    pathway: Optional[str] = typer.Option(None, help="Primary pathway if already known"),
    supervisor: list[str] = typer.Option([], help="Supervisor names"),
    language: str = typer.Option("ar", "--language", help="Language of everything that reaches people: ar (Arabic, the default) or en"),
    spoken_variety: Optional[str] = typer.Option(None, "--spoken-variety", help="Spoken variety (default: ar-EG for Arabic, en for English)"),
    numerals: Optional[str] = typer.Option(None, "--numerals", help="latn (0-9, the default) or arab (Eastern Arabic digits)"),
    currency: Optional[str] = typer.Option(None, "--currency", help="ISO 4217 code of the engagement's money figures, for example EGP (default USD: no table of countries' currencies exists yet)"),
    workspace: Optional[Path] = WORKSPACE_OPT,
) -> None:
    """Create a new engagement in the folder. New engagements work in Arabic unless --language en is given."""
    if language not in ("ar", "en"):
        typer.echo("--language is ar or en", err=True)
        raise typer.Exit(code=2)
    if currency is not None and not (len(currency.strip()) == 3 and currency.strip().isascii() and currency.strip().isalpha()):
        typer.echo("--currency is a three-letter ISO 4217 code, for example EGP or USD", err=True)
        raise typer.Exit(code=2)
    svc = _svc(workspace, actor="principal")
    try:
        eng = svc.init_engagement(code, name, {"entity": entity, "country": country}, pathway_primary=pathway, supervisors=supervisor or [os.environ.get("USER", "supervisor")], language=language, spoken_variety=spoken_variety, numerals=numerals, currency=(currency or "USD").strip().upper())
    except Exception as exc:
        _fail(exc)
    lang = (eng.get("settings") or {}).get("language") or {}
    autonomy = (eng.get("settings") or {}).get("autonomy") or {}
    typer.echo(f"initialised {eng['code']} at {svc.store.root}")
    typer.echo(f"language {lang.get('primary')} (spoken {lang.get('spoken_variety')}, numerals {lang.get('numerals')}) · autonomy profile {autonomy.get('profile')} · currency {eng.get('currency')}")


@app.command()
def status(format: str = typer.Option("brief", help="brief, context or full"), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    """Where the engagement stands."""
    typer.echo(render(_svc(workspace), "status", {"format": format}))


@app.command()
def view(name: str = typer.Argument(..., help=f"One of: {', '.join(sorted(VIEWS))}"), param: list[str] = typer.Option([], "--param", "-p", help="key=value view parameters"), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    """Render a view."""
    params = dict(p.split("=", 1) for p in param)
    try:
        text = render(_svc(workspace), name, params)
    except MissingParam as exc:
        typer.echo(f"horus view {name} needs -p {exc.param}=<id>, for example: horus view {name} -p {exc.param}={exc.example}", err=True)
        raise typer.Exit(code=2)
    except KeyError as exc:  # an unknown view: the message lists the views
        typer.echo(f"error: {exc.args[0]}", err=True)
        raise typer.Exit(code=2)
    typer.echo(text)


@app.command()
def validate(workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    """Run the validation rules."""
    issues = _svc(workspace).validate()
    for i in issues:
        typer.echo(f"[{i['severity']}] rule {i['rule']} {i['collection']}/{i['id']}: {i['message']}")
    typer.echo(f"{len(issues)} issue(s)")
    raise typer.Exit(code=1 if any(i["severity"] == "error" for i in issues) else 0)


@app.command()
def approvals(all_: bool = typer.Option(False, "--all", help="Every approval record, including the audit records of what Horus did without approval"), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    """Pending approvals (with --all: every approval and audit record)."""
    typer.echo(render(_svc(workspace), "approvals_queue", {"all": True} if all_ else {}))


@app.command()
def approve(approval_id: str, note: Optional[str] = typer.Option(None, "--note"), condition: list[str] = typer.Option([], "--condition"), workspace: Optional[Path] = WORKSPACE_OPT, actor: Optional[str] = ACTOR_OPT) -> None:
    """Approve a pending approval (or endorse an audit record). The Supervisor's decision."""
    try:
        _echo_json(_svc(workspace, actor).decide_approval(approval_id, "approved", note, condition))
    except Exception as exc:
        _fail(exc)


@app.command()
def reject(approval_id: str, note: str = typer.Option(..., "--note"), workspace: Optional[Path] = WORKSPACE_OPT, actor: Optional[str] = ACTOR_OPT) -> None:
    """Reject a pending approval with a reason (or object to an audit record: an email not yet sent is then held)."""
    try:
        _echo_json(_svc(workspace, actor).decide_approval(approval_id, "rejected", note))
    except Exception as exc:
        _fail(exc)


@app.command()
def send(
    communication_id: str = typer.Argument(..., help="The outbound communication to send, for example COM-004"),
    approve_: bool = typer.Option(False, "--approve", help="Supervisor: approve the pending approval, send the email and mark it sent"),
    note: Optional[str] = typer.Option(None, "--note", help="Note recorded with the approval"),
    reject_: bool = typer.Option(False, "--reject", help="Supervisor: turn the email down and return it to draft"),
    reason: Optional[str] = typer.Option(None, "--reason", help="Reason recorded with the rejection (required with --reject)"),
    send_only_: bool = typer.Option(False, "--send-only", help="Send an email whose approval was already approved (horus approve)"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show what would go out and why; send nothing"),
    as_json: bool = typer.Option(False, "--json", help="Print the result as JSON instead of the preview"),
    workspace: Optional[Path] = WORKSPACE_OPT,
    actor: Optional[str] = ACTOR_OPT,
) -> None:
    """Send an outbound email from the engagement state.

    Where the engagement's autonomy level for this kind of email is auto or notify, the email is sent at once: no
    approval step, an audit record in the state, a blind copy to the operator. Where the level is approve or human,
    nothing is sent without --approve (the Supervisor's decision); without flags the command then only shows the
    email. A refusal is an error that says what to fix."""
    from . import send as sending

    if sum([approve_, reject_, send_only_, dry_run]) > 1:
        typer.echo("choose one of --approve, --send-only, --reject or --dry-run", err=True)
        raise typer.Exit(code=2)
    if reject_ and not (reason or "").strip():
        typer.echo("--reject needs --reason TEXT", err=True)
        raise typer.Exit(code=2)
    svc = _svc(workspace, actor)

    def out(result: dict) -> None:
        typer.echo(json.dumps(result, default=str, ensure_ascii=False, indent=2))

    try:
        prepared = sending.prepare(svc, communication_id, operator_decides=approve_ or send_only_)
        if reject_:
            result = sending.reject(svc, prepared, reason or "")
            out(result) if as_json else typer.echo(f"rejected {result['approval']} as {svc.actor}; {result['id']} is back to {result['status']}")
            return
        direct = prepared.direct and not (approve_ or send_only_ or dry_run)
        if not as_json:
            typer.echo(sending.render_preview(prepared, sending.from_line()))
        if dry_run or not (approve_ or send_only_ or direct):
            if as_json:
                out({"sent": False, "id": prepared.id, "dry_run": True, "level": prepared.level, "action_class": prepared.action_class, "needs_approval": not prepared.direct, "problems": prepared.problems, "warnings": prepared.warnings, "to": prepared.to_addresses, "cc": prepared.cc_addresses, "subject": prepared.subject})
                return
            typer.echo("")
            if prepared.direct:
                typer.echo(f"Dry run: nothing sent. Send it with: horus send {communication_id}")
            else:
                typer.echo(f"Dry run: nothing sent. {prepared.action_class} is at level {prepared.level}: the Supervisor approves and sends with: horus send {communication_id} --approve [--note TEXT]. Turn it down with: --reject --reason TEXT")
            return
        if approve_:
            result = sending.approve_and_send(svc, prepared, note)
        elif send_only_:
            result = sending.send_only(svc, prepared)
        else:
            result = sending.send_direct(svc, prepared)
    except sending.SendError as exc:
        if as_json:
            out({"sent": False, "id": communication_id, "error": str(exc)})
            raise typer.Exit(code=1)
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=1)
    except Exception as exc:  # rule violations, store errors, SMTP failures: say what happened, no traceback
        if as_json:
            out({"sent": False, "id": communication_id, "error": f"{type(exc).__name__}: {exc}"})
            raise typer.Exit(code=1)
        typer.echo(f"error: {type(exc).__name__}: {exc}", err=True)
        raise typer.Exit(code=1)
    if as_json:
        out(result)
        return
    typer.echo("")
    if result.get("approval_status") == "not_required":
        typer.echo(f"no approval needed ({result['action_class']} is at level {result['level']}); audit record {result['approval']}")
    else:
        typer.echo(f"approved {result['approval']} as {svc.actor}" if result["approval_decided_now"] else f"approval {result['approval']} was already approved")
    typer.echo(f"sent {result['id']} to {', '.join(result['to'])}" + (f" (cc {', '.join(result['cc'])})" if result["cc"] else "") + f" · Message-ID {result['message_id']}")
    typer.echo("blind copy to the operator: " + ("yes" if result.get("bcc_operator") else "no (no operator address is set, or the operator is already a recipient)"))
    if result.get("released"):
        typer.echo("marked sent: " + ", ".join(result["released"]))
    for warning in result.get("warnings") or []:
        typer.echo(f"warning: {warning}")
    typer.echo(f"recorded: {result['id']} is now {result['status']}")


@app.command()
def gates(gate: Optional[str] = typer.Argument(None), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    """Gate checklists."""
    typer.echo(render(_svc(workspace), "gate_checklist", {"gate": gate} if gate else {}))


@app.command()
def events(follow: bool = typer.Option(False, "--follow", "-f"), last: int = typer.Option(20, help="Show the last N events first"), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    """Event stream (audit log)."""
    svc = _svc(workspace)
    seen = 0
    all_events = list(svc.store.iter_events())
    for ev in all_events[-last:]:
        typer.echo(f"{ev['ts'][:19]} {ev['actor']:<22} {ev['op']:<12} {ev.get('record_id') or '':<10} {ev['summary']}")
    seen = len(all_events)
    while follow:
        time.sleep(1.0)
        all_events = list(svc.store.iter_events())
        for ev in all_events[seen:]:
            typer.echo(f"{ev['ts'][:19]} {ev['actor']:<22} {ev['op']:<12} {ev.get('record_id') or '':<10} {ev['summary']}")
        seen = len(all_events)


@app.command()
def checkpoint(
    done: list[str] = typer.Option([], "--done"),
    decided: list[str] = typer.Option([], "--decided"),
    learned: list[str] = typer.Option([], "--learned"),
    next: list[str] = typer.Option([], "--next"),
    blocker: list[str] = typer.Option([], "--blocker"),
    wake_at: Optional[str] = typer.Option(None, "--wake-at", help="When to wake this engagement again: ISO 8601 with a UTC offset, for example 2026-12-14T09:00:00+02:00"),
    waiting_on: list[str] = typer.Option([], "--waiting-on", help="What the engagement is waiting for (a reply to COM-012, meeting MTG-003, a document); repeat the option for several"),
    workspace: Optional[Path] = WORKSPACE_OPT,
    actor: Optional[str] = ACTOR_OPT,
) -> None:
    """Write a checkpoint event: what was done, decided and learned, what comes next, what it waits on and when to wake."""
    try:
        _echo_json(_svc(workspace, actor).checkpoint(done, decided, learned, next, blocker, wake_at=wake_at, waiting_on=waiting_on))
    except Exception as exc:
        _fail(exc)


@app.command()
def export(include_profiles: bool = typer.Option(False), out: Optional[Path] = typer.Option(None), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    """Export the state as JSON."""
    data = _svc(workspace).export(include_profiles)
    if out:
        out.write_text(json.dumps(data, default=str, indent=2), encoding="utf-8")
        typer.echo(f"wrote {out}")
    else:
        _echo_json(data)


@app.command()
def reindex(workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    """Rebuild the derived index."""
    typer.echo(f"indexed {_svc(workspace).store.reindex()} records")


@app.command("get")
def get_record(collection: str, id: Optional[str] = typer.Argument(None), expand: bool = typer.Option(False), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    """Print a record."""
    _echo_json(_svc(workspace).get(collection, id, expand))


@app.command("list")
def list_records(collection: str, filter: Optional[str] = typer.Option(None, help="JSON filter"), limit: int = typer.Option(50), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    """List records (ids, status and label)."""
    svc = _svc(workspace)
    for r in svc.list(collection, json.loads(filter) if filter else None, limit=limit):
        if collection == "stakeholders":  # a person's `title` is the job title: the name comes first
            label = f"{r.get('name') or ''}" + (f" ({r['title']})" if r.get("title") else "")
        else:
            label = r.get("title") or r.get("name") or r.get("statement") or r.get("summary") or r.get("question") or ""
        typer.echo(f"{r['id']:<10} {str(r.get('status', '')):<16} {label[:90]}")


@settings_app.command("autonomy")
def settings_autonomy(
    profile: Optional[str] = typer.Option(None, help="default (Horus acts and tells the operator), supervised (the Supervisor approves what leaves) or shadow"),
    set_: list[str] = typer.Option([], "--set", help="class=level, level being auto, notify, approve or human"),
    workspace: Optional[Path] = WORKSPACE_OPT,
    actor: Optional[str] = ACTOR_OPT,
) -> None:
    """Show or change the autonomy profile and levels (changing them is the Supervisor's decision)."""
    svc = _svc(workspace, actor)
    if profile or set_:
        try:
            levels = dict(s.split("=", 1) for s in set_)
            svc.set_autonomy(profile, levels or None)
        except Exception as exc:
            _fail(exc)
    eng = svc.engagement()
    aut = (eng.get("settings") or {}).get("autonomy") or {}
    typer.echo(f"profile: {aut.get('profile')}")
    for k, v in sorted((aut.get("levels") or {}).items()):
        typer.echo(f"  {k:<28} {v}")


@settings_app.command("language")
def settings_language(
    primary: Optional[str] = typer.Option(None, "--primary", help="ar or en"),
    spoken_variety: Optional[str] = typer.Option(None, "--spoken-variety", help="for example ar-EG"),
    numerals: Optional[str] = typer.Option(None, "--numerals", help="latn (0-9) or arab (Eastern Arabic digits)"),
    workspace: Optional[Path] = WORKSPACE_OPT,
    actor: Optional[str] = ACTOR_OPT,
) -> None:
    """Show or change the engagement's language: the language of everything that reaches people."""
    from .language import describe

    svc = _svc(workspace, actor)
    if primary or spoken_variety or numerals:
        try:
            current = svc.language()
            svc.set_language(primary or current["primary"], spoken_variety, numerals)
        except Exception as exc:
            _fail(exc)
    lang = svc.language()
    typer.echo(f"primary: {lang['primary']}  spoken_variety: {lang['spoken_variety']}  numerals: {lang['numerals']}")
    typer.echo(describe(lang).replace("**", ""))


@settings_app.command("email")
def settings_email(
    daily_send_cap: Optional[int] = typer.Option(None, "--daily-send-cap", help="Most emails this engagement may send in any 24 hours"),
    per_recipient_daily_cap: Optional[int] = typer.Option(None, "--per-recipient-daily-cap", help="Most emails one address may receive from this engagement in any 24 hours"),
    signature_ar_file: Optional[Path] = typer.Option(None, "--signature-ar-file", help="Text file with the Arabic signature block"),
    signature_en_file: Optional[Path] = typer.Option(None, "--signature-en-file", help="Text file with the English signature block"),
    workspace: Optional[Path] = WORKSPACE_OPT,
    actor: Optional[str] = ACTOR_OPT,
) -> None:
    """Show or change the email settings: the send caps (the Supervisor's decision) and the signature blocks."""
    svc = _svc(workspace, actor)
    patch: dict = {}
    if daily_send_cap is not None:
        patch["daily_send_cap"] = daily_send_cap
    if per_recipient_daily_cap is not None:
        patch["per_recipient_daily_cap"] = per_recipient_daily_cap
    signature = {}
    for lang, path in (("ar", signature_ar_file), ("en", signature_en_file)):
        if path is not None:
            if not path.is_file():
                typer.echo(f"{path} is not a file", err=True)
                raise typer.Exit(code=2)
            signature[lang] = path.read_text(encoding="utf-8").strip("\n")
    if signature:
        patch["signature"] = signature
    if patch:
        try:
            svc.update("engagement", None, {"settings": {"email": patch}}, reason="email settings change")
        except Exception as exc:
            _fail(exc)
    email = (svc.engagement().get("settings") or {}).get("email") or {}
    typer.echo(f"daily_send_cap: {email.get('daily_send_cap')}  per_recipient_daily_cap: {email.get('per_recipient_daily_cap')}")
    for lang in ("ar", "en"):
        own = (email.get("signature") or {}).get(lang)
        typer.echo(f"signature ({lang}): " + ("built-in" if not own else "\n    " + own.replace("\n", "\n    ")))


@app.command()
def pause(reason: Optional[str] = typer.Option(None, "--reason", help="Why (recorded in the log)"), workspace: Optional[Path] = WORKSPACE_OPT, actor: Optional[str] = ACTOR_OPT) -> None:
    """Stop everything that leaves this engagement: no email is sent and no meeting is joined until `horus resume`."""
    svc = _svc(workspace, actor)
    try:
        eng = svc.pause(reason)
    except Exception as exc:
        _fail(exc)
    typer.echo(f"{eng['code']} is {eng['status']}: Horus sends no email and joins no meeting until a Supervisor runs: horus resume")


@app.command()
def resume(reason: Optional[str] = typer.Option(None, "--reason", help="Why (recorded in the log)"), workspace: Optional[Path] = WORKSPACE_OPT, actor: Optional[str] = ACTOR_OPT) -> None:
    """Resume a paused engagement (the Supervisor's decision)."""
    svc = _svc(workspace, actor)
    try:
        eng = svc.resume(reason)
    except Exception as exc:
        _fail(exc)
    typer.echo(f"{eng['code']} is {eng['status']}")


@meet_app.command("whisper")
def meet_whisper(meeting_id: str, text: str, run_dir: Optional[Path] = typer.Option(None, help="Run folder of the live session (defaults to meetings/<id>/live)"), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    """Send a private instruction to the interviewer during a live meeting."""
    _control(workspace, meeting_id, "whisper", text, run_dir)


@meet_app.command("pause")
def meet_pause(meeting_id: str, run_dir: Optional[Path] = typer.Option(None), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    _control(workspace, meeting_id, "pause", None, run_dir)


@meet_app.command("resume")
def meet_resume(meeting_id: str, run_dir: Optional[Path] = typer.Option(None), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    _control(workspace, meeting_id, "resume", None, run_dir)


@meet_app.command("takeover")
def meet_takeover(meeting_id: str, run_dir: Optional[Path] = typer.Option(None), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    _control(workspace, meeting_id, "takeover", None, run_dir)


@meet_app.command("leave")
def meet_leave(meeting_id: str, run_dir: Optional[Path] = typer.Option(None), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    _control(workspace, meeting_id, "leave", None, run_dir)


@meet_app.command("watch")
def meet_watch(meeting_id: str, run_dir: Optional[Path] = typer.Option(None), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    """Tail the live transcript and events of a meeting."""
    svc = _svc(workspace)
    folder = run_dir or (svc.store.workspace / "meetings" / meeting_id / "live")
    events_path = folder / "events.jsonl"
    typer.echo(f"watching {events_path} (Ctrl-C to stop)")
    seen = 0
    while True:
        if events_path.exists():
            lines = events_path.read_text(encoding="utf-8").splitlines()
            for line in lines[seen:]:
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("kind") in ("say", "state", "control", "consent", "barge_in", "speech", "latency", "turn", "error", "chat"):
                    typer.echo(f"{ev.get('t', 0):>8.1f}s {ev.get('kind'):<9} {json.dumps({k: v for k, v in ev.items() if k not in ('t', 'kind')}, ensure_ascii=False)[:160]}")
            seen = len(lines)
        time.sleep(1.0)


def _control(workspace: Optional[Path], meeting_id: str, kind: str, text: Optional[str], run_dir: Optional[Path]) -> None:
    svc = _svc(workspace)
    folder = run_dir or (svc.store.workspace / "meetings" / meeting_id / "live")
    controls = folder / "controls"
    controls.mkdir(parents=True, exist_ok=True)
    path = controls / f"{int(time.time() * 1000)}-{kind}.json"
    path.write_text(json.dumps({"kind": kind, "text": text, "by": os.environ.get("USER", "supervisor")}), encoding="utf-8")
    try:
        svc.record_intervention(meeting_id, kind, text, by=os.environ.get("USER", "supervisor"))
    except Exception as exc:  # the meeting record may not exist in a spike
        typer.echo(f"(not recorded in state: {exc})")
    typer.echo(f"queued {kind} for {meeting_id}")


@schema_app.command("export")
def schema_export(out: Path = typer.Option(Path("schemas"), help="Output folder"), workspace: Optional[Path] = WORKSPACE_OPT) -> None:
    """Write one JSON Schema per collection."""
    out.mkdir(parents=True, exist_ok=True)
    for name, model in COLLECTIONS.items():
        (out / f"{name}.schema.json").write_text(json.dumps(model.model_json_schema(by_alias=True), indent=2), encoding="utf-8")
    typer.echo(f"wrote {len(COLLECTIONS)} schemas to {out}")


if __name__ == "__main__":
    app()
