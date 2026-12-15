"""Moved into the Horus backend: run `horus-evidence oecd ...` from the engagement folder.
This file is kept so older instructions still work; it needs the Horus Python."""

import sys

try:
    from horus_evidence.connectors.oecd import main
except ImportError:  # pragma: no cover
    sys.exit("Run `horus-evidence oecd ...` instead (this script needs the Horus backend's Python).")

if __name__ == "__main__":
    sys.argv[0] = "horus-evidence oecd"
    main()
