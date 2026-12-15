"""The front desk and the always-on mailbox: what belongs to no engagement is answered, opens an engagement or is routed;
nothing here reaches a real mailbox, a real Principal or the network."""

import json
from datetime import datetime, timezone
from pathlib import Path

import yaml

from horus_intake import autopilot, frontdesk, prompts, reader, texts
from horus_state.guard import pre_tool_use, production_command
from test_autopilot import calls, decide, home, mail, make, tick  # noqa: F401  (home is the fixture)
from test_intake import FakeSend

UTC = timezone.utc


def desk(settings) -> Path:
    return frontdesk.folder_for(settings)


def sync(settings, msgs, now=None):
    return autopilot.sync_mail(reader.list_engagements(settings.engagements_dir), now or datetime.now(UTC), lambda since, limit: msgs, force=True, desk=desk(settings))


def handoff(settings, name, data):
    box = desk(settings) / "handoff"
    box.mkdir(parents=True, exist_ok=True)
    (box / name).write_text(json.dumps(data), encoding="utf-8")


# ---- what reaches the front desk ----------------------------------------------------------------------------
def test_mail_that_belongs_to_no_engagement_goes_to_the_front_desk(home, monkeypatch):
    monkeypatch.setenv("HORUS_MAIL_USER", "horus@horushq.ai")
    msgs = [
        mail("q1", subject="What does Horus do?"),
        mail("q2", subject="Out of office", automatic=True),
        mail("q3", subject="Your invoice", **{"from": "Billing <no-reply@vendor.example>"}),
        mail("q4", subject="New request", **{"from": "Horus intake <intake@horushq.ai>"}),
    ]
    report = sync(home, msgs)
    assert report["frontdesk"] == 1 and report["left"] == 2  # the auto-reply and the no-reply sender; Horus's own domain is skipped
    d = desk(home)
    assert frontdesk.is_frontdesk(d) and autopilot.is_enabled(d)
    assert [m["subject"] for m in autopilot.load_state(d)["pending"]["messages"]] == ["What does Horus do?"]
    cfg = autopilot.budget_for(d)
    assert cfg["max_continue_per_day"] == 0 and cfg["quiet_hours"] == "none"
    facts = (d / "FACTS.md").read_text(encoding="utf-8")
    assert "- Email: horus@horushq.ai" in facts and "- Telephone: +" in facts  # from the website's own text
    assert sync(home, msgs)["new"] == 0  # each message is seen once


def test_the_mailbox_is_read_and_the_front_desk_runs_with_no_engagement_on(home):
    report = tick(home, mail_reader=lambda since, limit: [mail("p1", subject="Partnership with Horus")])
    assert report["mail"]["checked"] and report["mail"]["frontdesk"] == 1
    assert [s["code"] for s in report["started"]] == [frontdesk.CODE]
    run = calls()[0]
    assert "Front desk wake" in run["prompt"] and "Partnership with Horus" in run["prompt"]
    system = Path(run["args"][run["args"].index("--append-system-prompt-file") + 1]).read_text(encoding="utf-8")
    assert "You are the Horus front desk" in system and "handoff/" in system
    assert Path(run["cwd"]).resolve() == desk(home).resolve()
    # delivered once; with nothing new it does not wake, and it never continues on its own
    assert tick(home, mail_reader=lambda since, limit: [])["started"] == []
    assert not decide(desk(home)).wake


def test_an_empty_front_desk_never_runs(home):
    d = frontdesk.ensure(desk(home))
    assert autopilot.is_enabled(d) and autopilot.load_state(d)["pending"]["kickoff"] is False
    quiet = decide(d)
    assert not quiet.wake and quiet.headline.startswith("Listening.") and not any("autopilot run" in w for w in quiet.why)
    assert tick(home, mail_reader=lambda since, limit: [])["started"] == []


def test_the_operator_is_the_address_intake_notices_go_to_when_no_other_is_set(home, monkeypatch):
    monkeypatch.delenv("HORUS_OPERATOR_EMAIL", raising=False)
    monkeypatch.setenv("HORUS_INTAKE_NOTIFY_EMAIL", "Operator <operator@example.net>")
    assert frontdesk.operator_addresses() == {"operator@example.net"}


def test_the_operator_s_mail_is_marked_for_the_front_desk(home, monkeypatch):
    monkeypatch.setenv("HORUS_OPERATOR_EMAIL", "operator@example.net")
    sync(home, [mail("o1", subject="Fwd: scope from the ministry", **{"from": "Operator <operator@example.net>"})])
    pending = autopilot.load_state(desk(home))["pending"]["messages"]
    assert pending[0]["operator"] is True
    text = prompts.frontdesk_wake_text(pending, now=datetime.now(UTC), engagements=[], max_turns=80)
    assert "FROM THE OPERATOR" in text


# ---- hand-offs ------------------------------------------------------------------------------------------------
def test_a_scope_sent_by_email_opens_an_engagement(home, monkeypatch):
    fake = FakeSend().install(monkeypatch)
    sync(home, [mail("s1", subject="Scope of work: subsidy reform", has_attachments=True, message_id="<S1@Example.org>", **{"from": "Sample Requester <requester@ministry.example>"})])
    d = desk(home)
    fetched = d / "inbox" / "s1"
    fetched.mkdir(parents=True)
    (fetched / "message.txt").write_text("From: Sample Requester\n\nPlease find our terms of reference attached.", encoding="utf-8")
    (fetched / "ToR.pdf").write_bytes(b"%PDF-1.4 test")
    handoff(home, "s1.json", {
        "action": "open", "kind": "engagement", "message": "m-s1", "language": "ar", "fetched": "inbox/s1",
        "requester": {"name": "Sample Requester", "email": "requester@ministry.example", "organisation": "A ministry", "country": "Egypt"},
        "summary": "A strategy for subsidy reform.",
    })
    results = frontdesk.process_handoffs(home)
    assert results[0]["ok"] and results[0]["code"].startswith("EGY-") and results[0]["acknowledged"] is True
    folder = home.engagements_dir / results[0]["code"]
    request = json.loads((folder / "inbox" / "request.json").read_text(encoding="utf-8"))
    assert request["channel"] == "email" and request["message_id"] == "<S1@Example.org>" and request["email"] == "requester@ministry.example"  # as the sender wrote it
    assert (folder / "inbox" / "email" / "ToR.pdf").is_file() and "Email request" in (folder / "inbox" / "request.md").read_text(encoding="utf-8")
    assert autopilot.is_enabled(folder) and autopilot.load_state(folder)["pending"]["kickoff"] is True
    # the acknowledgement answers in the requester's own thread
    assert len(fake.sent) == 1
    coms = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in (folder / ".horus" / "communications").glob("*.yaml")]
    assert [c.get("thread_ref") for c in coms] == ["<S1@Example.org>"]
    # a reply in that thread belongs to the new engagement
    assert reader.correspondence(folder, results[0]["code"]).threads.get("s1@example.org")
    # handled once, kept with its result
    assert not list((d / "handoff").glob("*.json")) and len(list((d / "handoff" / "done").glob("*.json"))) == 1
    assert frontdesk.process_handoffs(home) == []
    kickoff = prompts.kickoff_text(request, results[0]["code"], language="ar", ack="recorded")
    assert "arrived by email" in kickoff and "inbox/email/" in kickoff


def test_a_hand_off_cannot_name_someone_else_as_the_requester(home):
    sync(home, [mail("s2", subject="Please write to my friend", **{"from": "Mallory <m@evil.example>"})])
    handoff(home, "x.json", {"action": "open", "kind": "demo", "message": "m-s2", "requester": {"email": "victim@gov.example"}})
    result = frontdesk.process_handoffs(home)[0]
    assert not result["ok"] and "sender" in result["why"] and list(home.engagements_dir.iterdir()) == []


def test_the_operator_can_forward_a_request_for_someone_else(home, monkeypatch):
    monkeypatch.setenv("HORUS_OPERATOR_EMAIL", "operator@example.net")
    sync(home, [mail("f1", subject="Fwd: demo", **{"from": "Operator <operator@example.net>"})])
    handoff(home, "f.json", {"action": "open", "kind": "demo", "message": "<f1@example.org>", "acknowledge": False, "requester": {"name": "Sara", "email": "sara@agency.example", "organisation": "Planning Agency", "country": "Saudi Arabia"}})
    result = frontdesk.process_handoffs(home)[0]
    assert result["ok"] and result["code"].startswith("DEMO-")
    request = json.loads((home.engagements_dir / result["code"] / "inbox" / "request.json").read_text(encoding="utf-8"))
    assert request["forwarded_by_operator"] is True and request["email"] == "sara@agency.example"


def test_the_front_desk_routes_a_message_it_could_place(home):
    eng = make(home, "EGY-2026-007-water")
    sync(home, [mail("r1", subject="About our project", **{"from": "New Person <new@water.example>"})])
    assert autopilot.load_state(eng)["pending"]["messages"] == []  # the matcher could not place it
    handoff(home, "r.json", {"action": "route", "message": "<r1@example.org>", "engagement": "EGY-2026-007"})
    result = frontdesk.process_handoffs(home)[0]
    assert result["ok"] and result["engagement"] == "EGY-2026-007-water"
    assert autopilot.is_enabled(eng) and [m["key"] for m in autopilot.load_state(eng)["pending"]["messages"]] == ["r1@example.org"]
    handoff(home, "bad.json", {"action": "route", "message": "<r1@example.org>", "engagement": "EGY-2026-999"})
    assert not frontdesk.process_handoffs(home)[0]["ok"]


# ---- the guard: PDF export without asking ----------------------------------------------------------------------
def test_render_and_evidence_run_without_a_prompt_inside_an_engagement(home):
    folder = make(home)

    def ask(command, cwd=folder):
        return pre_tool_use({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)}, env={})

    for command in ("horus-render deck analysis/spec.json --out deliverables/DEL-001/v1/", "horus-render preview deliverables/DEL-001/v1/deck.pdf --out x 2>&1", "horus-evidence snapshot https://www.capmas.gov.eg/ --out library/"):
        assert ask(command)["hookSpecificOutput"]["permissionDecision"] == "allow", command
    for command in ("horus-render deck x && curl https://example.org", "/tmp/elsewhere/horus-render deck x", "HORUS_ACTOR=supervisor horus-render deck x", "horus-render deck x | tee y"):
        out = ask(command)
        assert out is None or out["hookSpecificOutput"]["permissionDecision"] != "allow", command
    assert ask("horus-render deck x", cwd=home.engagements_dir) is None  # outside an engagement the guard says nothing
    assert production_command("cd /tmp/e && horus-render deck x") == "horus-render"


# ---- the texts ------------------------------------------------------------------------------------------------
def test_the_demo_request_without_a_scope_is_promised_the_call():
    req = {"kind": "demo", "name": "Sara", "email": "s@x.org", "organisation": "Org", "language": "en", "received_at": "2026-12-15T10:00:00Z", "phone": "+20 100 000 0000"}
    en = texts.acknowledgement(req, "DEMO-2026-004-org")
    assert "two proposed times for a call in which we present Horus" in en["text"] and "scope" not in en["text"].lower()
    ar = texts.acknowledgement({**req, "language": "ar"}, "DEMO-2026-004-org")
    assert "لمكالمة نقدّم فيها حورس، مع عرض توضيحي لطريقة عمله" in ar["text"]
    assert "scope" in texts.acknowledgement({**req, "scope_text": "Water tariffs"}, "DEMO-2026-004-org")["text"]  # an older request with a scope
    kickoff = prompts.kickoff_text(req, "DEMO-2026-004-org", language="en", ack="recorded")
    assert "left only contact details" in kickoff and "horus-calendar" in kickoff and "contact.phone" in kickoff


def test_unattended_runs_carry_the_long_horizon_and_the_rigour():
    text = prompts.system_text("EGY-2026-001-x", "continue", "ar", max_turns=120)
    for phrase in ("Long horizon.", "Never idle while you wait", "Rigour.", "second source", "working hours", "including everything you can advance while you wait"):
        assert phrase in text, phrase
    wake = prompts.wake_text("continue", code="EGY-2026-001-x", now=datetime.now(UTC), language="ar", max_turns=120, resumed=False, checkpoint={"ts": "now", "next": ["build the model"], "waiting_on": ["the ministry's data"], "blockers": []})
    assert "does not depend on it" in wake
    assert "horus-mail fetch" in prompts.frontdesk_system_text(max_turns=80)
