"""Schema 0.4: the two new analysis kinds, and what the exported JSON Schema shows other programs."""

import json

import pytest
from typer.testing import CliRunner

from horus_state import SCHEMA_VERSION
from horus_state.cli import app
from horus_state.models.enums import AnalysisKind
from horus_state.service import Service


@pytest.fixture
def svc(tmp_path):
    s = Service(tmp_path, actor="principal", session_id="test")
    s.init_engagement("TST-2026-001", "Test engagement", {"entity": "Ministry of Testing", "country": "EGY"}, supervisors=["sup"])
    return s


@pytest.mark.parametrize("kind", ["stakeholder_scan", "consultation_summary"])
def test_the_new_analysis_kinds_are_accepted(svc, kind):
    record = svc.create("analyses", {"kind": kind, "title": f"The {kind.replace('_', ' ')}", "tags": ["consultation"]})
    assert record["kind"] == kind and svc.get("analyses", record["id"])["kind"] == kind
    assert [a["id"] for a in svc.list("analyses", {"kind": kind})] == [record["id"]]


def test_the_old_way_still_validates(svc):
    record = svc.create("analyses", {"kind": "other", "title": "Stakeholder scan", "tags": ["stakeholder_scan"]})
    assert record["kind"] == "other"


def test_an_unknown_kind_is_refused(svc):
    with pytest.raises(Exception):
        svc.create("analyses", {"kind": "stakeholder_scans", "title": "typo"})


def test_the_exported_schema_shows_the_0_4_fields(tmp_path, svc):
    out = tmp_path / "schemas"
    result = CliRunner().invoke(app, ["schema", "export", "--out", str(out), "--workspace", str(svc.store.workspace)])
    assert result.exit_code == 0, result.output
    text = {path.name: path.read_text(encoding="utf-8") for path in out.glob("*.schema.json")}
    analyses = next(v for k, v in text.items() if k.startswith("analys"))
    assert '"stakeholder_scan"' in analyses and '"consultation_summary"' in analyses
    engagement = json.loads(next(v for k, v in text.items() if k.startswith("engagement")))
    blob = json.dumps(engagement)
    for name in ("LanguageSettings", "EmailSettings", "daily_send_cap", "per_recipient_daily_cap", "spoken_variety", "numerals", "supervised"):
        assert name in blob, name
    communications = next(v for k, v in text.items() if k.startswith("communication"))
    assert '"thread_ref"' in communications and '"language"' in communications
    assert SCHEMA_VERSION == "0.4.0" and svc.store.read("engagement")["schema_version"] == "0.4.0"
    assert set(AnalysisKind.__members__) >= {"stakeholder_scan", "consultation_summary", "other"}
