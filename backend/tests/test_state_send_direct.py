"""`horus send COM-…` without the operator's consent (SPEC 2.2, 2.6): at `auto` or `notify` the email leaves at once,
blind-copied to the operator, with a `not_required` approval as the audit record, the Message-ID and `sent` recorded
and the thread preserved. The safeguards that need no consent: recorded recipients, the daily caps, no second send,
attachments that exist and pass quality rule 5, a paused engagement, workers never sending.

No test reaches a mail server. The SMTP class is a stand-in built on smtplib's own `send_message`, so the envelope
and the bytes recorded are exactly what smtplib would have transmitted (the Bcc header removed)."""

import email
import email.policy
import json
import smtplib
from datetime import datetime, timedelta, timezone

import pytest
from typer.testing import CliRunner

from horus_mail.client import MailSettings
from horus_state import send as sending
from horus_state import server
from horus_state.cli import app
from horus_state.send import SendError, prepare, send_direct
from horus_state.service import Service

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)
PASS = {"visual": "pass", "logic": "pass", "traceability": "pass", "language": "pass", "sensitivity": "pass"}
OPERATOR = "operator@example.net"

LETTER = """Dear Dr Example,

Thank you for the terms of reference. We have read them closely and attach a short note with our reading of the brief.

Could we take 30 minutes this week to agree the scope? Tuesday or Wednesday morning would suit us.

Kind regards,
"""

ARABIC_LETTER = """السيد الدكتور/ مدير المشروع،

تحية طيبة وبعد،

نشكركم على إرسال الشروط المرجعية. نرفق مذكرة موجزة بقراءتنا للتكليف، وتستند إلى الدليل EVD-0142 v2 وإلى منهجية تقييم الأثر التنظيمي (Regulatory Impact Assessment) والتقرير السنوي 2025.

نقترح اجتماعًا مدته 30 دقيقة يوم الثلاثاء 15 ديسمبر 2026، والتفاصيل على https://horushq.ai/ar

وتفضلوا بقبول فائق الاحترام،
"""


class WireSMTP(smtplib.SMTP):
    """smtplib's real `send_message` over a pretend connection: it records the envelope and the transmitted bytes."""

    sent: list = []

    def __init__(self, host="", port=0, timeout=None, **kwargs):
        smtplib.SMTP.__init__(self)  # no host: no connection is opened
        self.asked = (host, port)

    def ehlo_or_helo_if_needed(self):
        return None

    def login(self, user, password, **kwargs):
        assert user == "horus@example.org" and password == "app-password"
        return (235, b"ok")

    def sendmail(self, from_addr, to_addrs, msg, mail_options=(), rcpt_options=()):
        WireSMTP.sent.append({"from": from_addr, "rcpts": list(to_addrs), "raw": msg, "host": self.asked})
        return {}


@pytest.fixture(autouse=True)
def no_real_mail(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to open a real mail connection")

    monkeypatch.setattr("smtplib.SMTP_SSL", refuse)
    monkeypatch.setattr("smtplib.SMTP", refuse)
    monkeypatch.setattr("imaplib.IMAP4_SSL", refuse)
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: MailSettings()))


@pytest.fixture
def wire(monkeypatch):
    """The Horus mailbox configured (a Google Workspace user with an app password and the public alias) and a fake SMTP."""
    WireSMTP.sent = []
    settings = MailSettings(user="horus@example.org", app_password="app-password", from_name="Horus", from_address="hello@example.org", operator_email=OPERATOR, smtp_host="smtp.example.org")
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: settings))
    monkeypatch.setattr("smtplib.SMTP_SSL", WireSMTP)
    return WireSMTP.sent


def parsed(entry) -> email.message.EmailMessage:
    return email.message_from_bytes(entry["raw"], policy=email.policy.default)


@pytest.fixture
def svc(tmp_path):
    s = Service(tmp_path, actor="principal", session_id="test")
    s.init_engagement("TST-2026-001", "Test engagement", {"entity": "Ministry of Testing", "country": "EGY"}, supervisors=["sup"], language="en")
    return s


@pytest.fixture
def arabic(tmp_path):
    s = Service(tmp_path / "ar", actor="principal", session_id="test")
    s.init_engagement("TST-2026-002", "Arabic engagement", {"entity": "Ministry of Testing", "country": "EGY"}, supervisors=["sup"])
    return s


def sup(svc):
    return Service(svc.store.workspace, actor="supervisor:sup", session_id="test")


def person(svc, name="Client PM", address="pm@example.gov", category="client_pm"):
    return svc.create("stakeholders", {"name": name, "category": category, "is_client": True, "client_role": "pm", "decision_role": "input", "contact": {"email": address}})


def outbound(svc, to, *, text=LETTER, subject="Our reading of your brief", name="letter", attachments=(), cc=(), classification="client_pm", **extra):
    path = svc.store.workspace / "inbox" / "outbound" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    record = {"direction": "outbound", "from": "principal", "to": list(to), "cc": list(cc), "date": NOW, "subject": subject, "summary": subject, "body_path": f"inbox/outbound/{name}.md", "attachments": list(attachments), "classification": classification, **extra}
    return svc.create("communications", record)


def horus_send(svc, *args, actor="principal"):
    return CliRunner().invoke(app, ["send", *args, "--workspace", str(svc.store.workspace)], env={"HORUS_ACTOR": actor})


# ---- the direct path ----------------------------------------------------------------------------------

def test_an_email_at_notify_leaves_at_once_with_a_blind_copy_and_an_audit_record(svc, wire):
    pm = person(svc)
    com = outbound(svc, [pm["id"]])
    result = horus_send(svc, com["id"])
    assert result.exit_code == 0, result.output
    assert "no approval needed (client_pm_email is at level notify)" in result.output and "blind copy to the operator: yes" in result.output
    assert len(wire) == 1
    sent = wire[0]
    assert sent["host"] == ("smtp.example.org", 465) and sent["from"] == "hello@example.org"
    assert sorted(sent["rcpts"]) == sorted(["pm@example.gov", OPERATOR])  # the operator is on the envelope ...
    message = parsed(sent)
    assert message["Bcc"] is None and OPERATOR.encode() not in sent["raw"]  # ... and nowhere in what the recipient receives
    assert message["To"] == "pm@example.gov" and message["From"] == "Horus <hello@example.org>" and message["Subject"] == "Our reading of your brief"
    assert message.get_content_type() == "text/plain"  # English stays plain
    record = svc.get("communications", com["id"])
    assert record["status"] == "sent" and record["external_ref"] == message["Message-ID"] and message["Message-ID"].endswith("@example.org>")
    apv = svc.get("approvals", record["approval"])
    assert apv["status"] == "not_required" and apv["autonomy_level_at_request"] == "notify" and apv["action_class"] == "client_pm_email"
    assert apv["requested_by"] == "principal" and "sent without approval" in apv["summary"]
    events = [json.loads(x) for x in (svc.store.root / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(e["record_id"] == com["id"] and "without approval" in (e.get("reason") or "") for e in events)


def test_the_body_is_signed_from_the_settings(svc, wire):
    pm = person(svc)
    outbound(svc, [pm["id"]])
    horus_send(svc, "COM-001")
    text = parsed(wire[0]).get_content().replace("\r\n", "\n")  # the wire carries CRLF line ends
    assert text.rstrip().endswith("Horus\nAI agent for government decision-making\nhello@example.org | example.org")


def test_threading_follows_the_conversation(svc, wire):
    pm = person(svc)
    inbound = svc.create("communications", {"direction": "inbound", "from": "pm@example.gov", "to": ["hello@example.org"], "date": NOW - timedelta(hours=2), "subject": "Terms of reference", "summary": "The PM sends the terms of reference", "classification": "client_pm", "status": "received", "external_ref": "<tor-1@example.gov>"})
    first = outbound(svc, [pm["id"]], subject="Re: Terms of reference")
    assert horus_send(svc, first["id"]).exit_code == 0
    reply = parsed(wire[0])
    assert reply["In-Reply-To"] == "<tor-1@example.gov>" and reply["References"] == "<tor-1@example.gov>"
    assert svc.get("communications", first["id"])["thread_ref"] == inbound["id"]
    second = outbound(svc, [pm["id"]], subject="Re: Terms of reference", name="second")
    assert horus_send(svc, second["id"]).exit_code == 0
    follow = parsed(wire[1])
    first_id = svc.get("communications", first["id"])["external_ref"]
    assert follow["In-Reply-To"] == first_id and follow["References"].split() == ["<tor-1@example.gov>", first_id]
    fresh = outbound(svc, [pm["id"]], subject="A new subject", name="fresh", thread_ref="new")
    assert horus_send(svc, fresh["id"]).exit_code == 0
    assert parsed(wire[2])["In-Reply-To"] is None


# ---- safeguards that need no consent -----------------------------------------------------------------

def test_recipients_must_be_people_recorded_in_the_engagement(svc, wire):
    com = outbound(svc, ["stranger@example.com"])
    result = horus_send(svc, com["id"])
    assert result.exit_code == 1 and "stranger@example.com is not recorded in this engagement" in result.output
    assert wire == [] and svc.get("communications", com["id"])["status"] == "draft"
    person(svc, "A stranger no more", "stranger@example.com", category="private_firm")
    assert horus_send(svc, com["id"]).exit_code == 0 and len(wire) == 1


def test_the_original_requester_and_meeting_participants_count_as_recorded(svc, wire):
    (svc.store.workspace / "inbox").mkdir(exist_ok=True)
    (svc.store.workspace / "inbox" / "request.json").write_text(json.dumps({"email": "Requester@Example.gov", "language": "en"}), encoding="utf-8")
    svc.create("meetings", {"kind": "interview", "title": "Interview", "purpose": "p", "participants": [{"name": "Guest", "role": "stakeholder", "email": "guest@example.org"}]})
    com = outbound(svc, ["requester@example.gov"], cc=["guest@example.org"])
    assert horus_send(svc, com["id"]).exit_code == 0
    assert sorted(wire[0]["rcpts"]) == sorted(["requester@example.gov", "guest@example.org", OPERATOR])


def test_the_daily_cap_per_engagement(svc, wire):
    sup(svc).update("engagement", None, {"settings": {"email": {"daily_send_cap": 2}}})
    pm, other, third = person(svc), person(svc, "Analyst", "analyst@example.gov"), person(svc, "Director", "director@example.gov")
    for i, who in enumerate((pm, other)):
        assert horus_send(svc, outbound(svc, [who["id"]], name=f"l{i}")["id"]).exit_code == 0
    late = outbound(svc, [third["id"]], name="late")
    result = horus_send(svc, late["id"])
    assert result.exit_code == 1 and "the daily send cap is reached: 2 emails" in result.output and "horus settings email --daily-send-cap" in result.output
    assert len(wire) == 2


def test_the_daily_cap_per_recipient(svc, wire):
    sup(svc).update("engagement", None, {"settings": {"email": {"per_recipient_daily_cap": 1}}})
    pm = person(svc)
    assert horus_send(svc, outbound(svc, [pm["id"]], name="a")["id"]).exit_code == 0
    result = horus_send(svc, outbound(svc, [pm["id"]], name="b")["id"])
    assert result.exit_code == 1 and "pm@example.gov has already received 1 emails" in result.output


def test_an_email_already_sent_is_never_sent_again(svc, wire):
    pm = person(svc)
    com = outbound(svc, [pm["id"]])
    assert horus_send(svc, com["id"]).exit_code == 0
    again = horus_send(svc, com["id"])
    assert again.exit_code == 1 and "was already sent" in again.output and "create a new communication" in again.output
    assert len(wire) == 1


def test_notify_without_an_operator_address_is_refused(svc, wire, monkeypatch):
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: MailSettings(user="horus@example.org", app_password="app-password", from_address="hello@example.org", smtp_host="smtp.example.org")))
    pm = person(svc)
    com = outbound(svc, [pm["id"]])
    result = horus_send(svc, com["id"])
    assert result.exit_code == 1 and "HORUS_OPERATOR_EMAIL" in result.output and wire == []


def test_unconfigured_mail_is_a_clear_error(svc, monkeypatch):
    pm = person(svc)
    com = outbound(svc, [pm["id"]])
    result = horus_send(svc, com["id"])
    assert result.exit_code == 1 and "mail is not configured: HORUS_MAIL_USER" in result.output and "~/Horus/configure" in result.output


def test_a_paused_engagement_sends_nothing_and_workers_never_send(svc, wire):
    pm = person(svc)
    com = outbound(svc, [pm["id"]])
    sup(svc).pause("operator review")
    result = horus_send(svc, com["id"])
    assert result.exit_code == 1 and "the engagement is paused" in result.output
    sup(svc).resume()
    with pytest.raises(SendError) as exc:
        send_direct(Service(svc.store.workspace, actor="researcher:r1"), prepare(svc, com["id"]), actor="researcher:r1")
    assert "workers hand their drafts to the Principal" in str(exc.value)
    assert wire == []


def test_a_dry_run_sends_nothing(svc, wire):
    pm = person(svc)
    com = outbound(svc, [pm["id"]])
    shown = horus_send(svc, com["id"], "--dry-run")
    assert shown.exit_code == 0 and "this email leaves without approval, with a blind copy to the operator" in shown.output and "Dry run: nothing sent" in shown.output
    as_json = json.loads(horus_send(svc, com["id"], "--dry-run", "--json").output)
    assert as_json["sent"] is False and as_json["needs_approval"] is False and as_json["problems"] == [] and as_json["level"] == "notify"
    assert wire == [] and svc.get("communications", com["id"])["status"] == "draft"


# ---- attachments ---------------------------------------------------------------------------------------

def deliverable(svc, qa=PASS, resolved=True, title="Kickoff note"):
    d = svc.create("deliverables", {"type": "policy_note", "title": title, "tier": "T2", "purpose": "Attach to the email"})
    folder = svc.store.workspace / "deliverables"
    (folder / "note.pdf").write_bytes(b"%PDF-1.4\n% a test note\n")
    (folder / "note.html").write_text("<html></html>", encoding="utf-8")
    svc.register_version(d["id"], {"html": "deliverables/note.html", "pdf": "deliverables/note.pdf"}, "first cut", qa, {"resolved": resolved}, actor="producer:p1")
    return d


def test_a_deliverable_is_attached_as_its_pdf_and_marked_sent(svc, wire):
    pm = person(svc)
    d = deliverable(svc)
    com = outbound(svc, [pm["id"]], attachments=[d["id"]])
    result = horus_send(svc, com["id"])
    assert result.exit_code == 0, result.output
    message = parsed(wire[0])
    assert message.get_content_type() == "multipart/mixed"
    names = [(p.get_filename(), p.get_content_type()) for p in message.iter_attachments()]
    assert names == [("Kickoff note.pdf", "application/pdf")]
    version = svc.get("deliverables", d["id"])["versions"][0]
    assert version["status"] == "sent" and version["sent_in"] == com["id"]
    assert svc.get("approvals", version["approval"])["status"] == "not_required"


def test_a_deliverable_that_fails_rule_5_does_not_leave(svc, wire):
    pm = person(svc)
    failing = deliverable(svc, qa={**PASS, "logic": "fail"})
    com = outbound(svc, [pm["id"]], attachments=[failing["id"]])
    result = horus_send(svc, com["id"])
    assert result.exit_code == 1 and "has not passed its audits (logic)" in result.output and "rule 5" in result.output
    unreviewed = deliverable(svc, resolved=False, title="Second note")
    com2 = outbound(svc, [pm["id"]], attachments=[unreviewed["id"]], name="second")
    assert "the review is not resolved (rule 5)" in horus_send(svc, com2["id"]).output
    assert wire == []


def test_files_must_exist_inside_the_engagement_folder_and_within_the_size_limit(svc, wire, monkeypatch, tmp_path_factory):
    pm = person(svc)
    outside = tmp_path_factory.mktemp("outside") / "secret.pdf"
    outside.write_bytes(b"%PDF-1.4")
    com = outbound(svc, [pm["id"]], attachments=["deliverables/missing.pdf", str(outside), "STK-001"])
    output = horus_send(svc, com["id"]).output
    assert "'deliverables/missing.pdf' is not a file in the engagement folder" in output
    assert "is outside the engagement folder" in output
    assert "'STK-001' is not a document id" in output
    big = svc.store.workspace / "deliverables" / "annex.pdf"
    big.write_bytes(b"%PDF-1.4" + b"0" * 4096)
    monkeypatch.setattr(sending, "MAX_ATTACHMENT_BYTES", 1024)
    com2 = outbound(svc, [pm["id"]], attachments=["deliverables/annex.pdf"], name="big")
    assert "the limit is" in horus_send(svc, com2["id"]).output
    assert wire == []


# ---- the levels that still ask ----------------------------------------------------------------------------

def test_at_approve_the_command_only_shows_the_email_until_the_supervisor_approves(svc, wire):
    sup(svc).set_autonomy(profile="supervised")
    pm = person(svc)
    com = outbound(svc, [pm["id"]], status="pending_approval")
    svc.request_approval({"collection": "communications", "id": com["id"]}, "client_pm_email", "Send the reading of the brief")
    shown = horus_send(svc, com["id"])
    assert shown.exit_code == 0 and "the Supervisor approves this email before it leaves" in shown.output and "horus send " + com["id"] + " --approve" in shown.output
    assert wire == []
    with pytest.raises(SendError) as exc:
        send_direct(svc, prepare(svc, com["id"]))
    assert "needs the Supervisor's approval" in str(exc.value)
    approved = horus_send(svc, com["id"], "--approve", "--note", "fine", actor="supervisor:sup")
    assert approved.exit_code == 0, approved.output
    record = svc.get("communications", com["id"])
    assert record["status"] == "sent" and svc.get("approvals", record["approval"])["status"] == "approved"
    assert OPERATOR in wire[0]["rcpts"]  # the operator is blind-copied at every level


def test_the_supervisor_can_object_to_an_email_that_has_not_left(svc, wire):
    pm = person(svc)
    com = outbound(svc, [pm["id"]])
    apv = svc.request_approval({"collection": "communications", "id": com["id"]}, "client_pm_email", "Send the reading of the brief")
    assert apv["status"] == "not_required"
    sup(svc).decide_approval(apv["id"], "rejected", note="not this week")
    result = horus_send(svc, com["id"])
    assert result.exit_code == 1 and "the Supervisor turned this email down" in result.output and "not this week" in result.output
    assert wire == []


# ---- Arabic -------------------------------------------------------------------------------------------

def test_an_arabic_email_goes_out_as_right_to_left_html_with_plain_text(arabic, wire):
    pm = person(arabic, "مدير المشروع", "pm@example.gov")
    com = outbound(arabic, [pm["id"]], text=ARABIC_LETTER, subject="قراءتنا للشروط المرجعية EVD-0142")
    result = horus_send(arabic, com["id"])
    assert result.exit_code == 0, result.output
    raw = wire[0]["raw"]
    assert raw.isascii()  # every header and part is encoded for the wire
    message = parsed(wire[0])
    assert message["Subject"] == "قراءتنا للشروط المرجعية EVD-0142"
    assert message.get_content_type() == "multipart/alternative"
    plain, html = message.get_body(("plain",)), message.get_body(("html",))
    assert plain["Content-Transfer-Encoding"] == "base64" and html["Content-Transfer-Encoding"] == "base64"
    markup = html.get_content()
    assert '<html lang="ar" dir="rtl">' in markup and 'dir="rtl"' in markup and "font-family:'Segoe UI', Tahoma, 'Geeza Pro'" in markup
    assert '<span dir="ltr">EVD-0142 v2</span>' in markup and '<span dir="ltr">(Regulatory Impact Assessment)</span>' in markup and '<a href="https://horushq.ai/ar" dir="ltr">https://horushq.ai/ar</a>' in markup
    assert "حورس" in markup and "وكيل ذكاء اصطناعي لدعم اتخاذ القرار الحكومي" in markup  # the signature block
    text = plain.get_content()
    # plain text: only the runs that would scramble are isolated (a space inside, brackets); single tokens, numbers and links stay bare
    assert "\u2066EVD-0142 v2\u2069" in text and "\u2066(Regulatory Impact Assessment)\u2069" in text
    assert "السنوي 2025" in text and "\u2066https" not in text and "https://horushq.ai/ar" in text


def test_an_arabic_engagement_refuses_an_english_letter_unless_the_record_says_so(arabic, wire):
    pm = person(arabic, "Foreign expert", "expert@example.org", category="academia_or_think_tank")
    com = outbound(arabic, [pm["id"]], classification="stakeholder")
    result = horus_send(arabic, com["id"])
    assert result.exit_code == 1 and "this engagement writes to people in Arabic" in result.output
    arabic.update("communications", com["id"], {"language": "en"})
    assert horus_send(arabic, com["id"]).exit_code == 0
    assert parsed(wire[0]).get_content_type() == "text/plain"


# ---- the MCP tool --------------------------------------------------------------------------------------

def test_the_send_email_tool_takes_the_same_path(svc, wire, monkeypatch):
    pm = person(svc)
    com = outbound(svc, [pm["id"]])
    monkeypatch.setattr(server, "_service", Service(svc.store.workspace, actor="principal", session_id="test"))
    preview = json.loads(server.send_email(com["id"], dry_run=True))
    assert preview["dry_run"] is True and preview["needs_approval"] is False and wire == []
    sent = json.loads(server.send_email(com["id"]))
    assert sent["sent"] is True and sent["bcc_operator"] is True and sent["approval_status"] == "not_required" and len(wire) == 1
    again = json.loads(server.send_email(com["id"]))
    assert again["error"] == "SendError" and "already sent" in again["message"]
