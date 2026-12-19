"""The autopilot with a fake `claude` and a fake mailbox: nothing here touches the network, a real mailbox or a real Principal."""

import json
import os
import stat
import sys
import textwrap
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from horus_intake import autopilot, inbox, reader, runner
from horus_intake.client import IntakeSettings, denied_tools

UTC = timezone.utc

FAKE_CLAUDE = textwrap.dedent(
    '''\
    #!{python}
    import json, os, sys, time
    home = os.environ["HORUS_CONFIG_DIR"]
    calls = os.path.join(home, "fake-claude")
    os.makedirs(calls, exist_ok=True)
    n = len(os.listdir(calls)) + 1
    record = {{"args": sys.argv[1:], "env": dict(os.environ), "cwd": os.getcwd()}}
    if sys.argv[1:3] == ["auth", "status"]:
        json.dump(record, open(os.path.join(calls, "%03d-auth.json" % n), "w"))
        print(json.dumps({{"loggedIn": True, "authMethod": "claude.ai"}}))
        sys.exit(0)
    record["prompt"] = sys.stdin.read()
    json.dump(record, open(os.path.join(calls, "%03d-run.json" % n), "w"))
    mode_file = os.path.join(home, "fake-mode.json")
    mode = json.load(open(mode_file)) if os.path.exists(mode_file) else {{}}
    sid = "sess-%d" % n
    servers = [{{"name": "plugin:horus:horus-state", "status": "failed"}}] if mode.get("tools_fail") else []
    print(json.dumps({{"type": "system", "subtype": "init", "session_id": sid, "mcp_servers": servers}}), flush=True)
    if mode.get("tools_fail"):
        import time
        time.sleep(20)  # the runner sees the state server failed and stops the session
        sys.exit(0)
    model = sys.argv[sys.argv.index("--model") + 1] if "--model" in sys.argv else None
    if mode.get("limit") and (mode.get("limit_spares") is None or model != mode.get("limit_spares")):
        print(json.dumps({{"type": "rate_limit_event", "rate_limit_info": {{"status": "rejected", "resetsAt": mode.get("resets_at"), "rateLimitType": "seven_day_overage_included"}}}}))
        print(json.dumps({{"type": "result", "subtype": "success", "is_error": True, "terminal_reason": "api_error", "result": mode["limit"], "session_id": sid, "num_turns": 1}}))
        sys.exit(1)
    print(json.dumps({{"type": "assistant", "session_id": sid, "message": {{"content": [{{"type": "text", "text": "working"}}]}}}}))
    if mode.get("checkpoint"):
        from horus_state.service import Service
        Service(os.getcwd(), actor="principal").checkpoint(**mode["checkpoint"])
    if mode.get("fail"):
        print(json.dumps({{"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "boom", "session_id": sid, "num_turns": 3}}))
        sys.exit(1)
    print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "result": mode.get("result", "Checkpoint written."), "session_id": sid, "num_turns": 7, "total_cost_usd": 0.5, "duration_ms": 1000}}))
    '''
)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    config = tmp_path / "config"
    config.mkdir()
    monkeypatch.setenv("HORUS_CONFIG_DIR", str(config))
    monkeypatch.setenv("HORUS_NO_NOTIFY", "1")

    def no_mailbox(since, limit=200):  # tests never reach a real mailbox, whatever backend/.env holds
        raise inbox.MailUnavailable("no mailbox in tests")

    monkeypatch.setattr(inbox, "default_reader", no_mailbox)
    for name in ("HORUS_MAIL_USER", "HORUS_MAIL_FROM_ADDRESS", "HORUS_OPERATOR_EMAIL", "HORUS_INTAKE_NOTIFY_EMAIL"):
        monkeypatch.delenv(name, raising=False)
    fake = tmp_path / "claude"
    fake.write_text(FAKE_CLAUDE.format(python=sys.executable), encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    engagements = tmp_path / "engagements"
    engagements.mkdir()
    settings = IntakeSettings(claude_bin=str(fake), engagements_dir=engagements, max_turns=33, allowed_tools=["Read", "Bash(horus send:*)"], denied_tools=denied_tools())
    with autopilot.global_txn() as g:  # quick polling, work around the clock unless a test says otherwise
        g["defaults"].update({"poll_seconds": 0.05, "quiet_hours": "none", "grace_seconds": 1.0})
    return settings


def make(settings, code="EGY-2026-001-test", language="en", request=False):
    from horus_intake import engage

    folder = settings.engagements_dir / code
    req = {"organisation": "Ministry of Testing", "country": "Egypt", "email": "pm@example.gov", "name": "PM", "id": "REQ-1", "language": language, "kind": "engagement", "received_at": "2026-12-01T08:00:00Z"}
    engage.init_engagement(folder, code, req)
    if request:
        engage.write_request(folder, req, None)
    return folder


def checkpoint(folder, **kw):
    from horus_state.service import Service

    return Service(folder, actor="principal").checkpoint(**kw)


def set_mode(**mode):
    (autopilot.config_dir() / "fake-mode.json").write_text(json.dumps(mode), encoding="utf-8")


def calls(kind="run"):
    d = autopilot.config_dir() / "fake-claude"
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob(f"*-{kind}.json"))] if d.exists() else []


def meeting(folder, minutes_ahead, mid="MTG-001", status="scheduled"):
    d = folder / ".horus" / "meetings"
    d.mkdir(parents=True, exist_ok=True)
    when = (datetime.now(UTC) + timedelta(minutes=minutes_ahead)).strftime("%Y-%m-%dT%H:%M:%SZ")
    (d / f"{mid}.yaml").write_text(f"id: {mid}\ntitle: Interview\nkind: interview\nstatus: {status}\nscheduled_at: '{when}'\nplatform: meet\njoin_url: https://meet.example/abc\nmode: video\n", encoding="utf-8")


def sent_message(folder, message_id, com="COM-001"):
    d = folder / ".horus" / "communications"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{com}.yaml").write_text(f"id: {com}\nchannel: email\ndirection: outbound\nstatus: sent\nto: [stakeholder@example.org]\nsubject: Questions\nexternal_ref: '{message_id}'\n", encoding="utf-8")


def decide(folder, now=None, **kw):
    now = now or datetime.now(UTC)
    g = autopilot.load_global()
    ctx = autopilot.Context(now=now, paused=g["paused"], hold=g["hold"])
    return autopilot.decide(reader.load_view(folder), autopilot.read_switch(folder), autopilot.load_state(folder), autopilot.budget_for(folder, g), ctx, current=autopilot.current_run(folder), **kw)


def tick(settings, **kw):
    kw.setdefault("sign_in", {"ok": True})
    kw.setdefault("detach", False)
    return autopilot.tick(settings, **kw)


def mail(mid, **kw):
    base = {"id": "m-" + mid, "message_id": f"<{mid}@example.org>", "in_reply_to": "", "references": "", "from": "Someone <someone@example.org>", "to": ["horus@horushq.ai"], "cc": [], "subject": "Hello", "date": datetime.now(UTC).isoformat(), "has_attachments": False, "snippet": "hi"}
    base.update(kw)
    return base


# ---- never wake what is not switched on -------------------------------------------------------------------------
def test_nothing_is_woken_unless_enabled(home):
    folder = make(home)
    checkpoint(folder, done=["x"], next=["write the memo"])
    assert not autopilot.is_enabled(folder)
    assert not decide(folder).wake and decide(folder).state == "off"
    report = tick(home)
    assert report["started"] == [] and report["enabled"] == 0
    assert calls() == [] and not (folder / ".horus" / "autopilot").exists()  # not even a folder was created in it
    # a switch file that says anything but a true boolean is off
    (folder / ".horus").mkdir(exist_ok=True)
    for text in ('{"enabled": "yes"}', '{"enabled": 1}', "not json", "[]"):
        (folder / ".horus" / "autopilot.json").write_text(text, encoding="utf-8")
        assert not autopilot.is_enabled(folder)
        assert tick(home)["started"] == []
    assert calls() == []


def test_a_client_email_switches_its_engagement_on_unless_the_operator_switched_it_off(home):
    on, never, off = make(home, "EGY-2026-001-on"), make(home, "EGY-2026-002-never"), make(home, "EGY-2026-003-off")
    autopilot.enable(on)
    autopilot.enable(off)
    autopilot.disable(off)
    now = datetime.now(UTC)
    msgs = [mail("a", subject="Re: EGY-2026-002-never scope"), mail("b", subject="Re: EGY-2026-003-off scope"), mail("c", subject="Re: EGY-2026-002 auto", automatic=True, message_id="<c2@example.org>")]
    report = autopilot.sync_mail(reader.list_engagements(home.engagements_dir), now, lambda since, limit: msgs, force=True)
    # never switched on: the mail switches it on, and it is delivered even though it is older than the switch
    assert autopilot.is_enabled(never) and autopilot.read_switch(never)["enabled_by"] == "mail" and report["switched_on"] == ["EGY-2026-002-never"]
    assert [m["key"] for m in autopilot.load_state(never)["pending"]["messages"]] == ["a@example.org", "c2@example.org"]
    # switched off by the operator: left for them, and it stays off
    assert not autopilot.is_enabled(off) and autopilot.load_state(off)["pending"]["messages"] == []
    assert autopilot.load_state(on)["pending"]["messages"] == []
    left = autopilot.unmatched(7, now)
    assert len(left) == 1 and "switched off by the operator" in left[0]["why"]


def test_an_automatic_message_never_switches_an_engagement_on(home):
    never = make(home, "EGY-2026-002-never")
    report = autopilot.sync_mail(reader.list_engagements(home.engagements_dir), datetime.now(UTC), lambda s, l: [mail("d", subject="EGY-2026-002 out of office", automatic=True)], force=True)
    assert not autopilot.is_enabled(never) and report["switched_on"] == [] and report["left"] == 1


# ---- the four reasons ---------------------------------------------------------------------------------------------
def test_kickoff_for_a_website_engagement(home):
    folder = make(home, request=True)
    from horus_intake import engage

    engage.hand_over(folder)
    d = decide(folder)
    assert d.wake and d.reason == "kickoff"
    report = tick(home)
    assert [s["reason"] for s in report["started"]] == ["kickoff"]
    run = calls()[0]
    assert "--max-turns" in run["args"] and run["args"][run["args"].index("--max-turns") + 1] == "33"  # the kick-off's own limit
    assert "EGY-2026-001-test" in run["prompt"]
    assert "they govern this engagement and come before the defaults" in run["prompt"]  # a scope's own timetable and rules come first
    system = Path(run["args"][run["args"].index("--append-system-prompt-file") + 1]).read_text(encoding="utf-8")
    assert "accepts email at any hour" in system
    assert autopilot.load_state(folder)["pending"]["kickoff"] is False


def test_inbox_wakes_once(home):
    folder = make(home)
    sent_message(folder, "<q1@horushq.ai>")
    checkpoint(folder, done=["sent questions"], waiting_on=["answers from the stakeholder"])
    autopilot.enable(folder)
    reply = mail("r1", in_reply_to="<q1@horushq.ai>", subject="Re: Questions")
    reads = []

    def reader_fn(since, limit):
        reads.append(since)
        return [reply]

    folders = reader.list_engagements(home.engagements_dir)
    now = datetime.now(UTC)
    assert autopilot.sync_mail(folders, now, reader_fn, force=True)["matched"] == 1
    d = decide(folder)
    assert d.wake and d.reason == "inbox"
    set_mode(checkpoint={"done": ["read the reply"], "waiting_on": ["nothing"]})
    started = tick(home, mail_reader=reader_fn)["started"]
    assert [s["reason"] for s in started] == ["inbox"]
    assert "r1@example.org" in calls()[0]["prompt"] or "Re: Questions" in calls()[0]["prompt"]
    # the same message is offered again by the mailbox: it does not wake the engagement a second time
    later = now + timedelta(minutes=10)
    assert autopilot.sync_mail(folders, later, reader_fn, force=True)["matched"] == 0
    assert not decide(folder, now=later).wake or decide(folder, now=later).reason != "inbox"
    assert tick(home, mail_reader=reader_fn, now=later)["started"] == []
    assert len(calls()) == 1


@pytest.mark.parametrize(
    "how",
    ["thread", "subject", "sender"],
)
def test_inbox_matching_rules(home, how):
    folder = make(home)
    other = make(home, "EGY-2026-002-other")
    sent_message(folder, "<q1@horushq.ai>")
    (folder / ".horus" / "stakeholders").mkdir(exist_ok=True)
    (folder / ".horus" / "stakeholders" / "STK-001.yaml").write_text("id: STK-001\nname: Dr Known\ncontact:\n  email: known@example.org\n", encoding="utf-8")
    autopilot.enable(folder)
    autopilot.enable(other)
    raw = {"thread": mail("t", in_reply_to="<q1@horushq.ai>"), "subject": mail("s", subject="Question about EGY-2026-001-test"), "sender": mail("p", **{"from": "Dr Known <known@example.org>"})}[how]
    report = autopilot.sync_mail(reader.list_engagements(home.engagements_dir), datetime.now(UTC), lambda s, l: [raw], force=True)
    assert report["matched"] == 1
    assert len(autopilot.load_state(folder)["pending"]["messages"]) == 1 and autopilot.load_state(other)["pending"]["messages"] == []


def test_unmatched_mail_is_left_and_never_guessed(home):
    folder = make(home)
    autopilot.enable(folder)
    msgs = [mail("x", subject="Hello there"), mail("y", subject="EGY-2026-001-test and EGY-2026-009 together")]
    report = autopilot.sync_mail(reader.list_engagements(home.engagements_dir), datetime.now(UTC), lambda s, l: msgs, force=True)
    assert report["matched"] <= 1  # the second names this engagement and an unknown code: the known code is the only one that is
    assert any(e["subject"] == "Hello there" for e in autopilot.unmatched(7))
    assert autopilot.sync_mail(reader.list_engagements(home.engagements_dir), datetime.now(UTC), lambda s, l: msgs, force=True)["new"] == 0  # each message is seen once


def test_meeting_due_wakes_inside_the_lead_time_and_ignores_budgets(home):
    folder = make(home)
    checkpoint(folder, done=["x"], waiting_on=["a meeting"])
    autopilot.enable(folder)
    meeting(folder, 60)
    assert not decide(folder).wake  # an hour away
    assert decide(folder).next_wake is not None
    meeting(folder, 8)
    d = decide(folder, counts=(99, 99))  # budgets used up: a meeting still goes ahead
    assert d.wake and d.reason == "meeting_due"
    now = datetime.now(UTC)
    started = tick(home)["started"]
    assert [s["reason"] for s in started] == ["meeting_due"]
    assert "MTG-001" in calls()[0]["prompt"]
    assert "MTG-001@" in " ".join(autopilot.load_state(folder)["done"]["meetings"])
    assert not decide(folder).wake or decide(folder).reason != "meeting_due"  # a meeting is delivered once


def test_meeting_that_was_already_joined_does_not_wake(home):
    folder = make(home)
    checkpoint(folder, done=["x"], waiting_on=["y"])
    autopilot.enable(folder)
    meeting(folder, 5, status="in_progress")
    assert not decide(folder).wake


def test_timer_wake_at(home):
    folder = make(home)
    now = datetime.now(UTC)
    checkpoint(folder, done=["x"], waiting_on=["client"], wake_at=now + timedelta(hours=3))
    autopilot.enable(folder)
    assert not decide(folder).wake and decide(folder).next_wake is not None
    d = decide(folder, now=now + timedelta(hours=4))
    assert d.wake and d.reason == "timer"
    started = tick(home, now=now + timedelta(hours=4))["started"]
    assert [s["reason"] for s in started] == ["timer"]
    again = decide(folder, now=now + timedelta(hours=5))
    assert not (again.wake and again.reason == "timer")  # that follow-up has been answered


def test_continue_when_work_is_next_and_nothing_is_awaited(home):
    folder = make(home)
    checkpoint(folder, done=["profiles"], next=["draft the options paper"])
    autopilot.enable(folder)
    d = decide(folder)
    assert d.wake and d.reason == "continue"
    # waiting on the client does not stop the work that does not need the client
    waiting = make(home, "EGY-2026-002-wait")
    checkpoint(waiting, done=["profiles"], next=["draft the options paper"], waiting_on=["the client's data"])
    autopilot.enable(waiting)
    dw = decide(waiting)
    assert dw.wake and dw.reason == "continue" and "while Horus waits on the client" in dw.headline
    only_waiting = make(home, "EGY-2026-004-only-wait")
    checkpoint(only_waiting, done=["everything that could move"], next=[], waiting_on=["the client's data"])
    autopilot.enable(only_waiting)
    dow = decide(only_waiting)
    assert not dow.wake and "waiting on" in " ".join(dow.why).lower()
    idle = make(home, "EGY-2026-003-idle")
    checkpoint(idle, done=["all"], next=[])
    autopilot.enable(idle)
    assert not decide(idle).wake


# ---- budgets ------------------------------------------------------------------------------------------------------
def test_daily_budget_gap_and_streak(home):
    folder = make(home)
    checkpoint(folder, done=["x"], next=["more"])
    autopilot.enable(folder)
    cfg = autopilot.budget_for(folder)
    assert cfg["max_runs_per_day"] == 12 and cfg["max_continue_per_day"] == 8 and cfg["continue_gap_minutes"] == 20 and cfg["max_turns"] == 120
    assert autopilot.DEFAULTS["quiet_hours"] == "none" and autopilot.LIMITS["max_runs_per_day"] == 30 and autopilot.LIMITS["max_concurrent"] == 3
    assert not decide(folder, counts=(cfg["max_runs_per_day"], 0)).wake
    assert "budget" in decide(folder, counts=(cfg["max_runs_per_day"], 0)).headline
    assert not decide(folder, counts=(2, cfg["max_continue_per_day"])).wake
    # a continue run waits for the gap after the last run
    with autopilot.state_txn(folder) as st:
        st["last_run"] = {"outcome": "ok", "turns": 5, "checkpoint_written": True, "ended_at": reader.iso(datetime.now(UTC) - timedelta(minutes=10))}
    assert not decide(folder).wake and "minutes after the last one" in decide(folder).headline
    with autopilot.state_txn(folder) as st:
        st["last_run"]["ended_at"] = reader.iso(datetime.now(UTC) - timedelta(minutes=60))
        st["continue_streak"] = cfg["no_progress_limit"]
    assert not decide(folder).wake and "did not move" in decide(folder).headline
    # the operator can force one run past the limits
    assert decide(folder, counts=(99, 99), force=True).wake


def test_a_global_daily_limit_and_concurrency(home):
    folder = make(home)
    checkpoint(folder, done=["x"], next=["more"])
    autopilot.enable(folder)
    ctx = autopilot.Context(now=datetime.now(UTC), runs_today=autopilot.LIMITS["max_runs_per_day"])
    d = autopilot.decide(reader.load_view(folder), autopilot.read_switch(folder), autopilot.load_state(folder), autopilot.budget_for(folder), ctx)
    assert not d.wake and "across all engagements" in d.headline
    ctx = autopilot.Context(now=datetime.now(UTC), running=autopilot.LIMITS["max_concurrent"])
    d = autopilot.decide(reader.load_view(folder), autopilot.read_switch(folder), autopilot.load_state(folder), autopilot.budget_for(folder), ctx)
    assert not d.wake


def test_budget_settings_are_validated_and_stored(home):
    folder = make(home)
    with pytest.raises(ValueError):
        autopilot.set_budget(folder, {"max_turns": "5"})  # not switched on yet
    autopilot.enable(folder)
    assert autopilot.set_budget(folder, {"max_turns": "60", "quiet_hours": "23:00-06:00"}) == {"max_turns": 60, "quiet_hours": "23:00-06:00"}
    assert autopilot.budget_for(folder)["max_turns"] == 60
    for name, bad in (("max_turns", "9999"), ("max_turns", "many"), ("quiet_hours", "late"), ("max_runs_per_day", "0")):
        with pytest.raises(ValueError):
            autopilot.check_budget_value(name, bad)
    autopilot.set_budget(None, {"max_runs_per_day": 4})
    other = make(home, "EGY-2026-002-b")
    autopilot.enable(other)
    assert autopilot.budget_for(other)["max_runs_per_day"] == 4


def test_max_turns_of_a_run_comes_from_the_budget(home):
    folder = make(home)
    checkpoint(folder, done=["x"], next=["more"])
    autopilot.enable(folder)
    autopilot.set_budget(folder, {"max_turns": 77})
    assert len(tick(home)["started"]) == 1
    args = calls()[0]["args"]
    assert args[args.index("--max-turns") + 1] == "77"
    assert "--allowedTools" in args and "Bash(horus send:*)" in args and "--disallowedTools" in args and "Bash(horus approve:*)" in args


def test_quiet_hours_hold_continue_work_but_not_meetings(home):
    folder = make(home)
    checkpoint(folder, done=["x"], next=["more"])
    autopilot.enable(folder)
    local = datetime.now().astimezone()
    window = f"{(local - timedelta(hours=1)):%H:%M}-{(local + timedelta(hours=1)):%H:%M}"
    autopilot.set_budget(folder, {"quiet_hours": window})
    d = decide(folder)
    assert not d.wake and "quiet hours" in d.headline and d.next_wake is not None
    meeting(folder, 5)
    assert decide(folder).wake and decide(folder).reason == "meeting_due"
    assert autopilot.quiet_until(datetime.now(UTC), "none") is None


# ---- the lock ------------------------------------------------------------------------------------------------------
def test_one_run_per_engagement(home):
    folder = make(home)
    checkpoint(folder, done=["x"], next=["more"])
    autopilot.enable(folder)
    lock = autopilot.ap_dir(folder) / "run.lock"
    fd = runner.acquire_lock(lock)
    assert fd is not None and runner.acquire_lock(lock) is None and runner.is_locked(lock)
    assert autopilot.is_running(folder)
    view = reader.load_view(folder)
    ctx = autopilot.build_context([folder], autopilot.load_global(), datetime.now(UTC))
    result = autopilot.start_run(view, autopilot.Decision(wake=True, reason="continue", headline="x"), home, autopilot.budget_for(folder), ctx, detach=False)
    assert result["started"] is False and "already in progress" in result["why"]
    assert calls() == []
    os.close(fd)
    assert not runner.is_locked(lock)
    assert len(tick(home)["started"]) == 1


# ---- failure, retry, give up --------------------------------------------------------------------------------------
def test_a_run_whose_tools_did_not_start_is_retried_and_does_not_count_as_stuck(home, monkeypatch):
    told = []
    monkeypatch.setattr(autopilot, "notify", lambda text: told.append(text))
    folder = make(home)
    checkpoint(folder, done=["x"], next=["more"])
    autopilot.enable(folder)
    set_mode(tools_fail=True)
    now = datetime.now(UTC)
    assert len(tick(home, now=now)["started"]) == 1
    st = autopilot.load_state(folder)
    assert st["last_run"]["outcome"] == "tools_failed" and st["failures"] == 1 and st["continue_streak"] == 0 and not st["hold"]
    assert any("tools did not start" in t for t in told)
    assert len(tick(home, now=now + timedelta(minutes=25))["started"]) == 1  # retried, not stopped as stuck
    st = autopilot.load_state(folder)
    assert st["failures"] == 2 and st["continue_streak"] == 0 and not st["hold"]
    assert "did not move" not in decide(folder, now=now + timedelta(minutes=50)).headline


def test_failed_runs_are_retried_with_backoff_then_given_up(home, monkeypatch):
    told = []
    monkeypatch.setattr(autopilot, "notify", lambda text: told.append(text))
    folder = make(home)
    sent_message(folder, "<q1@horushq.ai>")
    checkpoint(folder, done=["x"], waiting_on=["answers"])
    autopilot.enable(folder)
    set_mode(fail=True)
    reply = mail("r1", in_reply_to="<q1@horushq.ai>")
    now = datetime.now(UTC)
    assert len(tick(home, mail_reader=lambda s, l: [reply], now=now)["started"]) == 1
    st = autopilot.load_state(folder)
    assert st["failures"] == 1 and st["retry_after"] and not st["hold"]
    # too soon: nothing starts
    assert tick(home, mail_reader=lambda s, l: [reply], now=now + timedelta(minutes=1))["started"] == []
    assert "tries again" in decide(folder, now=now + timedelta(minutes=1)).headline
    assert len(tick(home, now=now + timedelta(minutes=7))["started"]) == 1  # first backoff: 5 minutes
    assert autopilot.load_state(folder)["failures"] == 2
    assert tick(home, now=now + timedelta(minutes=12))["started"] == []
    assert len(tick(home, now=now + timedelta(minutes=40))["started"]) == 1  # second backoff: 20 minutes
    st = autopilot.load_state(folder)
    assert st["failures"] == 3 and st["hold"]["kind"] == "gave_up" and st["retry_after"] is None
    assert told  # the operator was told
    before = len(calls())
    assert tick(home, now=now + timedelta(days=2))["started"] == [] and len(calls()) == before == 3  # not looped
    d = decide(folder, now=now + timedelta(days=2))
    assert d.state == "held" and f"~/Horus/autopilot on {folder.name}" in " ".join(d.why)
    autopilot.enable(folder)  # the operator turns it on again: the hold is cleared
    assert autopilot.load_state(folder)["hold"] is None and autopilot.load_state(folder)["failures"] == 0


def test_pause_and_resume(home):
    folder = make(home)
    checkpoint(folder, done=["x"], next=["more"])
    autopilot.enable(folder)
    autopilot.pause()
    assert not decide(folder).wake and "paused" in decide(folder).headline
    assert tick(home)["started"] == [] and calls() == []
    autopilot.resume()
    assert decide(folder).wake


def test_signed_out_holds_everything(home):
    folder = make(home)
    checkpoint(folder, done=["x"], next=["more"])
    autopilot.enable(folder)
    report = tick(home, sign_in={"ok": False, "detail": "expired"})
    assert report["started"] == [] and any("sign in" in n.lower() for n in report["notes"])
    assert autopilot.load_global()["hold"]["kind"] == "signed_out"
    assert "signed" in decide(folder).headline.lower() or "sign" in decide(folder).headline.lower()
    assert len(tick(home, sign_in={"ok": True})["started"]) == 1  # the hold lifts itself once the sign-in is back


FABLE_LIMIT = "You've hit your Fable limit · resets Dec 19 at 5am (Africa/Cairo). Switch to another model, or manage usage credits at https://claude.ai/settings/usage, to continue."


def test_a_limit_of_the_main_model_alone_moves_the_runs_to_the_fallback(home):
    folder = make(home, request=True)
    from horus_intake import engage

    engage.hand_over(folder)
    resets = datetime.now(UTC) + timedelta(days=3)
    set_mode(limit=FABLE_LIMIT, limit_spares="opus", resets_at=resets.timestamp())
    first = tick(home)
    assert [s["reason"] for s in first["started"]] == ["kickoff"] and "--model" not in calls()[0]["args"]  # the account's default model first
    g = autopilot.load_global()
    assert g["hold"] is None and g["model_hold"]["model"] == "Fable" and g["model_hold"]["fallback"] == "opus"
    st = autopilot.load_state(folder)
    assert st["pending"]["kickoff"] is True and st["session_id"] is None  # refused: nothing was started, no session to resume
    assert st["failures"] == 0
    second = tick(home)
    assert [s["reason"] for s in second["started"]] == ["kickoff"]
    args = calls()[1]["args"]
    assert args[args.index("--model") + 1] == "opus" and args.index("--model") < args.index("--allowedTools")
    assert autopilot.load_state(folder)["pending"]["kickoff"] is False
    assert "Runs use opus until" in autopilot.render_status(home, sign_in={"ok": True}) and "the Fable limit was reached" in autopilot.render_status(home, sign_in={"ok": True})
    autopilot.resume()  # the operator's resume tries the main model again
    assert autopilot.load_global()["model_hold"] is None


def test_a_limit_on_the_fallback_or_a_general_limit_holds_everything(home):
    folder = make(home)
    checkpoint(folder, done=["x"], next=["more"])
    autopilot.enable(folder)
    resets = datetime.now(UTC) + timedelta(hours=5)
    set_mode(limit="You've hit your limit · resets 5am (Africa/Cairo)", resets_at=resets.timestamp())
    tick(home)
    g = autopilot.load_global()
    assert g["hold"]["kind"] == "usage_limit" and g["model_hold"] is None  # one limit for every model: wait for the reset
    assert tick(home)["started"] == []
    autopilot.resume()
    set_mode(limit=FABLE_LIMIT, resets_at=resets.timestamp())  # spares no model: the fallback is refused as well
    tick(home)
    assert autopilot.load_global()["model_hold"]["model"] == "Fable" and autopilot.load_global()["hold"] is None
    tick(home)
    assert calls()[-1]["args"][calls()[-1]["args"].index("--model") + 1] == "opus"
    assert autopilot.load_global()["hold"]["kind"] == "usage_limit"


def test_the_configured_model_is_used_and_an_empty_one_is_the_default(home):
    folder = make(home)
    now = datetime.now(UTC)
    assert autopilot.run_model(autopilot.budget_for(folder), autopilot.load_global(), now) == (None, "the account's default model")
    assert autopilot.run_model({"model": "sonnet", "fallback_model": "opus"}, {"model_hold": None}, now)[0] == "sonnet"
    hold = {"model": "Fable", "fallback": "opus", "until": reader.iso(now - timedelta(minutes=1))}
    assert autopilot.run_model({"model": "", "fallback_model": "opus"}, {"model_hold": hold}, now)[0] is None  # the reset has passed
    assert autopilot.run_model({"model": "", "fallback_model": ""}, {"model_hold": {**hold, "until": reader.iso(now + timedelta(hours=1))}}, now)[0] is None


def test_session_is_resumed_when_sound_and_fresh_otherwise(home):
    folder = make(home)
    checkpoint(folder, done=["x"], next=["more"])
    autopilot.enable(folder)
    now = datetime.now(UTC)
    tick(home, now=now)
    first = calls()[0]
    assert "--resume" not in first["args"]
    st = autopilot.load_state(folder)
    assert st["session_id"] == "sess-2" or st["session_id"].startswith("sess-")
    with autopilot.state_txn(folder) as s:
        s["last_run"]["ended_at"] = reader.iso(now - timedelta(hours=2))
    set_mode(checkpoint={"done": ["y"], "next": ["z"]})
    tick(home, now=now + timedelta(hours=3), force=False)
    second = calls()[1]
    assert "--resume" in second["args"] and second["args"][second["args"].index("--resume") + 1] == st["session_id"]


# ---- the child's environment ----------------------------------------------------------------------------------------
def test_child_environment_is_scrubbed(monkeypatch):
    base = {
        "HOME": "/Users/x", "PATH": "/Users/x/venv/bin:/usr/bin", "UV_PROJECT_ENVIRONMENT": "/venv", "VIRTUAL_ENV": "/venv", "UV_CACHE_DIR": "/c",
        "PYTHONPATH": "/p", "ANTHROPIC_API_KEY": "sk-test-not-real", "CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "cli", "HORUS_MAIL_APP_PASSWORD": "pw", "LANG": "en_US.UTF-8",
    }
    env = runner.child_env(base)
    for name in ("UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV", "UV_CACHE_DIR", "PYTHONPATH", "ANTHROPIC_API_KEY", "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "HORUS_MAIL_APP_PASSWORD"):
        assert name not in env
    assert env["HOME"] == "/Users/x" and env["LANG"] == "en_US.UTF-8"
    # not even when the operator asks for them to pass
    base["HORUS_AUTOPILOT_PASS_ENV"] = "UV_PROJECT_ENVIRONMENT,VIRTUAL_ENV,MY_PROXY_NAME"
    base["MY_PROXY_NAME"] = "ok"
    env = runner.child_env(base)
    assert "UV_PROJECT_ENVIRONMENT" not in env and "VIRTUAL_ENV" not in env and env["MY_PROXY_NAME"] == "ok"


def test_the_tool_servers_get_two_minutes_to_start():
    env = runner.child_env({"HOME": "/Users/x", "PATH": "/usr/bin"})
    assert env["MCP_TIMEOUT"] == runner.MCP_START_TIMEOUT_MS == "120000"
    env = runner.child_env({"HOME": "/Users/x", "PATH": "/usr/bin", "MCP_TIMEOUT": "90000", "HORUS_AUTOPILOT_PASS_ENV": "MCP_TIMEOUT"})
    assert env["MCP_TIMEOUT"] == "90000"  # the operator's own value


def test_the_spawned_claude_never_sees_the_virtual_environment(home, monkeypatch):
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", "/some/venv")
    monkeypatch.setenv("VIRTUAL_ENV", "/some/venv")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    monkeypatch.setenv("PATH", "/some/venv/bin:" + os.environ["PATH"])
    folder = make(home)
    checkpoint(folder, done=["x"], next=["more"])
    autopilot.enable(folder)
    assert runner.claude_signed_in(home.claude_bin)["ok"]
    assert len(tick(home)["started"]) == 1
    for record in calls("auth") + calls("run"):
        env = record["env"]
        assert "UV_PROJECT_ENVIRONMENT" not in env and "VIRTUAL_ENV" not in env and "ANTHROPIC_API_KEY" not in env
        assert "/some/venv/bin" not in env["PATH"].split(os.pathsep)
    run = calls("run")[0]
    assert run["env"]["HORUS_WORKSPACE"] == str(folder) and run["env"]["HORUS_UNATTENDED"] == "1" and run["env"]["HORUS_ACTOR"] == "principal"
    assert Path(run["env"]["PATH"].split(os.pathsep)[0]).name == "bin"  # the Horus command shims come first
    assert run["cwd"] in (str(folder), str(folder.resolve()))


def test_shims_exist_for_every_horus_command(home):
    shims = runner.ensure_shims(autopilot.config_dir() / "bin")
    for name in runner.SHIM_COMMANDS + ("python3",):
        assert os.access(shims / name, os.X_OK)
    text = (shims / "horus").read_text(encoding="utf-8")
    assert "horus_intake.shim" in text and "UV_PROJECT_ENVIRONMENT" not in text


# ---- the allow-list ------------------------------------------------------------------------------------------------
def test_allow_list_grants_the_horus_commands_and_no_blanket_shell():
    from horus_intake.client import DEFAULT_TOOLS

    for rule in ("Bash(horus send:*)", "Bash(horus-mail inbox:*)", "Bash(horus-calendar:*)", "Bash(horus-render:*)", "Bash(horus-evidence:*)", "mcp__plugin_horus_horus-meet", "mcp__plugin_horus_horus-state"):
        assert rule in DEFAULT_TOOLS
    assert "Bash" not in DEFAULT_TOOLS and "Bash(*)" not in DEFAULT_TOOLS and not any(r.startswith(("Bash(rm:", "Bash(sudo:", "Bash(sh:", "Bash(bash:", "Bash(zsh:", "Bash(osascript:", "Bash(launchctl:")) for r in DEFAULT_TOOLS)
    denied = denied_tools()
    for rule in ("Bash(horus approve:*)", "Bash(horus-mail send:*)", "Bash(horus settings:*)", "mcp__plugin_horus_horus-state__decide_approval", "Bash(git push:*)"):
        assert rule in denied
    # untrusted web pages are read in these sessions: no single allowed command may read a file and send it out
    assert "Bash(curl:*)" not in DEFAULT_TOOLS and "Bash(cat:*)" not in DEFAULT_TOOLS
    assert any(r.startswith("Read(") and ".env" in r for r in denied)
