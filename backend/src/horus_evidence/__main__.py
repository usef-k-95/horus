"""horus-evidence: the evidence tools by one plain name, run from the engagement folder.

  horus-evidence snapshot fetch <url>               save a page or PDF under library/incoming/ with its hash
  horus-evidence snapshot finalise <hash> <SRC-id>  rename it to library/<SRC-id>.<ext>
  horus-evidence snapshot <url> library --id <SRC-id>   both steps when the source ID is known
  horus-evidence search-log add|summary|export|dedupe ...   the literature search log
  horus-evidence worldbank|imf|oecd|crossref|gdelt|openalex ...   free data and literature connectors

Relative folders resolve against HORUS_WORKSPACE, else the current folder. Exit status: that of the tool.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

COMMANDS = {
    "snapshot": "snapshot",
    "search-log": "search_log",
    "worldbank": "connectors.worldbank",
    "imf": "connectors.imf",
    "oecd": "connectors.oecd",
    "crossref": "connectors.crossref",
    "gdelt": "connectors.gdelt",
    "openalex": "connectors.openalex",
}
# the one backend setting these tools read; nothing else from the backend's .env enters this process
SETTINGS = ("OPENALEX_API_KEY",)
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def _settings() -> None:
    missing = [name for name in SETTINGS if not os.environ.get(name)]
    if not missing or not ENV_FILE.is_file():
        return
    try:
        from dotenv import dotenv_values

        values = dotenv_values(ENV_FILE)
    except Exception:  # noqa: BLE001
        return
    for name in missing:
        if values.get(name):
            os.environ[name] = values[name]


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        sys.stdout.write(__doc__)
        return 0 if argv else 2
    name, rest = argv[0], argv[1:]
    if name not in COMMANDS:
        sys.stderr.write(f"horus-evidence: unknown command {name!r}; one of: {', '.join(COMMANDS)}\n")
        return 2
    _settings()
    module = importlib.import_module(f"horus_evidence.{COMMANDS[name]}")
    sys.argv = [f"horus-evidence {name}", *rest]
    try:
        module.main()
    except SystemExit as exc:
        if exc.code is None or isinstance(exc.code, int):
            return exc.code or 0
        sys.stderr.write(f"{exc.code}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
