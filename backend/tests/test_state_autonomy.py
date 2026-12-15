"""Autonomy (SPEC 2.2): the `default` profile lets Horus act without the Supervisor's consent and leaves a
`not_required` approval record for the audit trail; `supervised` keeps the approvals; `shadow` is unchanged.
Rules 5, 8, 12 and 21 under `notify`, the Supervisor's switches (rule 26) and pausing an engagement."""

from datetime import datetime, timezone

import pytest
import yaml
from typer.testing import CliRunner

from horus_mail.client import MailSettings
from horus_state.cli import app
from horus_state.models.records import AUTONOMY_PROFILES, DEFAULT_AUTONOMY, SHADOW_AUTONOMY, SUPERVISED_AUTONOMY, profile_for_levels
from horus_state.rules import RuleViolation
from horus_state.service import Service
from horus_state.views import render

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)
PASS = {"visual": "pass", "logic": "pass", "traceability": "pass", "language": "pass", "sensitivity": "pass"}


@pytest.fixture(autouse=True)
def no_real_mail(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to open a real mail connection")

    monkeypatch.setattr("smtplib.SMTP_SSL", refuse)
    monkeypatch.setattr("smtplib.SMTP", refuse)
    monkeypatch.setattr("imaplib.IMAP4_SSL", refuse)
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: MailSettings()))


@pytest.fixture
def svc(tmp_path):
    s = Service(tmp_path, actor="principal", session_id="test")
    s.init_engagement("TST-2026-001", "Test engagement", {"entity": "Ministry of Testing", "country": "EGY"}, supervisors=["sup"])
    return s


def sup(svc):
    return Service(svc.store.workspace, actor="supervisor:sup", session_id="test")


def approvals(svc, status=None):
    rows = sorted(svc.store.iter_records("approvals"), key=lambda a: a["id"])
    return [a for a in rows if status is None or a.get("status") == status]


def people(svc):
    pm = svc.create("stakeholders", {"name": "Client PM", "category": "client_pm", "is_client": True, "client_role": "pm", "decision_role": "input", "contact": {"email": "pm@example.gov"}})
    sponsor = svc.create("stakeholders", {"name": "Sponsor", "category": "client_decision_maker", "is_client": True, "client_role": "sponsor", "decision_role": "agree"})
    return pm, sponsor


# ---- the tables -------------------------------------------------------------------------------------

def test_the_default_profile_is_exactly_the_contract():
    assert DEFAULT_AUTONOMY == {
        "research_and_analysis": "auto", "state_write": "auto", "deliverable_production": "auto", "interview_plan": "notify",
        "interview_conduct": "auto", "stakeholder_email": "notify", "client_pm_email": "notify", "decision_maker_email": "notify",
        "tier2_release": "notify", "tier0_tier1_release": "notify", "gate_transition": "notify", "gate_meeting": "auto",
        "meeting_scheduling": "notify",
    }


def test_supervised_is_the_old_behaviour_and_shadow_is_kept():
    for klass in ("stakeholder_email", "client_pm_email", "decision_maker_email", "interview_plan", "meeting_scheduling", "tier2_release", "tier0_tier1_release", "gate_transition"):
        assert SUPERVISED_AUTONOMY[klass] == "approve", klass
    assert SUPERVISED_AUTONOMY["gate_meeting"] == "human"
    assert {k: v for k, v in SUPERVISED_AUTONOMY.items() if v == "auto"}.keys() == {"research_and_analysis", "state_write", "deliverable_production", "interview_conduct"}
    assert SHADOW_AUTONOMY["client_pm_email"] == "notify" and SHADOW_AUTONOMY["decision_maker_email"] == "approve" and SHADOW_AUTONOMY["tier0_tier1_release"] == "approve" and SHADOW_AUTONOMY["gate_meeting"] == "auto"
    assert set(AUTONOMY_PROFILES) == {"default", "supervised", "shadow"}
    assert [profile_for_levels(t) for t in (DEFAULT_AUTONOMY, SUPERVISED_AUTONOMY, SHADOW_AUTONOMY)] == ["default", "supervised", "shadow"]
    assert profile_for_levels({**DEFAULT_AUTONOMY, "gate_meeting": "human"}) == "custom"


def test_each_profile_through_horus_settings_autonomy(svc):
    runner = CliRunner()
    ws = str(svc.store.workspace)
    env = {"HORUS_ACTOR": "supervisor:sup"}
    for profile, table in AUTONOMY_PROFILES.items():
        result = runner.invoke(app, ["settings", "autonomy", "--profile", profile, "--workspace", ws], env=env)
        assert result.exit_code == 0, result.output
        saved = svc.engagement()["settings"]["autonomy"]
        assert saved == {"profile": profile, "levels": table}
        assert all(svc.autonomy_level(k) == v for k, v in table.items())
    custom = runner.invoke(app, ["settings", "autonomy", "--set", "gate_meeting=human", "--workspace", ws], env=env)  # shadow plus one change
    assert custom.exit_code == 0 and svc.engagement()["settings"]["autonomy"]["profile"] == "custom"
    assert svc.autonomy_level("gate_meeting") == "human"
    unknown = runner.invoke(app, ["settings", "autonomy", "--profile", "reckless", "--workspace", ws], env=env)
    assert unknown.exit_code == 1 and "unknown autonomy profile" in unknown.output
    refused = runner.invoke(app, ["settings", "autonomy", "--profile", "default", "--workspace", ws], env={"HORUS_ACTOR": "principal"})
    assert refused.exit_code == 1 and "Supervisor" in refused.output


# ---- the Supervisor's switches (rule 26) ---------------------------------------------------------------

def test_only_a_supervisor_changes_what_horus_may_do(svc):
    with pytest.raises(RuleViolation) as exc:
        svc.set_autonomy(profile="shadow")
    assert exc.value.rule == 26
    with pytest.raises(RuleViolation) as exc:
        svc.update("engagement", None, {"settings": {"autonomy": {"levels": {"tier0_tier1_release": "auto"}}}})
    assert exc.value.rule == 26
    with pytest.raises(RuleViolation) as exc:
        svc.update("engagement", None, {"settings": {"email": {"daily_send_cap": 500}}})
    assert exc.value.rule == 26
    svc.update("engagement", None, {"settings": {"email": {"signature": {"ar": "حورس"}}}})  # the signature is Horus's own business
    paused = svc.pause("the Principal stops itself")  # stopping is always allowed
    assert paused["status"] == "paused"
    with pytest.raises(RuleViolation) as exc:
        svc.resume()
    assert exc.value.rule == 26
    assert sup(svc).resume()["status"] == "active"
    sup(svc).update("engagement", None, {"settings": {"email": {"daily_send_cap": 10}}})
    assert svc.engagement()["settings"]["email"]["daily_send_cap"] == 10


# ---- rules under notify -------------------------------------------------------------------------------

def test_rule_12_an_email_marked_sent_leaves_an_audit_record(svc):
    people(svc)
    com = svc.create("communications", {"direction": "outbound", "from": "principal", "to": ["pm@example.gov"], "date": NOW, "subject": "Kickoff", "summary": "Kickoff agenda", "classification": "client_pm"})
    sent = svc.update("communications", com["id"], {"status": "sent", "external_ref": "<m1@horushq.ai>"})
    apv = svc.get("approvals", sent["approval"])
    assert apv["status"] == "not_required" and apv["action_class"] == "client_pm_email" and apv["autonomy_level_at_request"] == "notify"
    assert apv["target"] == {"collection": "communications", "id": com["id"], "version": None}
    assert "operator is told" in apv["note"]
    assert not [i for i in svc.validate() if i["rule"] == 12]


def test_request_approval_at_notify_is_the_audit_record_at_once(svc):
    people(svc)
    com = svc.create("communications", {"direction": "outbound", "from": "principal", "to": ["pm@example.gov"], "date": NOW, "subject": "Kickoff", "summary": "Kickoff agenda", "classification": "client_dm"})
    apv = svc.request_approval({"collection": "communications", "id": com["id"]}, "decision_maker_email", "Kickoff agenda to the minister's office")
    assert apv["status"] == "not_required" and apv["risk_class"] == "high"
    assert svc.get("communications", com["id"])["approval"] == apv["id"]
    assert svc.get("communications", com["id"])["status"] == "draft"  # nothing was decided; the draft is unchanged
    assert svc.pending_approvals() == []


def test_rule_5_a_release_needs_the_audits_and_the_review_but_no_approval(svc):
    d = svc.create("deliverables", {"type": "kickoff_deck", "title": "Kickoff deck", "tier": "T1", "purpose": "Align on approach"})
    (svc.store.workspace / "deliverables" / "deck.pdf").write_bytes(b"%PDF-1.4 test")
    svc.register_version(d["id"], {"pdf": "deliverables/deck.pdf"}, "first cut", {**PASS, "visual": "fail"}, {"resolved": True}, actor="producer:p1")
    with pytest.raises(RuleViolation) as exc:
        svc.release_version(d["id"], 1)
    assert exc.value.rule == 5  # quality rule 5 holds at every level
    svc.register_version(d["id"], {"pdf": "deliverables/deck.pdf"}, "fixed", PASS, {"resolved": False}, actor="producer:p1")
    with pytest.raises(RuleViolation) as exc:
        svc.release_version(d["id"], 2)
    assert exc.value.rule == 5
    svc.register_version(d["id"], {"pdf": "deliverables/deck.pdf"}, "reviewed", PASS, {"resolved": True}, actor="producer:p1")
    released = svc.release_version(d["id"], 3)
    v3 = released["versions"][2]
    apv = svc.get("approvals", v3["approval"])
    assert v3["status"] == "supervisor_approved" and apv["status"] == "not_required" and apv["action_class"] == "tier0_tier1_release" and apv["target"]["version"] == 3
    kickoff_deck = next(c for c in svc.gate_checklist("AP1")["criteria"] if c["rule_id"] == "ap1.kickoff_deck")
    assert kickoff_deck["satisfied"] and kickoff_deck["evidence"] == f"{d['id']} v3"  # a notify release counts for the gate


def test_rule_8_a_gate_passes_on_the_clients_decision_with_an_audit_record_per_gate(svc):
    pm, sponsor = people(svc)
    kickoff = svc.create("meetings", {"kind": "kickoff", "title": "Kickoff", "purpose": "Align", "conduct_mode": "interviewer", "participants": [{"stakeholder": pm["id"], "role": "client"}]})
    with pytest.raises(RuleViolation) as exc:
        svc.set_gate("AP0", "passed")
    assert exc.value.rule == 8  # the client's decision is still required (client checkpoints are unchanged)
    dec = svc.create("decisions", {"kind": "gate", "gate": "AP0", "statement": "Brief confirmed", "made_by": [sponsor["id"]], "forum": kickoff["id"], "date": "2026-12-12", "rationale": "Agreed at kickoff", "status": "confirmed"})
    with pytest.raises(RuleViolation):
        svc.set_gate("AP0", "passed", dec["id"])  # unsatisfied criteria still need an override reason
    eng = svc.set_gate("AP0", "passed", dec["id"], override_reason="test fixture: criteria waived")
    assert eng["gates"]["AP0"]["status"] == "passed"
    audit = [a for a in approvals(svc, "not_required") if a["action_class"] == "gate_transition"]
    assert len(audit) == 1 and "AP0" in audit[0]["summary"] and dec["id"] in audit[0]["summary"]
    dec1 = svc.create("decisions", {"kind": "gate", "gate": "AP1", "statement": "Kickoff done", "made_by": [sponsor["id"]], "forum": kickoff["id"], "date": "2026-12-13", "rationale": "r", "status": "confirmed"})
    svc.update("engagement", None, {"pathway": {"primary": "regulatory"}})
    svc.set_gate("AP1", "passed", dec1["id"], override_reason="test fixture: criteria waived")
    assert len([a for a in approvals(svc, "not_required") if a["action_class"] == "gate_transition"]) == 2


def test_rule_21_horus_joins_with_its_plan_and_gate_meetings_need_no_human(svc):
    pm, _ = people(svc)
    assert svc.autonomy_level("gate_meeting") == "auto"
    m = svc.create("meetings", {"kind": "kickoff", "title": "Kickoff", "purpose": "Align", "conduct_mode": "interviewer", "participants": [{"stakeholder": pm["id"], "role": "client"}], "join_url": "https://meet.google.com/abc-defg-hij", "platform": "meet", "plan": {"objectives": ["Agree the scope"]}})
    with pytest.raises(RuleViolation) as exc:
        svc.update("meetings", m["id"], {"status": "joining"}, actor="meet")
    assert exc.value.rule == 21  # the disclosure script is still required
    svc.update("meetings", m["id"], {"plan": {"disclosure_script": "أنا حورس، مشارك بالذكاء الاصطناعي."}})
    joined = svc.update("meetings", m["id"], {"status": "joining"}, actor="meet")
    apv = svc.get("approvals", joined["plan"]["approval"])
    assert apv["status"] == "not_required" and apv["action_class"] == "interview_plan"
    with pytest.raises(RuleViolation) as exc:
        svc.update("meetings", m["id"], {"status": "in_progress"}, actor="meet")
    assert exc.value.rule == 22  # consent is unchanged


def test_switching_to_supervised_brings_the_approvals_back_at_once(svc):
    people(svc)
    sup(svc).set_autonomy(profile="supervised")
    com = svc.create("communications", {"direction": "outbound", "from": "principal", "to": ["pm@example.gov"], "date": NOW, "subject": "Kickoff", "summary": "Kickoff agenda", "classification": "client_pm"})
    with pytest.raises(RuleViolation) as exc:
        svc.update("communications", com["id"], {"status": "sent"})
    assert exc.value.rule == 12
    apv = svc.request_approval({"collection": "communications", "id": com["id"]}, "client_pm_email", "Kickoff agenda")
    assert apv["status"] == "pending"
    # back to default: the pending request no longer asks anything; it becomes the audit record when the email leaves
    sup(svc).set_autonomy(profile="default")
    sent = svc.update("communications", com["id"], {"status": "sent"})
    assert svc.get("approvals", sent["approval"])["status"] == "not_required"
    assert svc.get("approvals", apv["id"])["status"] == "not_required"


def test_a_paused_engagement_sends_nothing_and_joins_nothing(svc):
    pm, _ = people(svc)
    com = svc.create("communications", {"direction": "outbound", "from": "principal", "to": ["pm@example.gov"], "date": NOW, "subject": "Kickoff", "summary": "Kickoff agenda", "classification": "client_pm"})
    m = svc.create("meetings", {"kind": "interview", "title": "Interview", "purpose": "p", "conduct_mode": "interviewer", "participants": [{"stakeholder": pm["id"], "role": "stakeholder"}], "plan": {"disclosure_script": "I am Horus, an AI participant."}})
    sup(svc).pause("operator review")
    assert "**PAUSED by the Supervisor.**" in render(svc, "status", {})
    with pytest.raises(RuleViolation) as exc:
        svc.update("communications", com["id"], {"status": "sent"})
    assert exc.value.rule == 12
    with pytest.raises(RuleViolation) as exc:
        svc.update("meetings", m["id"], {"status": "joining"}, actor="meet")
    assert exc.value.rule == 21
    svc.create("open_questions", {"question": "What is the baseline?", "raised_by": "principal", "date": "2026-12-13", "owner": "principal", "priority": "P2"})  # work inside the state goes on
    sup(svc).resume()
    assert svc.update("communications", com["id"], {"status": "sent"})["status"] == "sent"


def test_validate_reports_what_left_without_any_approval_record(svc):
    people(svc)
    com = svc.create("communications", {"direction": "outbound", "from": "principal", "to": ["pm@example.gov"], "date": NOW, "subject": "Kickoff", "summary": "Kickoff agenda", "classification": "client_pm"})
    svc.update("communications", com["id"], {"status": "sent"})
    path = svc.store.root / "communications" / f"{com['id']}.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["approval"] = None  # as if the record had been written by hand, around the service
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    issues = [i for i in svc.validate() if i["rule"] == 12]
    assert issues and issues[0]["severity"] == "warning" and issues[0]["id"] == com["id"]


def test_the_approvals_view_lists_the_audit_trail(svc):
    people(svc)
    com = svc.create("communications", {"direction": "outbound", "from": "principal", "to": ["pm@example.gov"], "date": NOW, "subject": "Kickoff", "summary": "Kickoff agenda", "classification": "client_pm"})
    svc.update("communications", com["id"], {"status": "sent"})
    every = CliRunner().invoke(app, ["approvals", "--all", "--workspace", str(svc.store.workspace)])
    assert every.exit_code == 0 and "not_required" in every.output and "client_pm_email" in every.output
    pending = render(svc, "approvals_queue", {})
    assert "not_required" not in pending
    assert "Done without approval in the last 7 days" in render(svc, "status", {"format": "context"})
