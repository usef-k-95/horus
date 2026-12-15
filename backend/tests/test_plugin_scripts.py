"""The plugin's shell launchers (plugin/scripts) run their backend command for the current engagement folder."""
import shutil
import subprocess
from pathlib import Path

PLUGIN_SCRIPTS = Path(__file__).resolve().parents[2] / "plugin" / "scripts"


def test_the_console_launcher_runs_horus_for_the_current_engagement(tmp_path):
    scripts = tmp_path / "plugin" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("horus.sh", "backend-env.sh"):
        shutil.copy(PLUGIN_SCRIPTS / name, scripts / name)
    backend = tmp_path / "backend"
    backend.mkdir()
    uvw = backend / "uvw"  # stands in for the backend's uv wrapper: prints what it was given
    uvw.write_text('#!/bin/sh\nprintf "%s|" "$HORUS_WORKSPACE" "$@"\n', encoding="utf-8")
    uvw.chmod(0o755)
    engagement = tmp_path / "engagement"
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path / "home"), "HORUS_BACKEND_DIR": str(backend), "CLAUDE_PROJECT_DIR": str(engagement)}
    result = subprocess.run(["/bin/sh", str(scripts / "horus.sh"), "status"], capture_output=True, text=True, env=env, timeout=30)
    assert result.returncode == 0, result.stderr  # it was 127: `exec NAME=value command` looks for a command called NAME=value
    assert result.stdout == f"{engagement}|run|--no-sync|horus|status|"
