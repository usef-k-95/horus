"""horus-evidence: the evidence tools by one plain name (snapshots, the search log, the free data connectors).

Unattended sessions may only call allowed plain-name commands, so these tools live in the backend and the plugin's
scripts are thin wrappers kept for older instructions."""

import importlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from horus_evidence.__main__ import COMMANDS, main

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "plugin" / "skills" / "horus-evidence" / "scripts"


def test_help_lists_every_command(capsys):
    assert main(["--help"]) == 0
    out = capsys.readouterr().out
    for name in ("snapshot", "search-log", "openalex", "worldbank"):
        assert name in out
    assert main([]) == 2
    assert main(["no-such-tool"]) == 2


def test_every_tool_imports_and_has_a_main():
    for module in COMMANDS.values():
        assert callable(importlib.import_module(f"horus_evidence.{module}").main)


def test_search_log_writes_under_the_engagement_and_summarises(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HORUS_WORKSPACE", str(tmp_path))
    args = ["search-log", "add", "--run", "r-01", "--rq", "RQ-01", "--family", "academic", "--source", "OpenAlex",
            "--lang", "ar", "--query", "الفوترة الإلكترونية", "--screened", "20", "--included", "2", "--new", "2"]
    assert main(args) == 0
    log = tmp_path / "analysis" / "literature" / "search-log-r-01.jsonl"
    entry = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert entry["query"] == "الفوترة الإلكترونية" and entry["language"] == "ar"
    capsys.readouterr()
    assert main(["search-log", "summary", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)


def test_snapshot_refuses_to_write_inside_the_backend(monkeypatch, capsys):
    monkeypatch.setenv("HORUS_WORKSPACE", str(ROOT / "backend"))
    assert main(["snapshot", "finalise", "abc123", "SRC-0001"]) == 1
    assert "backend folder" in capsys.readouterr().err


def test_the_plugin_scripts_still_run_as_wrappers():
    env = {k: v for k, v in os.environ.items() if k != "HORUS_WORKSPACE"}
    for script in ("snapshot.py", "search_log.py", "connectors/openalex.py"):
        done = subprocess.run([sys.executable, str(SCRIPTS / script), "--help"], capture_output=True, text=True, env=env, timeout=60)
        assert done.returncode == 0, (script, done.stderr)
        assert "horus-evidence" in done.stdout


def test_the_session_has_a_launcher_by_the_plain_name():
    launcher = ROOT / "plugin" / "hooks" / "bin" / "horus-evidence"
    assert launcher.is_file() and os.access(launcher, os.X_OK)
    assert "horus_evidence" in launcher.read_text()


@pytest.mark.parametrize("name", ["horus-evidence"])
def test_the_autopilot_knows_the_command(name):
    from horus_intake.client import DEFAULT_TOOLS
    from horus_intake.runner import SHIM_COMMANDS
    from horus_intake.shim import FALLBACK_MODULE

    assert name in SHIM_COMMANDS and FALLBACK_MODULE[name] == "horus_evidence"
    assert f"Bash({name}:*)" in DEFAULT_TOOLS
