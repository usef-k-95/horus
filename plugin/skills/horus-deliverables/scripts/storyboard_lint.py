"""Check a storyboard before it is rendered: a wrapper for `horus-render lint` (the logic lives in horus_render.lint).

Usage: horus-render lint <spec.yaml> [--workspace <engagement folder>] [--titles]
Exit status: 0 clean (warnings allowed), 1 an error, 2 the spec is not valid.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    from horus_render.lint import run, state_index, traceability  # noqa: F401  (re-exported for callers of the old script)
except ImportError:  # pragma: no cover
    sys.exit("horus_render is not importable: use `horus-render lint <spec>` instead.")


def main() -> None:
    ap = argparse.ArgumentParser(description="Check a render spec (the storyboard) before rendering.")
    ap.add_argument("spec")
    ap.add_argument("--workspace", default=None, help="The engagement folder, to check ids against the state.")
    ap.add_argument("--titles", action="store_true", help="Print the titles alone, in order.")
    a = ap.parse_args()
    status, lines = run(Path(a.spec), Path(a.workspace) if a.workspace else None, a.titles)
    print("\n".join(lines))
    sys.exit(status)


if __name__ == "__main__":
    main()
