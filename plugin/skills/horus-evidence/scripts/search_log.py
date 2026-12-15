"""Moved into the Horus backend: run `horus-evidence search-log ...` from the engagement folder.
This file is kept so older instructions still work; it needs the Horus Python."""

import sys

try:
    from horus_evidence.search_log import main
except ImportError:  # pragma: no cover
    sys.exit("Run `horus-evidence search-log ...` instead (this script needs the Horus backend's Python).")

if __name__ == "__main__":
    sys.argv[0] = "horus-evidence search-log"
    main()
