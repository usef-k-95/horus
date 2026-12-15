"""The plugin's hooks (horus_state.guard): what the outbound guard lets through, asks about or refuses under each
autonomy level, what the session-start context says, and the worker's integrity reminder. The scripts themselves are
run as subprocesses only outside an engagement, where they must answer at once and say nothing."""

import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from horus_mail.client import MailSettings
from horus_state.guard import pre_tool_use, session_start, subagent_stop
from horus_state.service import Service

SCRIPTS = Path(__file__).resolve().parents[2] / "plugin" / "hooks" / "scripts"
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)
LETTER = "Dear Dr Example,\n\nThank you for the terms of reference.\n\nKind regards,\n"


@pytest.fixture(autouse=True)
def company_mailbox(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to open a real mail connection")

    monkeypatch.setattr("smtplib.SMTP_SSL", refuse)
    monkeypatch.setattr("smtplib.SMTP", refuse)
    monkeypatch.setattr("imaplib.IMAP4_SSL", refuse)
    settings = MailSettings(user="horus@example.org", app_password="app-password", from_name="Horus", from_address="hello@example.org", operator_email="operator@example.net")
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: settings))


@pytest.fixture
def ws(tmp_path):
    s = Service(tmp_path, actor="principal", session_id="test")
    s.init_engagement("TST-2026-001", "Test engagement", {"entity": "Ministry of Testing", "country": "EGY"}, supervisors=["sup"], language="en")
    pm = s.create("stakeholders", {"name": "Client PM", "category": "client_pm", "is_client": True, "client_role": "pm", "decision_role": "input", "contact": {"email": "pm@example.gov"}})
    letter = tmp_path / "inbox" / "outbound" / "letter.md"
    letter.parent.mkdir(parents=True, exist_ok=True)
    letter.write_text(LETTER, encoding="utf-8")
    s.create("communications", {"direction": "outbound", "from": "principal", "to": [pm["id"]], "date": NOW, "subject": "Our reading of your brief", "summary": "reading", "body_path": "inbox/outbound/letter.md", "classification": "client_pm"})
    return tmp_path


def bash(command, cwd, **extra):
    return {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd), **extra}


def tool(name, arguments, cwd, **extra):
    return {"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": arguments, "cwd": str(cwd), **extra}


def decision(payload):
    out = pre_tool_use(payload, env={})
    return None if out is None else out["hookSpecificOutput"]["permissionDecision"]


def test_ordinary_work_is_never_interrupted(ws):
    for command in ("ls -la", "horus status", "horus send COM-001 --dry-run", "horus-mail inbox --json"):
        assert decision(bash(command, ws)) is None, command
    assert decision(tool("mcp__plugin_horus_horus-state__create", {"collection": "evidence", "record": {}}, ws)) is None


def test_at_notify_horus_sends_without_a_prompt(ws):
    assert decision(bash("horus send COM-001", ws)) == "allow"
    assert decision(tool("mcp__plugin_horus_horus-state__send_email", {"communication_id": "COM-001"}, ws)) == "allow"
    matching = bash("horus-mail send --to pm@example.gov --subject 'Our reading of your brief' --body-file inbox/outbound/letter.md", ws)
    assert decision(matching) == "allow"


def test_the_supervisors_decisions_ask_a_person(ws):
    for command in ("horus send COM-001 --approve", "horus send COM-001 --reject --reason no", "horus resume", "horus settings autonomy --profile supervised", "horus settings email --daily-send-cap 500", "HORUS_ALLOW_PERSONAL_MAILBOX=1 horus send COM-001"):
        assert decision(bash(command, ws)) == "ask", command
    assert decision(tool("mcp__plugin_horus_horus-state__decide_approval", {"approval_id": "APV-001", "decision": "approved"}, ws)) == "ask"


def test_the_operators_console_only_shows_an_email_unless_told_to_decide(ws):
    assert decision(bash("~/Horus/send COM-001", ws)) is None  # it runs `horus send --dry-run`
    assert decision(bash("sh tools/send.sh COM-001", ws)) is None
    for command in ("~/Horus/send COM-001 --approve", "sh tools/send.sh COM-001 --reject --reason no", "bash -c 'horus send COM-001 --approve'"):
        assert decision(bash(command, ws)) == "ask", command


def test_taking_on_the_supervisors_identity_asks_a_person(ws):
    for command in ("export HORUS_ACTOR=supervisor:me", "HORUS_ACTOR=supervisor:me horus send COM-001", "env HORUS_ACTOR='system' horus resume"):
        assert decision(bash(command, ws)) == "ask", command
    assert decision(bash("HORUS_ACTOR=principal horus send COM-001", ws)) in (None, "allow")  # never a question for the Principal


def test_sends_around_the_state_record_ask_a_person(ws):
    assert decision(bash("python3 -c \"import smtplib; smtplib.SMTP_SSL('smtp.example.org').sendmail('a@example.org', ['pm@example.gov'], 'x')\"", ws)) == "ask"
    assert decision(bash("horus-mail send --to someone@example.com --subject x --body-file inbox/outbound/letter.md", ws)) == "ask"
    connector = tool("mcp__claude_ai_Gmail__send_message", {"to": ["pm@example.gov"], "subject": "Our reading of your brief", "body": "..."}, ws)
    assert decision(connector) == "ask"  # a connector sends from its own account, not from the Horus mailbox


def test_workers_and_a_paused_engagement_are_refused(ws):
    worker = bash("horus-mail send --to pm@example.gov --subject 'Our reading of your brief' --body-file inbox/outbound/letter.md", ws, agent_type="horus:researcher", agent_id="a1")
    assert decision(worker) == "deny"
    Service(ws, actor="supervisor:sup").pause(reason="holiday")
    paused = bash("horus-mail send --to pm@example.gov --subject 'Our reading of your brief' --body-file inbox/outbound/letter.md", ws)
    assert decision(paused) == "deny"


def test_under_the_supervised_profile_a_person_confirms_what_leaves(ws):
    Service(ws, actor="supervisor:sup").set_autonomy(profile="supervised")
    matching = bash("horus-mail send --to pm@example.gov --subject 'Our reading of your brief' --body-file inbox/outbound/letter.md", ws)
    assert decision(matching) == "ask"


def test_outside_an_engagement_the_guard_says_nothing(tmp_path_factory):
    elsewhere = tmp_path_factory.mktemp("no-engagement")
    for payload in (bash("horus send COM-001", elsewhere), bash("python3 -c 'import smtplib'", elsewhere), tool("mcp__claude_ai_Gmail__send_message", {"to": ["x@example.com"]}, elsewhere)):
        assert pre_tool_use(payload, env={}) is None


def test_the_session_context_names_language_autonomy_and_mailbox(ws):
    context = session_start({"hook_event_name": "SessionStart", "source": "startup", "cwd": str(ws)}, env={})
    assert context.startswith("# Horus engagement state (resume context)")
    assert "Language: **English** (en)" in context and "Autonomy **default**" in context
    assert "Mailbox: hello@example.org (sender name Horus)" in context and "operator@example.net" not in context


def test_a_worker_hears_about_the_problems_in_what_it_wrote(ws):
    svc = Service(ws, actor="researcher:R1")
    svc.create("sources", {"title": "A public report", "type": "official_statistics", "citation": "Example Institute (2026)", "tier": "B", "tier_rationale": "official statistics", "independence_group": "example-institute", "url": "https://example.org/report"})
    payload = {"hook_event_name": "SubagentStop", "stop_hook_active": False, "agent_type": "horus:researcher", "cwd": str(ws)}
    out = subagent_stop(payload, env={})
    assert out["hookSpecificOutput"]["hookEventName"] == "SubagentStop"
    assert "rule 16 sources/SRC-0001" in out["hookSpecificOutput"]["additionalContext"]
    assert subagent_stop({**payload, "stop_hook_active": True}, env={}) is None  # asked once
    assert subagent_stop({**payload, "agent_type": "horus:analyst"}, env={}) is None  # not what the analyst wrote


@pytest.mark.parametrize("script, payload", [
    ("session-start.sh", {"hook_event_name": "SessionStart", "source": "startup"}),
    ("outbound-guard.sh", {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "horus send COM-001"}}),
    ("outbound-guard.sh", {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "ls"}}),
    ("subagent-validate.sh", {"hook_event_name": "SubagentStop", "stop_hook_active": False, "agent_type": "horus:researcher"}),
])
def test_the_scripts_answer_at_once_outside_an_engagement(tmp_path_factory, script, payload):
    elsewhere = tmp_path_factory.mktemp("no-engagement")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HORUS_", "CLAUDE_"))}
    env.update({"CLAUDE_PROJECT_DIR": str(elsewhere), "HOME": str(elsewhere)})
    started = time.monotonic()
    done = subprocess.run(["sh", str(SCRIPTS / script)], input=json.dumps({**payload, "cwd": str(elsewhere)}), capture_output=True, text=True, cwd=elsewhere, env=env, timeout=30)
    assert done.returncode == 0, done.stderr
    assert time.monotonic() - started < 5
    if script == "session-start.sh":
        assert done.stdout.startswith("Horus plugin loaded. No engagement in this folder.")
    else:
        assert done.stdout.strip() == ""
