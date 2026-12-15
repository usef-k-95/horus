#!/usr/bin/env python3
"""Write the Worker script, web/dist/worker.js, from worker-src.js. Works with the system python3 (3.9+).

The site itself is no longer embedded in the script: deploy.py uploads web/dist as Workers Static Assets. This only
stamps the build version (a hash of every file in web/dist and of the runtime) into the script, where
/api/health reports it. web/build.py calls this at the end of every build."""
import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIST = HERE.parent / "dist"
SKIP = {"worker.js"}  # the script itself is not a static asset


def version():
    digest = hashlib.sha256()
    for path in sorted(p for p in DIST.rglob("*") if p.is_file()):
        rel = path.relative_to(DIST).as_posix()
        if rel in SKIP:
            continue
        digest.update(rel.encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    digest.update((HERE / "worker-src.js").read_bytes())
    return digest.hexdigest()[:12]


def build():
    if not (DIST / "index.html").exists():
        sys.exit("web/dist/index.html is missing: run python3 web/build.py first")
    runtime = (HERE / "worker-src.js").read_text(encoding="utf-8")
    token = 'const VERSION = "__VERSION__";'
    if runtime.count(token) != 1:
        sys.exit("worker-src.js must contain exactly one `%s` statement" % token)
    v = version()
    code = runtime.replace(token, 'const VERSION = "%s";' % v, 1)
    out = DIST / "worker.js"
    out.write_text(code, encoding="utf-8")
    print("built web/dist/worker.js (%d bytes, version %s)" % (len(code.encode("utf-8")), v))
    return out


if __name__ == "__main__":
    build()
