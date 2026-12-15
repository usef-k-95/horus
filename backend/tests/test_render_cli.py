"""horus_render: the command line and its exit codes (0 passed, 1 a check failed, 2 invalid spec)."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from horus_render.cli import app

EXAMPLES = Path(__file__).resolve().parents[1] / "src" / "horus_render" / "examples"
runner = CliRunner()


def test_static_check_of_an_example_passes():
    result = runner.invoke(app, ["check", str(EXAMPLES / "deck-ar.yaml"), "--static"])
    assert result.exit_code == 0, result.output
    assert "OK" in result.output and "Chrome was not used" in result.output


def test_the_titles_alone_can_be_read_in_order():
    result = runner.invoke(app, ["check", str(EXAMPLES / "deck-en.yaml"), "--static", "--titles"])
    assert result.exit_code == 0, result.output
    lines = [line for line in result.output.splitlines() if line.startswith("  ") and line.strip()[:2].strip().isdigit()]
    assert len(lines) == 32 and "executive_summary" in lines[1], lines[:3]


def test_an_invalid_spec_exits_2_with_a_plain_message(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("kind: deck\nmeta: {title: T}\nslides:\n  - type: exhibit\n    title: A message\n", encoding="utf-8")
    result = runner.invoke(app, ["check", str(bad), "--static"])
    assert result.exit_code == 2
    assert "`exhibit` is required" in (result.output + (result.stderr if result.stderr_bytes else ""))


def test_a_failing_check_exits_1(tmp_path):
    bad = tmp_path / "unsourced.yaml"
    bad.write_text(
        "kind: deck\nlang: en\nmeta: {title: T, date: 2026-12-13}\nslides:\n  - type: cover\n"
        "  - type: exhibit\n    title: Coverage stalled at 18% among small firms\n"
        "    exhibit: {type: bar, title: Coverage, categories: [a, b], series: [{name: s, values: [1, 2]}]}\n",
        encoding="utf-8")
    result = runner.invoke(app, ["check", str(bad), "--static", "--json"])
    assert result.exit_code == 1
    assert '"ok": false' in result.output


def test_types_and_examples_are_listed():
    types = runner.invoke(app, ["types"])
    assert types.exit_code == 0 and "executive_summary" in types.output and "waterfall" in types.output
    examples = runner.invoke(app, ["examples"])
    assert examples.exit_code == 0 and "deck-ar.yaml" in examples.output and "note-en.yaml" in examples.output


def test_brand_check_passes_when_in_sync():
    result = runner.invoke(app, ["brand", "check"])
    assert result.exit_code == 0, result.output


def _lint_module():
    import importlib.util

    path = Path(__file__).resolve().parents[2] / "plugin" / "skills" / "horus-deliverables" / "scripts" / "storyboard_lint.py"
    loaded = importlib.util.spec_from_file_location("storyboard_lint", path)
    module = importlib.util.module_from_spec(loaded)
    loaded.loader.exec_module(module)
    return module


def test_the_storyboard_lint_checks_traceability_against_the_state(tmp_path):
    from horus_render.spec import load_spec

    lint = _lint_module()
    spec = load_spec({"kind": "deck", "lang": "en", "meta": {"title": "T"}, "slides": [
        {"type": "cover"},
        {"type": "exhibit", "title": "Coverage stalled at 18% among small firms",
         "exhibit": {"type": "bar", "title": "Coverage", "categories": ["a", "b"], "series": [{"name": "s", "values": [1, 2]}], "source": "s"}},
        {"type": "exhibit", "title": "Large firms are almost all inside the system already", "evidence": ["EV-1", "EVD-0001"],
         "exhibit": {"type": "bar", "title": "Coverage", "categories": ["a", "b"], "series": [{"name": "s", "values": [1, 2]}], "source": "s"}},
    ]})
    found = lint.traceability(spec, None)
    assert any("cites no" in e for e in found) and any("'EV-1'" in e for e in found), found
    (tmp_path / ".horus" / "evidence").mkdir(parents=True)
    (tmp_path / ".horus" / "evidence" / "EVD-0001.yaml").write_text("id: EVD-0001\nstatus: withdrawn\n", encoding="utf-8")
    found = lint.traceability(spec, lint.state_index(tmp_path))
    assert any("EVD-0001 is withdrawn" in e for e in found) and any("EV-1 is not in the engagement state" in e for e in found), found


def test_horus_render_lint_is_a_command_of_the_engine():
    """Unattended runs may only call `horus-render ...`, so the storyboard lint lives in the engine's CLI."""
    from pathlib import Path

    from typer.testing import CliRunner

    from horus_render.cli import app

    example = Path(__file__).resolve().parents[1] / "src" / "horus_render" / "examples" / "deck-en.yaml"
    result = CliRunner().invoke(app, ["lint", str(example), "--titles"])
    assert result.exit_code == 0, result.output
    assert "Titles alone, in order:" in result.output and "0 error(s)" in result.output
