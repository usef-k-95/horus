"""The launcher behind the Horus commands on an unattended session's PATH (see runner.ensure_shims).

`horus`, `horus-mail`, `horus-meet`, `horus-render`, `horus-calendar`, `horus-voice` and `horus-evidence` are small shell files that
call this module with the command's name. It loads the backend settings for that one process (the session itself
never has the keys in its environment), finds the command the same way an installed console script would, and
falls back to `python -m <package>` for a package whose console script is not registered yet."""

from __future__ import annotations

import os
import runpy
import sys

# command -> (package to run with -m when no console script is registered)
FALLBACK_MODULE = {
    "horus": "horus_state.cli",
    "horus-mail": "horus_mail.cli",
    "horus-meet": "horus_meet.cli",
    "horus-render": "horus_render",
    "horus-calendar": "horus_calendar",
    "horus-voice": "horus_voice",
    "horus-evidence": "horus_evidence",
}


def resolve(name: str):
    """The callable of the console script called `name`, or None."""
    try:
        from importlib.metadata import entry_points

        for ep in entry_points(group="console_scripts"):
            if ep.name == name:
                return ep.load()
    except Exception:  # noqa: BLE001
        return None
    return None


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in FALLBACK_MODULE:
        sys.stderr.write("usage: python -m horus_intake.shim <" + "|".join(FALLBACK_MODULE) + "> [arguments]\n")
        return 2
    name, rest = argv[0], argv[1:]
    for key in ("UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV"):
        os.environ.pop(key, None)
    try:
        from dotenv import load_dotenv

        from .client import ENV_FILE

        load_dotenv(ENV_FILE, override=False)
    except Exception:  # noqa: BLE001
        pass
    sys.argv = [name, *rest]
    target = resolve(name)
    if target is not None:
        try:
            import click
            import typer

            named = isinstance(target, (typer.Typer, click.Command))
        except Exception:  # noqa: BLE001
            named = False
        result = target(prog_name=name) if named else target()
        return int(result) if isinstance(result, int) else 0
    module = FALLBACK_MODULE[name]
    try:
        runpy.run_module(module, run_name="__main__", alter_sys=True)
    except ImportError as exc:
        missing = getattr(exc, "name", None) or ""
        if missing.split(".")[0] == module.split(".")[0] or module.split(".")[0] in str(exc):
            sys.stderr.write(f"{name}: this command is not available in the Horus backend yet ({exc})\n")
            return 127
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
