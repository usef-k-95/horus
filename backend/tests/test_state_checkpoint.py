"""The checkpoint the Principal ends each unattended turn with (SPEC 2.3): optional `wake_at` (ISO 8601 with a UTC
offset, stored in UTC) and `waiting_on` (a list of strings), through the service, the `horus checkpoint` command and
the `checkpoint` MCP tool, and shown in the resume context."""

import json
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from horus_mail.client import MailSettings
from horus_state import server
from horus_state.cli import app
from horus_state.guard import session_start
from horus_state.service import Service
from horus_state.views import render


@pytest.fixture(autouse=True)
def no_real_mail(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to open a real mail connection")

    monkeypatch.setattr("smtplib.SMTP_SSL", refuse)
    monkeypatch.setattr("imaplib.IMAP4_SSL", refuse)
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: MailSettings()))


@pytest.fixture
def svc(tmp_path):
    s = Service(tmp_path, actor="principal", session_id="test")
    s.init_engagement("TST-2026-001", "Test engagement", {"entity": "Ministry of Testing", "country": "EGY"}, supervisors=["sup"])
    return s


def test_the_service_stores_wake_at_in_utc_and_waiting_on_as_a_list(svc):
    event = svc.checkpoint(done=["drafted the kickoff note"], next=["send it"], wake_at="2026-12-14T09:00:00+02:00", waiting_on=["reply to COM-012", "meeting MTG-003"])
    body = event["checkpoint"]
    assert body["wake_at"] == "2026-12-14T07:00:00Z"  # the form the event log stores and the autopilot reads
    assert body["waiting_on"] == ["reply to COM-012", "meeting MTG-003"]
    last = svc.last_checkpoint()
    assert last["checkpoint"]["wake_at"] == "2026-12-14T07:00:00Z" and last["checkpoint"]["waiting_on"] == ["reply to COM-012", "meeting MTG-003"]
    assert svc.engagement()["last_checkpoint"] == event["id"]
    zulu = svc.checkpoint(done=["x"], wake_at=datetime(2026, 12, 15, 6, 30, tzinfo=timezone.utc), waiting_on="the client's data file")
    assert zulu["checkpoint"]["wake_at"] == "2026-12-15T06:30:00Z" and zulu["checkpoint"]["waiting_on"] == ["the client's data file"]


def test_both_fields_are_optional_and_a_time_without_an_offset_is_refused(svc):
    plain = svc.checkpoint(done=["session"])
    assert plain["checkpoint"]["wake_at"] is None and plain["checkpoint"]["waiting_on"] == []
    with pytest.raises(ValidationError) as exc:
        svc.checkpoint(done=["x"], wake_at="2026-12-14T09:00:00")
    assert "UTC offset" in str(exc.value)
    with pytest.raises(ValidationError):
        svc.checkpoint(done=["x"], wake_at="tomorrow morning")


def test_the_command_line_takes_wake_at_and_repeated_waiting_on(svc):
    result = CliRunner().invoke(app, ["checkpoint", "--done", "sent the invitations", "--wake-at", "2026-12-14T09:00:00+02:00", "--waiting-on", "reply to COM-012", "--waiting-on", "meeting MTG-003", "--workspace", str(svc.store.workspace)], env={"HORUS_ACTOR": "principal"})
    assert result.exit_code == 0, result.output
    body = json.loads(result.output)["checkpoint"]
    assert body["wake_at"] == "2026-12-14T07:00:00Z" and body["waiting_on"] == ["reply to COM-012", "meeting MTG-003"]
    bad = CliRunner().invoke(app, ["checkpoint", "--done", "x", "--wake-at", "next week", "--workspace", str(svc.store.workspace)])
    assert bad.exit_code == 1 and bad.output.startswith("error:")


def test_the_mcp_tool_takes_both_fields(svc, monkeypatch):
    monkeypatch.setattr(server, "_service", Service(svc.store.workspace, actor="principal", session_id="test"))
    out = json.loads(server.checkpoint(["interviews booked"], next=["prepare the plans"], wake_at="2026-12-14T07:00:00Z", waiting_on=["the PM's confirmation"]))
    assert out["checkpoint"]["wake_at"] == "2026-12-14T07:00:00Z" and out["checkpoint"]["waiting_on"] == ["the PM's confirmation"]
    error = json.loads(server.checkpoint(["x"], wake_at="2026-12-14 09:00"))
    assert error["error"] == "ValidationError"


def test_the_resume_context_shows_what_the_engagement_waits_on_and_when_it_wakes(svc):
    svc.checkpoint(done=["kickoff note sent"], next=["draft the interview plans"], blockers=["no data yet"], wake_at="2026-12-14T09:00:00+02:00", waiting_on=["reply to COM-012"])
    status = render(svc, "status", {"format": "context"})
    assert "- waiting on: reply to COM-012" in status
    assert "- wake at: 2026-12-14T07:00:00" in status
    assert "- next: draft the interview plans" in status and "- blockers: no data yet" in status
    context = session_start({"cwd": str(svc.store.workspace)}, env={"HORUS_WAKE_REASON": "timer"})
    assert "- waiting on: reply to COM-012" in context and "Wake reason: timer." in context


def test_an_old_checkpoint_without_the_fields_still_renders(svc):
    """Checkpoints written before 0.4 carry neither field."""
    event = svc.checkpoint(done=["old session"], next=["carry on"])
    path = svc.store.root / "events.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    patched = []
    for line in lines:
        data = json.loads(line)
        if data["id"] == event["id"]:
            data["checkpoint"].pop("wake_at", None)
            data["checkpoint"].pop("waiting_on", None)
        patched.append(json.dumps(data))
    path.write_text("\n".join(patched) + "\n", encoding="utf-8")
    status = render(svc, "status", {"format": "context"})
    assert "- next: carry on" in status and "waiting on" not in status and "wake at" not in status
