"""Horus writes from its own mailbox, never from a person's private account. While the configured sending address is on
a free personal mail service, `horus-mail check` and the status report it, and `horus send` refuses to let an email
leave without the Supervisor's approval; HORUS_ALLOW_PERSONAL_MAILBOX=1 lifts the refusal. The Supervisor approving one
email by hand stays possible. The addresses below cannot exist: Gmail does not allow hyphens or underscores."""

import json
from datetime import datetime, timezone

import pytest
from typer.testing import CliRunner

from horus_mail.cli import app as mail_app
from horus_mail.client import PERSONAL_MAILBOX_PROBLEM, MailSettings, is_personal_address, mask_address
from horus_state import server
from horus_state.cli import app
from horus_state.guard import pre_tool_use
from horus_state.service import Service
from horus_state.views import render

PERSONAL = "no-such_person@gmail.com"
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def no_real_mail(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to open a real mail connection")

    monkeypatch.setattr("smtplib.SMTP_SSL", refuse)
    monkeypatch.setattr("smtplib.SMTP", refuse)
    monkeypatch.setattr("imaplib.IMAP4_SSL", refuse)


def settings(**extra):
    values = {"user": PERSONAL, "app_password": "app-password", "from_name": "Horus", "operator_email": "operator@example.net", "smtp_host": "smtp.example.org"}
    values.update(extra)
    return MailSettings(**values)


@pytest.fixture
def personal(monkeypatch):
    """The mailbox is a personal account and SMTP records instead of sending."""
    sent = []
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: settings()))

    def fake_send(self, to, subject, body, **kwargs):
        sent.append({"to": list(to), "subject": subject, "bcc": list(kwargs.get("bcc") or [])})
        return f"<p-{len(sent)}@example.org>"

    monkeypatch.setattr("horus_mail.client.MailClient.send", fake_send)
    return sent


@pytest.fixture
def svc(tmp_path):
    s = Service(tmp_path, actor="principal", session_id="test")
    s.init_engagement("TST-2026-001", "Test engagement", {"entity": "Ministry of Testing", "country": "EGY"}, supervisors=["sup"], language="en")
    pm = s.create("stakeholders", {"name": "Client PM", "category": "client_pm", "is_client": True, "client_role": "pm", "decision_role": "input", "contact": {"email": "pm@example.gov"}})
    letter = tmp_path / "inbox" / "outbound" / "letter.md"
    letter.parent.mkdir(parents=True, exist_ok=True)
    letter.write_text("Dear Dr Example,\n\nThank you for the terms of reference.\n\nKind regards,\n", encoding="utf-8")
    s.create("communications", {"direction": "outbound", "from": "principal", "to": [pm["id"]], "date": NOW, "subject": "Our reading of your brief", "summary": "reading of the brief", "body_path": "inbox/outbound/letter.md", "classification": "client_pm"})
    return s


def test_free_personal_services_are_recognised_and_company_domains_are_not():
    for address in (PERSONAL, "no-such_person@googlemail.com", "a_@yahoo.co.uk", "a_@hotmail.fr", "a_@outlook.com", "a_@icloud.com", "a_@proton.me"):
        assert is_personal_address(address), address
    for address in ("horus@example.org", "hello@example.org", "pm@example.gov", "not an address", None):
        assert not is_personal_address(address), address
    assert settings().personal_address() == PERSONAL
    assert settings(user="horus@example.org", from_address=PERSONAL).personal_address() == PERSONAL  # a personal From alias counts too
    assert settings(user="horus@example.org", from_address="hello@example.org").personal_address() is None
    assert mask_address(PERSONAL) == "n***@gmail.com"


def test_horus_mail_check_reports_it_in_plain_words_without_writing_the_address(monkeypatch):
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: settings()))
    result = CliRunner().invoke(mail_app, ["check"])
    assert result.exit_code == 4
    assert f"problem: {PERSONAL_MAILBOX_PROBLEM} (it is n***@gmail.com)." in result.output
    assert PERSONAL not in result.output and "ready" not in result.output
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: settings(allow_personal_mailbox=True)))
    allowed = CliRunner().invoke(mail_app, ["check"])
    assert allowed.exit_code == 0 and "warning: Horus writes from a personal address" in allowed.output and allowed.output.rstrip().endswith("ready")
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: settings(user="horus@example.org", from_address="hello@example.org")))
    company = CliRunner().invoke(mail_app, ["check"])
    assert company.exit_code == 0 and "mailbox: horus@example.org  sender: Horus <hello@example.org>" in company.output and "problem" not in company.output


def test_the_setting_is_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("HORUS_MAIL_USER", PERSONAL)
    monkeypatch.setenv("HORUS_ALLOW_PERSONAL_MAILBOX", "1")
    monkeypatch.setattr("horus_mail.client.load_dotenv", lambda **kwargs: None)  # never this machine's backend/.env
    loaded = MailSettings.load()
    assert loaded.personal_address() == PERSONAL and loaded.allow_personal_mailbox is True
    monkeypatch.setenv("HORUS_ALLOW_PERSONAL_MAILBOX", "0")
    assert MailSettings.load().allow_personal_mailbox is False


def test_horus_send_refuses_to_send_on_its_own_from_a_personal_address(svc, personal):
    result = CliRunner().invoke(app, ["send", "COM-001", "--workspace", str(svc.store.workspace)], env={"HORUS_ACTOR": "principal"})
    assert result.exit_code == 1
    assert PERSONAL_MAILBOX_PROBLEM in result.output and "horus send COM-001 --approve" in result.output
    assert PERSONAL not in result.output and personal == []
    assert svc.get("communications", "COM-001")["status"] == "draft"
    via_tool = json.loads(_tool_send(svc))
    assert via_tool["error"] == "SendError" and PERSONAL_MAILBOX_PROBLEM in via_tool["message"]


def test_the_preview_says_the_email_waits_in_the_operators_queue(svc, personal):
    from horus_state import send as sending

    text = sending.render_preview(sending.prepare(svc, "COM-001"))
    assert "this email waits in the operator's queue (horus approvals)" in text and "Approval:    none yet: horus send puts it in the operator's queue" in text
    assert "leaves without approval" not in text and "not needed" not in text


def test_a_refused_email_waits_in_the_supervisors_queue(svc, personal):
    first = CliRunner().invoke(app, ["send", "COM-001", "--workspace", str(svc.store.workspace)], env={"HORUS_ACTOR": "principal"})
    assert "It now waits in the Supervisor's queue as APV-001 (horus approvals)" in first.output
    queued = svc.get("approvals", "APV-001")
    assert queued["status"] == "pending" and (queued["target"]["collection"], queued["target"]["id"]) == ("communications", "COM-001")
    assert queued["autonomy_level_at_request"] == "notify" and "personal address" in queued["note"]
    again = CliRunner().invoke(app, ["send", "COM-001", "--workspace", str(svc.store.workspace)], env={"HORUS_ACTOR": "principal"})
    assert "as APV-001" in again.output and len(svc.list("approvals")) == 1  # asked once, not once per attempt
    listed = CliRunner().invoke(app, ["approvals", "--workspace", str(svc.store.workspace)], env={"HORUS_ACTOR": "supervisor:sup"})
    assert "APV-001" in listed.output and "COM-001" in listed.output
    assert not [i for i in svc.validate() if i.get("severity") == "error"]
    sent = CliRunner().invoke(app, ["send", "COM-001", "--approve", "--workspace", str(svc.store.workspace)], env={"HORUS_ACTOR": "supervisor:sup"})
    assert sent.exit_code == 0, sent.output
    assert svc.get("approvals", "APV-001")["status"] == "approved" and svc.get("communications", "COM-001")["status"] == "sent"
    assert len(personal) == 1


def test_once_the_horus_mailbox_exists_the_queued_email_leaves_as_usual(svc, personal, monkeypatch):
    CliRunner().invoke(app, ["send", "COM-001", "--workspace", str(svc.store.workspace)], env={"HORUS_ACTOR": "principal"})
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: settings(user="horus@example.org", from_address="hello@example.org")))
    result = CliRunner().invoke(app, ["send", "COM-001", "--workspace", str(svc.store.workspace)], env={"HORUS_ACTOR": "principal"})
    assert result.exit_code == 0, result.output
    assert svc.get("approvals", "APV-001")["status"] == "not_required" and len(svc.list("approvals")) == 1


def test_other_problems_are_not_queued(svc, personal):
    svc.update("communications", "COM-001", {"to": ["stranger@example.com"]})
    result = CliRunner().invoke(app, ["send", "COM-001", "--workspace", str(svc.store.workspace)], env={"HORUS_ACTOR": "principal"})
    assert result.exit_code == 1 and "waits in the Supervisor's queue" not in result.output
    assert svc.list("approvals") == []


def _tool_send(svc):
    server._service = Service(svc.store.workspace, actor="principal", session_id="test")
    try:
        return server.send_email("COM-001")
    finally:
        server._service = None


def test_the_supervisor_can_still_approve_one_email(svc, personal):
    result = CliRunner().invoke(app, ["send", "COM-001", "--approve", "--note", "until the mailbox exists", "--workspace", str(svc.store.workspace)], env={"HORUS_ACTOR": "supervisor:sup"})
    assert result.exit_code == 0, result.output
    assert "warning: Horus is set to write from a personal address" in result.output
    record = svc.get("communications", "COM-001")
    apv = svc.get("approvals", record["approval"])
    assert record["status"] == "sent" and apv["status"] == "approved" and apv["decided_by"] == "supervisor:sup"
    assert len(personal) == 1 and personal[0]["bcc"] == ["operator@example.net"]


def test_the_operator_can_lift_the_refusal(svc, personal, monkeypatch):
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: settings(allow_personal_mailbox=True)))
    result = CliRunner().invoke(app, ["send", "COM-001", "--workspace", str(svc.store.workspace)], env={"HORUS_ACTOR": "principal"})
    assert result.exit_code == 0, result.output
    assert svc.get("approvals", svc.get("communications", "COM-001")["approval"])["status"] == "not_required"


def test_the_resume_context_tells_the_principal(svc, personal):
    context = render(svc, "status", {"format": "context"})
    line = next(x for x in context.splitlines() if x.startswith("Mailbox:"))
    assert PERSONAL_MAILBOX_PROBLEM in line and "n***@gmail.com" in line and PERSONAL not in context
    assert "`horus send COM-…` puts each email in the Supervisor's queue" in line and "`horus send COM-… --approve`" in line


def test_setting_the_override_from_a_session_is_the_supervisors_decision(svc):
    payload = {"tool_name": "Bash", "tool_input": {"command": "HORUS_ALLOW_PERSONAL_MAILBOX=1 horus send COM-001"}, "cwd": str(svc.store.workspace)}
    decision = pre_tool_use(payload, env={})["hookSpecificOutput"]
    assert decision["permissionDecision"] == "ask" and "Supervisor's decision" in decision["permissionDecisionReason"]
    exported = {"tool_name": "Bash", "tool_input": {"command": "export HORUS_ALLOW_PERSONAL_MAILBOX=1"}, "cwd": str(svc.store.workspace)}
    assert pre_tool_use(exported, env={})["hookSpecificOutput"]["permissionDecision"] == "ask"
