"""What the `horus` console prints for a few everyday commands: plain words, never a traceback."""
from typer.testing import CliRunner

from horus_state.cli import app
from horus_state.service import Service

PRINCIPAL = {"HORUS_ACTOR": "principal"}


def engagement(tmp_path) -> Service:
    svc = Service(tmp_path, actor="principal", session_id="test")
    svc.init_engagement("TST-2026-001", "Test engagement", {"entity": "Ministry of Testing", "country": "EGY"}, supervisors=["sup"], language="en")
    return svc


def test_a_view_about_one_record_names_the_missing_option(tmp_path):
    engagement(tmp_path)
    for name, param in (("traceability", "deliverable"), ("meeting_plan", "meeting"), ("interview_debrief", "meeting")):
        result = CliRunner().invoke(app, ["view", name, "--workspace", str(tmp_path)], env=PRINCIPAL)
        assert result.exit_code == 2 and not isinstance(result.exception, KeyError), result.output
        assert f"horus view {name} needs -p {param}=<id>" in result.output and "KeyError" not in result.output and "Traceback" not in result.output
    unknown = CliRunner().invoke(app, ["view", "no_such_view", "--workspace", str(tmp_path)], env=PRINCIPAL)
    assert unknown.exit_code == 2 and "unknown view 'no_such_view'" in unknown.output


def test_list_shows_a_stakeholders_name_before_the_job_title(tmp_path):
    engagement(tmp_path).create("stakeholders", {"name": "Omar Example", "title": "Director, Taxpayer Services", "category": "client_pm", "is_client": True, "contact": {"email": "pm@example.gov"}})
    result = CliRunner().invoke(app, ["list", "stakeholders", "--workspace", str(tmp_path)], env=PRINCIPAL)
    assert result.exit_code == 0 and "STK-001" in result.output and "Omar Example (Director, Taxpayer Services)" in result.output


def test_init_takes_the_currency_and_keeps_usd_without_it(tmp_path):
    first, second = tmp_path / "egp", tmp_path / "usd"
    for folder in (first, second):
        folder.mkdir()
    base = ["init", "TST-2026-002", "--name", "Test", "--entity", "Ministry of Testing", "--country", "EGY"]
    egp = CliRunner().invoke(app, base + ["--currency", "egp", "--workspace", str(first)], env=PRINCIPAL)
    assert egp.exit_code == 0 and "currency EGP" in egp.output and Service(first).store.read("engagement")["currency"] == "EGP"
    usd = CliRunner().invoke(app, base + ["--workspace", str(second)], env=PRINCIPAL)
    assert usd.exit_code == 0 and Service(second).store.read("engagement")["currency"] == "USD"
    bad = CliRunner().invoke(app, base + ["--currency", "pounds", "--workspace", str(tmp_path / "bad")], env=PRINCIPAL)
    assert bad.exit_code == 2 and "ISO 4217" in bad.output and not (tmp_path / "bad").exists()
