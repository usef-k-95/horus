"""The intake: request to engagement folder, language, acknowledgement, hand-over to the autopilot. No network, no mailbox."""

import json
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from horus_intake import autopilot, engage, prompts, reader, texts
from horus_intake.client import IntakeSettings
from horus_intake.countries import iso3
from horus_intake.engage import Ledger, derive_code, engagement_name, process, slugify, write_request

REQ = {
    "id": "REQ-20261027-ABC123", "kind": "engagement", "status": "new", "received_at": "2026-12-10T10:00:00Z", "name": "Amina Khalil, Director", "email": "a@gov.eg",
    "organisation": "Ministry of Finance", "country": "Egypt", "scope_text": "SME e-invoicing adoption strategy", "attachment": {"name": "scope.md", "size": 21, "type": "text/markdown"}, "page": "https://horushq.ai/",
}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("HORUS_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("HORUS_NO_NOTIFY", "1")
    monkeypatch.setenv("HORUS_ENGAGEMENTS_DIR", str(tmp_path / "engagements"))


def test_country_codes():
    assert iso3("Egypt") == "EGY" and iso3("Arab Republic of Egypt") == "EGY" and iso3("EGY") == "EGY"
    assert iso3("United Kingdom") == "GBR" and iso3("the UK") == "GBR" and iso3("Kingdom of Saudi Arabia") == "SAU" and iso3("KSA") == "SAU"
    assert iso3("Côte d'Ivoire") == "CIV" and iso3("UAE") == "ARE"
    assert iso3("Narnia") is None and iso3("") is None
    assert iso3("مصر") == "EGY" and iso3("المملكة العربية السعودية") == "SAU" and iso3("الإمارات العربية المتحدة") == "ARE"


def test_slug_and_code(tmp_path):
    assert slugify("Ministry of Finance") == "finance"
    assert slugify("The National Telecom Regulatory Authority") == "telecom-regulatory"
    assert slugify("وزارة المالية") == "finance" and slugify("وزارة التعليم والتخطيط") != "scope"
    req = {"kind": "engagement", "country": "Egypt", "organisation": "Ministry of Finance", "received_at": "2026-10-27T10:00:00Z"}
    assert derive_code(req, tmp_path) == "EGY-2026-001-finance"
    (tmp_path / "EGY-2026-001-finance").mkdir()
    (tmp_path / "TEST-2026-000").mkdir()
    assert derive_code(req, tmp_path) == "EGY-2026-002-finance"
    assert derive_code(dict(req, kind="demo", preferred_week="10 November"), tmp_path) == "DEMO-2026-002-finance"
    assert derive_code(dict(req, country="Narnia"), tmp_path).startswith("INT-2026-")
    assert derive_code(dict(req, country="مصر", organisation="وزارة المالية"), tmp_path) == "EGY-2026-002-finance"


def test_engagement_name():
    assert engagement_name(REQ) == "Ministry of Finance: SME e-invoicing adoption strategy"
    assert engagement_name(dict(REQ, kind="demo", scope_text="", attachment=None)) == "Demo for Ministry of Finance"


# ---- the language ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("value,expected", [(None, "ar"), ("", "ar"), ("ar", "ar"), ("AR", "ar"), ("arabic", "ar"), ("fr", "ar"), ("en", "en"), ("EN", "en"), ("English", "en"), ("en-GB", "en")])
def test_language_mapping(value, expected):
    request = {} if value is None else {"language": value}
    assert texts.request_language(request) == expected


def test_the_engagement_is_opened_in_the_requested_language(tmp_path):
    for value, expected in ((None, "ar"), ("en", "en"), ("ar", "ar")):
        folder = tmp_path / f"e-{value}"
        request = dict(REQ) if value is None else dict(REQ, language=value)
        assert engage.init_engagement(folder, "EGY-2026-001-x", request) == expected
        assert reader.engagement_language(folder) == expected


def test_kickoff_prompt_carries_the_language():
    ar = prompts.kickoff_text(dict(REQ, language="ar"), "EGY-2026-001-finance", language="ar", ack="recorded")
    en = prompts.kickoff_text(dict(REQ, language="en"), "EGY-2026-001-finance", language="en", ack="recorded")
    assert "Arabic" in ar and "Phase 0" in ar and "horus send" in ar
    assert "English" in en and "Arabic on the website" not in en
    assert "No acknowledgement" in prompts.kickoff_text(REQ, "X", language="en", ack="none")


# ---- the acknowledgement --------------------------------------------------------------------------------------------
TODAY = date(2026, 12, 13)  # a Sunday


def test_arabic_acknowledgement():
    ack = texts.acknowledgement(dict(REQ, language="ar"), "EGY-2026-001-finance", scope_file="scope.md", today=TODAY, country="EGY")
    assert ack["language"] == "ar" and "EGY-2026-001-finance" in ack["subject"] and ack["subject"].startswith("وصلنا")
    body = ack["text"]
    assert body.startswith("السادة/") and "تحية طيبة وبعد" in body and "ديسمبر 2026" in body and "scope.md" in body
    assert "فائق الاحترام" in body and body.rstrip().endswith("horushq.ai") and "@" not in body
    assert ack["promised_by"] == "2026-12-14"  # the next working day


def test_english_acknowledgement_and_the_working_week():
    ack = texts.acknowledgement(dict(REQ, language="en"), "EGY-2026-001-finance", scope_file="scope.md", today=TODAY, country="EGY")
    body = ack["text"]
    assert ack["language"] == "en" and ack["subject"] == "We have received your scope of work (ref. EGY-2026-001-finance)"
    assert body.startswith("Dear Amina Khalil,") and "end of Monday 14 December" in body and "reply to this message" in body
    assert "technology company" not in body and "@" not in body and "Kind regards,\n\nHorus" in body
    # Friday and Saturday are the weekend in Egypt: a request on Thursday evening is read on Sunday
    thursday = texts.acknowledgement(REQ, "X", today=date(2026, 12, 10), country="EGY")["promised_by"]
    assert thursday == "2026-12-13"
    assert texts.acknowledgement(REQ, "X", today=date(2026, 12, 10), country="GBR")["promised_by"] == "2026-12-11"


def test_demo_acknowledgement_quotes_the_preferred_week():
    ack = texts.acknowledgement(dict(REQ, kind="demo", language="en", preferred_week="the second week of January"), "DEMO-2026-001-x", today=TODAY, country="EGY")
    assert "second week of January" in ack["text"] and "DEMO-2026-001-x" in ack["subject"] or "DEMO-2026-001-x" in ack["text"]
    arabic = texts.acknowledgement(dict(REQ, kind="demo", language="ar"), "DEMO-2026-001-x", today=TODAY, country="EGY")
    assert arabic["subject"].startswith("طلب العرض")


class FakeSend:
    """Stands in for the state package's sending path: records what would have left, sends nothing."""

    def __init__(self, direct=True, fail=None):
        self.direct, self.fail, self.sent = direct, fail, []

    def install(self, monkeypatch):
        from horus_state import send as sending

        outer = self

        class Prepared:
            direct = outer.direct
            action_class = "client_pm_email"
            level = "notify" if outer.direct else "approve"

        monkeypatch.setattr(sending, "prepare", lambda svc, com_id: Prepared())

        def send_direct(svc, prepared):
            if outer.fail:
                raise RuntimeError(outer.fail)
            outer.sent.append(prepared)
            return {"message_id": "<ack-1@horushq.ai>"}

        monkeypatch.setattr(sending, "send_direct", send_direct)
        return self


def test_the_acknowledgement_goes_through_the_state_sender_and_is_recorded(tmp_path, monkeypatch):
    folder = tmp_path / "EGY-2026-001-finance"
    engage.init_engagement(folder, "EGY-2026-001-finance", REQ)
    fake = FakeSend().install(monkeypatch)
    result = engage.acknowledge(folder, REQ, "EGY-2026-001-finance", today=TODAY)
    assert result["sent"] and result["message_id"] == "<ack-1@horushq.ai>" and result["language"] == "ar" and len(fake.sent) == 1
    receipt = (folder / "inbox" / "acknowledgement-sent.md").read_text(encoding="utf-8")
    assert "<ack-1@horushq.ai>" in receipt and "a@gov.eg" in receipt
    # the Message-ID is what lets the autopilot recognise the reply later
    assert reader.correspondence(folder, "EGY-2026-001-finance").threads.get("<ack-1@horushq.ai>") or "<ack-1@horushq.ai>" in receipt


def test_an_acknowledgement_that_cannot_be_sent_says_why_and_sends_nothing(tmp_path, monkeypatch):
    folder = tmp_path / "EGY-2026-001-finance"
    engage.init_engagement(folder, "EGY-2026-001-finance", REQ)
    FakeSend(fail="mail is not configured").install(monkeypatch)
    result = engage.acknowledge(folder, REQ, "EGY-2026-001-finance", today=TODAY)
    assert not result["sent"] and "not configured" in result["why"]
    assert not (folder / "inbox" / "acknowledgement-sent.md").exists()


def test_a_held_acknowledgement_is_not_sent(tmp_path, monkeypatch):
    folder = tmp_path / "EGY-2026-001-finance"
    engage.init_engagement(folder, "EGY-2026-001-finance", REQ)
    fake = FakeSend(direct=False).install(monkeypatch)
    result = engage.acknowledge(folder, REQ, "EGY-2026-001-finance", today=TODAY)
    assert not result["sent"] and fake.sent == [] and "approval" in result["why"]


# ---- process ----------------------------------------------------------------------------------------------------------
class FakeClient:
    def __init__(self, requests):
        self.requests, self.acks = requests, []

    def pending(self):
        return [r for r in self.requests if r["status"] == "new"]

    def download(self, request_id, dest_dir, fallback_name="scope"):
        dest_dir.mkdir(parents=True, exist_ok=True)
        p = dest_dir / "scope.md"
        p.write_bytes(b"# Terms of reference\n")
        return p

    def ack(self, request_id, status="taken", engagement=None, note=None):
        self.acks.append((request_id, status, engagement))
        for r in self.requests:
            if r["id"] == request_id:
                r["status"] = status
        return {}


def test_process_opens_the_engagement_and_hands_it_to_the_autopilot_without_starting_anything(tmp_path, monkeypatch):
    FakeSend().install(monkeypatch)
    started = []
    monkeypatch.setattr(autopilot.runner, "spawn_supervisor", lambda *a, **k: started.append(a))
    monkeypatch.setattr(autopilot, "start_run", lambda *a, **k: started.append(a))
    req = dict(REQ, language="en")
    client = FakeClient([req])
    settings = IntakeSettings(site_url="https://example.test", token="t", engagements_dir=tmp_path / "engagements")
    ledger = Ledger(tmp_path / "ledger.json")
    result = process(req, client, settings, ledger)
    folder = tmp_path / "engagements" / "EGY-2026-001-finance"
    assert result["code"] == "EGY-2026-001-finance" and Path(result["folder"]) == folder and result["language"] == "en"
    assert (folder / ".horus" / "engagement.yaml").exists() and (folder / "inbox" / "request.json").exists() and (folder / "inbox" / "scope.md").exists()
    assert (folder / "inbox" / "request.md").read_text(encoding="utf-8").startswith("# Website request REQ-20261027-ABC123")
    assert "Language: English" in (folder / "inbox" / "request.md").read_text(encoding="utf-8")
    assert client.acks == [("REQ-20261027-ABC123", "taken", "EGY-2026-001-finance")]
    assert result["acknowledged"] and result["autopilot"]
    assert autopilot.is_enabled(folder) and autopilot.load_state(folder)["pending"]["kickoff"] is True  # waits for the next autopilot pass
    assert started == []  # the intake itself starts no Principal
    again = process(req, client, settings, ledger)  # the same request again is recognised, not re-created
    assert again["skipped"] and len(list((tmp_path / "engagements").iterdir())) == 1


def test_process_with_autostart_off_leaves_the_engagement_switched_off(tmp_path, monkeypatch):
    FakeSend().install(monkeypatch)
    settings = IntakeSettings(site_url="https://example.test", token="t", autostart=False, auto_ack=False, engagements_dir=tmp_path / "engagements")
    result = process(dict(REQ), FakeClient([dict(REQ)]), settings, Ledger(tmp_path / "ledger.json"))
    folder = Path(result["folder"])
    assert not result["acknowledged"] and not result["autopilot"] and not autopilot.is_enabled(folder)
    assert reader.engagement_language(folder) == "ar"  # no language on the request: Arabic


def test_write_request_without_file(tmp_path):
    req = {"id": "REQ-1", "kind": "demo", "received_at": "2026-10-27T10:00:00Z", "name": "N", "email": "e@x.org", "organisation": "Org", "country": "", "preferred_week": "", "scope_text": ""}
    write_request(tmp_path, req, None)
    text = (tmp_path / "inbox" / "request.md").read_text(encoding="utf-8")
    assert "demo request" in text and "(none attached)" in text and "(no scope: a request for a call" in text
    assert "Preferred week" not in text and "Contact number" not in text
    write_request(tmp_path, {**req, "kind": "engagement", "phone": "+20 100 000 0000"}, None)
    text = (tmp_path / "inbox" / "request.md").read_text(encoding="utf-8")
    assert "(no text; see the document)" in text and "- Contact number: +20 100 000 0000" in text


def test_child_processes_of_the_intake_get_the_scrubbed_environment(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setenv("VIRTUAL_ENV", "/some/venv")
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", "/some/venv")
    real = engage.subprocess.run
    monkeypatch.setattr(engage.subprocess, "run", lambda *a, **k: seen.append(k.get("env")) or real(*a, **k))
    folder = tmp_path / "e"
    folder.mkdir()
    engage.git_commit(folder, "x")
    assert seen and all(env is not None and "VIRTUAL_ENV" not in env and "UV_PROJECT_ENVIRONMENT" not in env for env in seen)


# ---- the command line ---------------------------------------------------------------------------------------------------
def cli(*args, input=None):
    from horus_intake.cli import app

    return CliRunner().invoke(app, list(args), input=input)


def test_status_shows_every_existing_engagement_off_and_starts_nothing(tmp_path, monkeypatch):
    for code in ("ARE-2026-002-a", "EGY-2026-001-b"):
        engage.init_engagement(tmp_path / "engagements" / code, code, REQ)
    monkeypatch.setattr(autopilot.runner, "claude_signed_in", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(autopilot, "start_run", lambda *a, **k: pytest.fail("nothing may be started"))
    result = cli("autopilot", "status")
    assert result.exit_code == 0 and "OFF (2)" in result.output and "nothing to do" in result.output
    assert not any(autopilot.is_enabled(f) for f in reader.list_engagements(tmp_path / "engagements"))
    assert cli("autopilot", "run", "EGY-2026-001-b").exit_code == 1  # off: refused
    assert not (tmp_path / "engagements" / "EGY-2026-001-b" / ".horus" / "autopilot").exists()


def test_on_and_off_by_code_and_a_prompt_without_one(tmp_path):
    engage.init_engagement(tmp_path / "engagements" / "EGY-2026-001-b", "EGY-2026-001-b", REQ)
    result = cli("autopilot", "on", "EGY-2026-001")
    assert result.exit_code == 0 and autopilot.is_enabled(tmp_path / "engagements" / "EGY-2026-001-b")
    assert cli("autopilot", "off", "EGY-2026-001-b").exit_code == 0 and not autopilot.is_enabled(tmp_path / "engagements" / "EGY-2026-001-b")
    unknown = cli("autopilot", "on", "NOPE")
    assert unknown.exit_code == 2 and "EGY-2026-001-b" in unknown.output
    assert cli("autopilot", "on").exit_code == 2  # no terminal to ask on: it says what to type, and changes nothing
    assert not autopilot.is_enabled(tmp_path / "engagements" / "EGY-2026-001-b")
    assert cli("autopilot", "pause").exit_code == 0 and autopilot.load_global()["paused"] and cli("autopilot", "resume").exit_code == 0 and not autopilot.load_global()["paused"]
