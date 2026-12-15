"""Save a web page or PDF into the engagement library so a citation can be reproduced.

Two-step flow (the source ID is only known after `create`):
    horus-evidence snapshot fetch <url> [--library library]            → library/incoming/sha256-<prefix>.<ext>, prints hash and access block
    horus-evidence snapshot finalise <hash-prefix> <SRC-id> [--library library] → renames to library/<SRC-id>.<ext>, prints the new path
One-step flow when the ID is already known:
    horus-evidence snapshot <url> <library dir> --id SRC-0022
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from ._http import emit, fail, get, now, sha256


def workspace_dir(rel: str) -> Path:
    """Resolve a relative output folder against the engagement (HORUS_WORKSPACE, else the current
    folder), and refuse to write inside the Horus backend, where the uvw wrapper changes directory."""
    p = Path(rel).expanduser()
    if p.is_absolute():
        return p
    base = Path(os.environ.get("HORUS_WORKSPACE") or os.getcwd())
    if (base / "uvw").exists() and (base / "pyproject.toml").exists():
        sys.exit("This would write inside the Horus backend folder: set HORUS_WORKSPACE to the engagement folder or give an absolute path.")
    return base / p


def _fetch(url: str, library: Path, source_id: str | None) -> dict:
    try:
        response = get(url, accept="*/*", timeout=60)
    except Exception as exc:
        fail(f"fetch failed: {exc}")
    ctype = response.headers.get("content-type", "").split(";")[0].strip()
    ext = ".pdf" if "pdf" in ctype or url.lower().endswith(".pdf") else (".html" if "html" in ctype else ".bin")
    digest = sha256(response.content)
    if source_id:
        target = library / f"{source_id}{ext}"
    else:
        target = library / "incoming" / f"sha256-{digest[7:19]}{ext}"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(response.content)
    title = None
    if ext == ".html":
        m = re.search(r"<title[^>]*>(.*?)</title>", response.text, re.I | re.S)
        title = re.sub(r"\s+", " ", m.group(1)).strip() if m else None
    return {"url": url, "snapshot_path": str(target), "hash": digest, "hash_prefix": digest[7:19], "content_type": ctype, "bytes": len(response.content), "title": title, "access": {"retrieved_at": now(), "snapshot_path": str(target), "hash": digest, "paywalled": False}}


def _finalise(prefix: str, source_id: str, library: Path) -> dict:
    prefix = prefix.replace("sha256:", "").replace("sha256-", "")[:12]
    matches = list((library / "incoming").glob(f"sha256-{prefix}*"))
    if not matches:
        fail(f"no incoming snapshot with hash prefix {prefix}")
    src = matches[0]
    target = library / f"{source_id}{src.suffix}"
    src.rename(target)
    return {"snapshot_path": str(target), "source_id": source_id, "moved_from": str(src)}


def main() -> None:
    argv = sys.argv[1:]
    if argv and argv[0] == "fetch":
        ap = argparse.ArgumentParser(prog="horus-evidence snapshot fetch")
        ap.add_argument("url")
        ap.add_argument("--library", default="library")
        a = ap.parse_args(argv[1:])
        emit(_fetch(a.url, workspace_dir(a.library), None))
        return
    if argv and argv[0] == "finalise":
        ap = argparse.ArgumentParser(prog="horus-evidence snapshot finalise")
        ap.add_argument("hash_prefix")
        ap.add_argument("source_id")
        ap.add_argument("--library", default="library")
        a = ap.parse_args(argv[1:])
        emit(_finalise(a.hash_prefix, a.source_id, workspace_dir(a.library)))
        return
    ap = argparse.ArgumentParser(prog="horus-evidence snapshot")
    ap.add_argument("url")
    ap.add_argument("library")
    ap.add_argument("--id", default=None, help="Source id to use in the file name")
    a = ap.parse_args(argv)
    emit(_fetch(a.url, workspace_dir(a.library), a.id))


if __name__ == "__main__":
    main()
