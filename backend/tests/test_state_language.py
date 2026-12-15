"""The engagement's language switch (SPEC 2.1): Arabic by default for new engagements, English on request, and
engagements created before schema 0.4 (English, no language block) staying English. Also the one line that states
the language and its two registers in the status view and in the context injected at session start."""

from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from horus_mail.client import MailSettings
from horus_state import SCHEMA_VERSION
from horus_state.cli import app
from horus_state.guard import session_start
from horus_state.language import describe, engagement_language, is_mostly_arabic, switch_language
from horus_state.models.records import DEFAULT_AUTONOMY, SUPERVISED_AUTONOMY, LanguageSettings
from horus_state.service import Service
from horus_state.store import NotFound, Store
from horus_state.views import render

CLIENT = {"entity": "Ministry of Testing", "country": "EGY"}

# What the 0.2 code wrote for a new engagement (copied from a folder it created; synthetic data). No settings.language,
# no settings.email, English everywhere, and the autonomy table that 0.2 called "default".
OLD_ENGAGEMENT = """\
id: ENG-001
collection: engagement
created_at: &id001 2026-12-13 13:45:03+00:00
updated_at: *id001
created_by: principal
updated_by: principal
session_id: old-format
status: active
confidentiality: client-confidential
created_in_phase: null
tags: []
links: []
notes: null
schema_version: 0.2.0
code: TST-2026-000-old
name: Old-format engagement
client:
  entity: Ministry of Testing
  acronym: null
  country: EGY
  level: national
  sector: null
policy_domain: []
pathway:
  primary: null
  secondary: []
  rationale: null
  classified_in: null
  confirmed_in: null
  revisions: []
languages:
- en
currency: USD
price_base_year: 2026
fiscal_year_start: 01-01
phase: P0
gates:
  AP0: {status: not_ready, passed_in: null, passed_at: null}
  AP1: {status: not_ready, passed_in: null, passed_at: null}
  AP2: {status: not_ready, passed_in: null, passed_at: null}
  AP3: {status: not_ready, passed_in: null, passed_at: null}
  AP4: {status: not_ready, passed_in: null, passed_at: null}
  AP5: {status: not_ready, passed_in: null, passed_at: null}
dates:
  received: 2026-10-28
  started: null
  target_end: null
  closed: null
team:
  supervisors:
  - sup
  principal_model: inherit
  worker_models:
    researcher: sonnet
    researcher_profiles: opus
    analyst: opus
    producer: opus
    interviewer_live: sonnet
    interviewer_debrief: opus
settings:
  autonomy:
    profile: default
    levels:
      research_and_analysis: auto
      state_write: auto
      deliverable_production: auto
      interview_plan: approve
      interview_conduct: auto
      stakeholder_email: approve
      client_pm_email: approve
      decision_maker_email: approve
      tier0_tier1_release: approve
      tier2_release: approve
      gate_transition: approve
      gate_meeting: human
      meeting_scheduling: approve
  meetings:
    default_language: en
    disclosure_jurisdiction: null
    recording_retention: delete_after_verification
    off_record_handling: remove
    providers: {bot: meetstream, stt: provider, tts: elevenlabs}
    latency_target_ms: 3000
    max_duration_min: 90
  evidence:
    grade_floor: B
    two_source_rule: true
  research_budget:
    per_phase:
      P0: {runs: 2, fetches: 40}
      P1: {runs: 4, fetches: 40}
      P2: {runs: 12, fetches: 40}
      P3: {runs: 4, fetches: 40}
      P4: {runs: 6, fetches: 40}
      P5: {runs: 2, fetches: 40}
  default_discount_rate: null
  gate_thresholds:
    ap2_interviews_held_share: 0.7
counters: {}
last_checkpoint: null
workspace:
  inbox: inbox
  library: library
  analysis: analysis
  deliverables: deliverables
  meetings: meetings
"""


@pytest.fixture(autouse=True)
def no_real_mail(monkeypatch):
    """No test here may reach a mail server or read this machine's mail settings."""
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to open a real mail connection")

    monkeypatch.setattr("smtplib.SMTP_SSL", refuse)
    monkeypatch.setattr("smtplib.SMTP", refuse)
    monkeypatch.setattr("imaplib.IMAP4_SSL", refuse)
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: MailSettings()))


def new(tmp_path, **kwargs) -> Service:
    svc = Service(tmp_path, actor="principal", session_id="test")
    svc.init_engagement("TST-2026-001", "Test engagement", CLIENT, supervisors=["sup"], **kwargs)
    return svc


def old_folder(tmp_path) -> Path:
    """An engagement folder exactly as schema 0.2 left it."""
    root = tmp_path / ".horus"
    root.mkdir(parents=True)
    (root / "engagement.yaml").write_text(OLD_ENGAGEMENT, encoding="utf-8")
    (root / "schema.lock").write_text("0.2.0\n", encoding="utf-8")
    (root / "counters.json").write_text("{}", encoding="utf-8")
    Store(tmp_path).scaffold()  # the collection folders; scaffold stamps the lock, so put the old one back
    (root / "schema.lock").write_text("0.2.0\n", encoding="utf-8")
    return tmp_path


# ---- new engagements --------------------------------------------------------------------------------

def test_a_new_engagement_works_in_arabic_under_the_default_profile(tmp_path):
    eng = new(tmp_path).engagement()
    settings = eng["settings"]
    assert settings["language"] == {"primary": "ar", "spoken_variety": "ar-EG", "numerals": "latn"}
    assert eng["languages"] == ["ar"]
    assert settings["meetings"]["default_language"] == "ar"
    assert settings["autonomy"]["profile"] == "default"
    assert settings["autonomy"]["levels"] == DEFAULT_AUTONOMY
    assert settings["email"]["daily_send_cap"] == 50 and settings["email"]["per_recipient_daily_cap"] == 8 and settings["email"]["signature"] == {}
    assert eng["schema_version"] == SCHEMA_VERSION == "0.4.0"
    assert (tmp_path / ".horus" / "schema.lock").read_text().strip() == "0.4.0"
    assert yaml.safe_load((tmp_path / ".horus" / "engagement.yaml").read_text(encoding="utf-8"))["settings"]["language"]["primary"] == "ar"  # written, not only derived


def test_english_on_request_runs_the_whole_engagement_in_english(tmp_path):
    eng = new(tmp_path, language="en").engagement()
    assert eng["settings"]["language"] == {"primary": "en", "spoken_variety": "en", "numerals": "latn"}
    assert eng["languages"] == ["en"] and eng["settings"]["meetings"]["default_language"] == "en"


def test_callers_that_still_pass_languages_keep_working(tmp_path):
    """Before 0.4 the only switch was `languages`; a caller passing ["en"] still gets an English engagement."""
    eng = new(tmp_path, languages=["en"]).engagement()
    assert eng["settings"]["language"]["primary"] == "en" and eng["languages"] == ["en"]
    other = new(tmp_path / "b", languages=["ar-EG", "en"], numerals="arab").engagement()
    assert other["settings"]["language"] == {"primary": "ar", "spoken_variety": "ar-EG", "numerals": "arab"}
    assert other["languages"] == ["ar-EG", "en"]
    with pytest.raises(ValueError):
        new(tmp_path / "c", language="fr")


def test_horus_init_takes_the_language(tmp_path):
    runner = CliRunner()
    result = runner.invoke(app, ["init", "TST-2026-002", "--name", "English engagement", "--entity", "Ministry of Testing", "--country", "EGY", "--language", "en", "--workspace", str(tmp_path / "en")], env={"HORUS_ACTOR": "principal"})
    assert result.exit_code == 0, result.output
    assert "language en" in result.output and "autonomy profile default" in result.output
    assert engagement_language(tmp_path / "en")["primary"] == "en"
    result = runner.invoke(app, ["init", "TST-2026-003", "--name", "Arabic engagement", "--entity", "Ministry of Testing", "--country", "EGY", "--workspace", str(tmp_path / "ar")])
    assert result.exit_code == 0, result.output
    assert engagement_language(tmp_path / "ar") == {"primary": "ar", "spoken_variety": "ar-EG", "numerals": "latn"}
    bad = runner.invoke(app, ["init", "TST-2026-004", "--name", "x", "--entity", "y", "--country", "EGY", "--language", "fr", "--workspace", str(tmp_path / "fr")])
    assert bad.exit_code == 2 and not (tmp_path / "fr" / ".horus" / "engagement.yaml").exists()


# ---- the helper other packages use -------------------------------------------------------------------

def test_engagement_language_accepts_a_service_a_store_a_folder_or_a_record(tmp_path):
    svc = new(tmp_path, language="en")
    expected = {"primary": "en", "spoken_variety": "en", "numerals": "latn"}
    assert engagement_language(svc) == expected
    assert engagement_language(svc.store) == expected
    assert engagement_language(tmp_path) == expected
    assert engagement_language(str(tmp_path)) == expected
    assert engagement_language(svc.engagement()) == expected


def test_engagement_language_without_an_engagement_gives_the_product_default_unless_strict(tmp_path):
    assert engagement_language(tmp_path / "nothing-here") == {"primary": "ar", "spoken_variety": "ar-EG", "numerals": "latn"}
    with pytest.raises(NotFound):
        engagement_language(tmp_path / "nothing-here", strict=True)


# ---- engagements created before 0.4 --------------------------------------------------------------------

def test_an_engagement_from_before_0_4_stays_english_and_works_autonomously(tmp_path):
    folder = old_folder(tmp_path)
    before = (folder / ".horus" / "engagement.yaml").read_text(encoding="utf-8")
    svc = Service(folder, actor="principal", session_id="test")
    eng = svc.engagement()
    assert engagement_language(folder) == {"primary": "en", "spoken_variety": "en", "numerals": "latn"}
    assert eng["languages"] == ["en"] and eng["settings"]["meetings"]["default_language"] == "en"
    # nobody chose the approvals of a table from before the autonomy decision: since 15 Dec 2026 every class held at
    # approve or human takes the default level (Horus sends, releases its PDF decks and leads its meetings itself)
    assert SUPERVISED_AUTONOMY != DEFAULT_AUTONOMY
    assert eng["settings"]["autonomy"]["levels"] == DEFAULT_AUTONOMY
    assert eng["settings"]["autonomy"]["profile"] == "default"
    assert svc.autonomy_level("client_pm_email") == "notify" and svc.autonomy_level("tier2_release") == "notify" and svc.autonomy_level("gate_meeting") == "auto"
    assert eng["settings"]["email"]["daily_send_cap"] == 50
    assert (folder / ".horus" / "engagement.yaml").read_text(encoding="utf-8") == before  # reading rewrites nothing
    # the next write persists the upgraded record
    svc.update("engagement", None, {"notes": "touched"})
    on_disk = yaml.safe_load((folder / ".horus" / "engagement.yaml").read_text(encoding="utf-8"))
    assert on_disk["schema_version"] == "0.4.0" and on_disk["settings"]["language"]["primary"] == "en"
    assert on_disk["settings"]["autonomy"] == {"profile": "default", "levels": DEFAULT_AUTONOMY}
    # and a Supervisor who wants the approvals back keeps them: a choice made at 0.4 or later is never changed
    Service(folder, actor="supervisor:sup", session_id="test").set_autonomy(profile="supervised")
    assert Service(folder, actor="principal").autonomy_level("client_pm_email") == "approve"
    assert (folder / ".horus" / "schema.lock").read_text().strip() == "0.4.0"
    assert render(svc, "status", {}).count("Language: **English** (en)") == 1


def test_an_old_record_with_a_customised_table_keeps_what_it_chose(tmp_path):
    folder = old_folder(tmp_path)
    path = folder / ".horus" / "engagement.yaml"
    path.write_text(OLD_ENGAGEMENT.replace("      research_and_analysis: auto", "      research_and_analysis: notify"), encoding="utf-8")
    eng = Service(folder).engagement()
    levels = eng["settings"]["autonomy"]["levels"]
    assert eng["settings"]["autonomy"]["profile"] == "custom" and levels["research_and_analysis"] == "notify"  # a free level it chose stays
    assert levels["tier0_tier1_release"] == "notify" and levels["client_pm_email"] == "notify"  # the approvals do not


# ---- switching ----------------------------------------------------------------------------------------

def test_switching_language_keeps_the_three_places_coherent(tmp_path):
    svc = new(tmp_path)
    eng = svc.set_language("en")
    assert eng["settings"]["language"] == {"primary": "en", "spoken_variety": "en", "numerals": "latn"}
    assert eng["languages"] == ["en"] and eng["settings"]["meetings"]["default_language"] == "en"
    eng = svc.set_language("ar", numerals="arab")
    assert eng["settings"]["language"] == {"primary": "ar", "spoken_variety": "ar-EG", "numerals": "arab"}
    assert eng["languages"][0] == "ar" and eng["settings"]["meetings"]["default_language"] == "ar"
    with pytest.raises(ValueError):
        switch_language(svc.engagement(), "ar", spoken_variety="en-GB")
    with pytest.raises(ValueError):
        switch_language(svc.engagement(), "de")


def test_horus_settings_language_shows_and_changes_it(tmp_path):
    new(tmp_path)
    runner = CliRunner()
    shown = runner.invoke(app, ["settings", "language", "--workspace", str(tmp_path)])
    assert shown.exit_code == 0 and "primary: ar" in shown.output and "الفصحى المعاصرة" in shown.output
    changed = runner.invoke(app, ["settings", "language", "--primary", "en", "--workspace", str(tmp_path)])
    assert changed.exit_code == 0 and "primary: en" in changed.output
    assert engagement_language(tmp_path)["primary"] == "en"


def test_the_variety_follows_the_primary_language():
    assert LanguageSettings(primary="en").spoken_variety == "en"
    assert LanguageSettings(primary="ar", spoken_variety="en").spoken_variety == "ar-EG"
    assert LanguageSettings(primary="ar", spoken_variety="ar-SA").spoken_variety == "ar-SA"


def test_a_communication_may_depart_from_the_engagement_language(tmp_path):
    svc = new(tmp_path)
    com = svc.create("communications", {"direction": "outbound", "from": "principal", "to": ["a@example.org"], "date": "2026-12-13T10:00:00+00:00", "subject": "Note", "summary": "An English note to a foreign expert", "classification": "stakeholder", "language": "en"})
    assert com["language"] == "en"


# ---- the line every reader sees ------------------------------------------------------------------------

def test_the_status_view_states_the_language_and_both_registers_in_one_line(tmp_path):
    svc = new(tmp_path)
    status = render(svc, "status", {})
    line = next(x for x in status.splitlines() if x.startswith("Language:"))
    assert "**Arabic** (ar)" in line and "الفصحى المعاصرة" in line and "عامية المثقفين" in line and "(ar-EG)" in line and "Western digits (0-9)" in line
    assert "Internal records" in line and "English" in line
    assert "Autonomy **default**" in status
    english = render(new(tmp_path / "en", language="en"), "status", {})
    assert "Language: **English** (en). The whole engagement runs in English only" in english


def test_the_session_start_context_names_language_autonomy_and_mailbox(tmp_path, tmp_path_factory, monkeypatch):
    new(tmp_path)
    monkeypatch.setattr("horus_mail.client.MailSettings.load", classmethod(lambda cls: MailSettings(user="horus@example.org", app_password="x", from_name="Horus", from_address="hello@example.org", operator_email="operator@example.org")))
    context = session_start({"cwd": str(tmp_path), "hook_event_name": "SessionStart", "source": "startup"}, env={})
    assert context.startswith("# Horus engagement state (resume context)")
    assert "Language: **Arabic** (ar)" in context and "عامية المثقفين" in context
    assert "Autonomy **default**: Horus acts without the Supervisor's approval" in context
    assert "Mailbox: hello@example.org (sender name Horus)" in context and "operator@example.org" not in context
    assert "`horus send COM-…`" in context and "`horus-mail inbox`" in context
    empty = session_start({"cwd": str(tmp_path_factory.mktemp("no-engagement"))}, env={})  # a folder inside an engagement belongs to it, so use another
    assert empty.startswith("Horus plugin loaded. No engagement in this folder.")


def test_describe_and_script_detection():
    assert describe({"primary": "ar", "numerals": "arab"}).count("Arabic-Indic digits") == 1
    assert describe(None).startswith("Language: **Arabic** (ar)")
    assert is_mostly_arabic("نرجو التكرم بالاطلاع على المذكرة المرفقة EVD-0142 https://horushq.ai")
    assert not is_mostly_arabic("Please find the note attached, with one word: شكرا")
