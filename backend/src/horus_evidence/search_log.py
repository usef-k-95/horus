"""Search log for a literature review: one entry per search, kept as JSON Lines in the engagement's
analysis/literature/ folder. Each run writes its own file (search-log-<run>.jsonl), so parallel
researchers never write to the same file. Standard library only.

    horus-evidence search-log add --run r-2026-12-13-01 --rq RQ-03 --family academic --source OpenAlex --lang ar \
        --query '"الفاتورة الإلكترونية" AND "الامتثال الضريبي"' --screened 26 --included 4 --new 3 \
        [--method query|browse|backward|forward] [--filters "2015 onward"] [--hits 26] [--read 6] \
        [--src SRC-0041 SRC-0042] [--notes "..."] [--date 2026-12-13] [--dir analysis/literature]
    horus-evidence search-log summary [--rq RQ-03] [--dry 3] [--json] [--dir analysis/literature]
    horus-evidence search-log export  [--run r-2026-12-13-01] [--format json|csv] [--out file] [--dir analysis/literature]
    horus-evidence search-log dedupe  <sources.json | ->

Counts in an entry: screened = results whose title and summary were read; read = documents read in full;
included = results that meet the inclusion rules; new = included sources the ledger did not hold before
this search. Method and reasons: references/literature-review-protocol.md.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import unicodedata
import urllib.parse
from datetime import date, datetime, timezone
from pathlib import Path

FAMILIES = ("academic", "official", "legal", "evaluation", "international", "think_tank", "press")
METHODS = ("query", "browse", "backward", "forward")
FIELDS = ("seq", "date", "logged_at", "run", "rq", "family", "source", "method", "language", "query", "filters",
          "hits", "screened", "read", "included", "new", "sources", "notes")
DEFAULT_DIR = "analysis/literature"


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


def fail(message: str) -> None:
    print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
    sys.exit(1)


def emit(payload) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _count(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a whole number, got {text!r}")
    if value < 0:
        raise argparse.ArgumentTypeError("counts cannot be negative")
    return value


def _n(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


# ---------------------------------------------------------------- reading the log

def load(directory: Path) -> tuple[list[dict], int]:
    """All entries in search order, and the number of lines that could not be read."""
    entries: list[dict] = []
    bad = 0
    for path in sorted(directory.glob("search-log-*.jsonl")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
                if not isinstance(entry, dict):
                    raise ValueError("not a JSON object")
            except ValueError as exc:
                bad += 1
                print(f"warning: {path.name} line {number} skipped ({exc})", file=sys.stderr)
                continue
            entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("date") or ""), str(e.get("logged_at") or ""), str(e.get("run") or ""), _n(e.get("seq"))))
    return entries, bad


def _cell(items: list[dict], dry_needed: int) -> dict:
    """Saturation arithmetic for one research question in one language.

    The closing sequence is everything logged since the last search that found a new source. The yield
    test needs enough different searches in it; citation chasing is closed when it also holds a backward
    and a forward chase. A repeat of the same string in the same place is not a further search, and a
    search that screened nothing is weak evidence, so both are reported for the reader to discount.
    """
    yields = [_n(e.get("new")) for e in items]
    dry = 0
    for value in reversed(yields):
        if value:
            break
        dry += 1
    tail = items[len(items) - dry:] if dry else []
    searches = [e for e in tail if e.get("method") not in ("backward", "forward")]
    distinct = len({(str(e.get("source") or "").casefold(), str(e.get("query") or "")) for e in searches})
    chased = {m: sum(1 for e in tail if e.get("method") == m) for m in ("backward", "forward")}
    searched = [f for f in FAMILIES if any(e.get("family") == f for e in items)]
    return {
        "searches": len(items),
        "yield": yields,
        "methods": [str(e.get("method") or "query") for e in items],
        "closing_sequence": {
            "entries": dry,
            "distinct_searches": distinct,
            "searches_needed": dry_needed,
            "searches_that_screened_nothing": sum(1 for e in searches if not _n(e.get("screened"))),
            "backward_chases": chased["backward"],
            "forward_chases": chased["forward"],
        },
        "yield_test_met": distinct >= dry_needed,
        "citation_chasing_closed": bool(chased["backward"] and chased["forward"]),
        "families_searched": searched,
        "families_not_searched": [f for f in FAMILIES if f not in searched],
    }


def summarise(entries: list[dict], dry_needed: int = 3, bad: int = 0) -> dict:
    by_family_language: dict[tuple[str, str], dict] = {}
    cells: dict[tuple[str, str], list[dict]] = {}
    for e in entries:
        key = (str(e.get("family") or "other"), str(e.get("language") or "?"))
        row = by_family_language.setdefault(key, {"searches": 0, "screened": 0, "read": 0, "included": 0, "new": 0})
        row["searches"] += 1
        for field in ("screened", "read", "included", "new"):
            row[field] += _n(e.get(field))
        cells.setdefault((str(e.get("rq") or "?"), str(e.get("language") or "?")), []).append(e)
    cell_rows = [dict({"rq": rq, "language": lang}, **_cell(items, dry_needed)) for (rq, lang), items in sorted(cells.items())]
    dates = sorted(str(e.get("date")) for e in entries if e.get("date"))
    source_ids = {s for e in entries for s in (e.get("sources") or []) if isinstance(s, str)}
    coverage = {
        "searches": len(entries),
        "runs": sorted({str(e.get("run")) for e in entries if e.get("run")}),
        "research_questions": sorted({str(e.get("rq")) for e in entries if e.get("rq")}),
        "languages": sorted({str(e.get("language")) for e in entries if e.get("language")}),
        "families_searched": [f for f in FAMILIES if any(e.get("family") == f for e in entries)],
        "databases_portals_engines": sorted({str(e.get("source")) for e in entries if e.get("source")}, key=str.casefold),
        "search_dates": {"from": dates[0] if dates else None, "to": dates[-1] if dates else None},
        "results_screened": sum(_n(e.get("screened")) for e in entries),
        "documents_read_in_full": sum(_n(e.get("read")) for e in entries),
        "searches_without_a_read_count": sum(1 for e in entries if e.get("read") is None),
        "new_sources_included": sum(_n(e.get("new")) for e in entries),
        "distinct_source_ids_logged": len(source_ids),
        "citation_chasing_searches": {m: sum(1 for e in entries if e.get("method") == m) for m in ("backward", "forward")},
        "cells": {"total": len(cell_rows),
                  "yield_test_met": sum(1 for c in cell_rows if c["yield_test_met"]),
                  "citation_chasing_closed": sum(1 for c in cell_rows if c["citation_chasing_closed"])},
        "unreadable_lines": bad,
        "from_the_ledger_not_this_log": ["included sources by tier and by language", "duplicates merged",
                                         "documents identified but not obtained"],
    }
    return {
        "by_family_and_language": [dict({"family": f, "language": l}, **row) for (f, l), row in sorted(by_family_language.items())],
        "cells": cell_rows,
        "coverage": coverage,
    }


def render(summary: dict, directory: Path) -> str:
    cov = summary["coverage"]
    out = [f"Search log in {directory}: {cov['searches']} searches, {len(cov['runs'])} runs, "
           f"{cov['search_dates']['from']} to {cov['search_dates']['to']}", ""]
    out.append("By source family and language")
    out.append(f"  {'family':<14} {'lang':<5} {'searches':>8} {'screened':>9} {'read':>6} {'included':>9} {'new':>5}")
    for row in summary["by_family_and_language"]:
        out.append(f"  {row['family']:<14} {row['language']:<5} {row['searches']:>8} {row['screened']:>9} "
                   f"{row['read']:>6} {row['included']:>9} {row['new']:>5}")
    out += ["", "Yield by question and language (new sources per search, in search order; b = backward chase, f = forward chase)"]
    marks = {"backward": "b", "forward": "f"}
    for cell in summary["cells"]:
        closing = cell["closing_sequence"]
        sequence = " ".join(f"{value}{marks.get(method, '')}" for value, method in zip(cell["yield"], cell["methods"]))
        out.append(f"  {cell['rq']} {cell['language']}: {sequence}")
        detail = (f"    since the last new source: different searches {closing['distinct_searches']} (needs {closing['searches_needed']}), "
                  f"backward chases {closing['backward_chases']}, forward chases {closing['forward_chases']}")
        if closing["searches_that_screened_nothing"]:
            detail += f"; searches that screened nothing: {closing['searches_that_screened_nothing']}, check the strings"
        out.append(detail)
        out.append("    yield test " + ("met" if cell["yield_test_met"] else "not met")
                   + "; citation chasing " + ("closed" if cell["citation_chasing_closed"] else "not closed"))
        out.append("    families searched: " + (", ".join(cell["families_searched"]) or "none")
                   + "; not searched: " + (", ".join(cell["families_not_searched"]) or "none"))
    out += ["", "Counts for the coverage statement",
            f"  searches run                 {cov['searches']}",
            f"  source families searched     {len(cov['families_searched'])} of {len(FAMILIES)} ({', '.join(cov['families_searched']) or 'none'})",
            f"  databases, portals, engines  {len(cov['databases_portals_engines'])} ({', '.join(cov['databases_portals_engines']) or 'none'})",
            f"  languages                    {', '.join(cov['languages']) or 'none'}",
            f"  search dates                 {cov['search_dates']['from']} to {cov['search_dates']['to']}",
            f"  results screened             {cov['results_screened']}"]
    read_line = f"  documents read in full       {cov['documents_read_in_full']}"
    if cov["searches_without_a_read_count"]:
        read_line += f" (incomplete: {cov['searches_without_a_read_count']} searches logged no read count)"
    out += [read_line,
            f"  new sources included         {cov['new_sources_included']} (distinct source ids logged: {cov['distinct_source_ids_logged']})",
            f"  citation chasing             backward {cov['citation_chasing_searches']['backward']}, forward {cov['citation_chasing_searches']['forward']}",
            f"  question-language cells      {cov['cells']['total']}; yield test met in {cov['cells']['yield_test_met']}; "
            f"citation chasing closed in {cov['cells']['citation_chasing_closed']}",
            "  from the ledger, not this log: " + "; ".join(cov["from_the_ledger_not_this_log"]),
            "  still a judgement: required families covered, and the known-item check"]
    if cov["unreadable_lines"]:
        out.append(f"  warning: {cov['unreadable_lines']} unreadable lines were skipped")
    return "\n".join(out)


# ---------------------------------------------------------------- commands

def cmd_add(a: argparse.Namespace) -> None:
    run = a.run.split(":", 1)[1] if a.run.startswith("researcher:") else a.run
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", run):
        fail("--run must be a run id such as r-2026-12-13-01 (letters, digits, dot, underscore, hyphen)")
    if not re.fullmatch(r"[a-z]{2,3}", a.lang):
        fail("--lang must be a language code such as ar, en or fr")
    try:
        day = date.fromisoformat(a.date) if a.date else date.today()
    except ValueError:
        fail("--date must be YYYY-MM-DD")
    if not a.query.strip():
        fail("--query is the exact string as run (for citation chasing, the DOI or source id chased from)")
    if a.included > a.screened:
        fail("included cannot exceed screened")
    if a.new > a.included:
        fail("new cannot exceed included")
    if a.read is not None and a.read > a.screened:
        fail("read cannot exceed screened")
    if a.read is not None and a.new > a.read:
        fail("new cannot exceed read: a source is included only after it has been read in full")
    for source_id in a.src:
        if not re.fullmatch(r"SRC-\d{3,}", source_id):
            fail(f"--src takes source ids such as SRC-0041, got {source_id!r}")
    if a.src and len(set(a.src)) != a.included:
        print(f"warning: {len(set(a.src))} source ids given for {a.included} included results", file=sys.stderr)
    directory = Path(a.dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"search-log-{run}.jsonl"
    seq = 1
    if path.exists():
        seq += sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    entry = {
        "seq": seq,
        "date": day.isoformat(),
        "logged_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "run": run,
        "rq": a.rq,
        "family": a.family,
        "source": a.source.strip(),
        "method": a.method,
        "language": a.lang,
        "query": a.query,
        "filters": a.filters,
        "hits": a.hits,
        "screened": a.screened,
        "read": a.read,
        "included": a.included,
        "new": a.new,
        "sources": sorted(set(a.src)),
        "notes": a.notes,
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    entries, _ = load(directory)
    cell = _cell([e for e in entries if e.get("rq") == a.rq and e.get("language") == a.lang], a.dry)
    emit({"logged": entry, "file": str(path),
          "cell": dict({"rq": a.rq, "language": a.lang}, **{k: cell[k] for k in ("searches", "yield", "methods", "closing_sequence", "yield_test_met", "citation_chasing_closed")})})


def cmd_summary(a: argparse.Namespace) -> None:
    directory = Path(a.dir)
    entries, bad = load(directory)
    if a.rq:
        entries = [e for e in entries if e.get("rq") == a.rq]
    if not entries:
        fail(f"no search-log entries found in {directory}" + (f" for {a.rq}" if a.rq else ""))
    summary = summarise(entries, a.dry, bad)
    if a.json:
        emit(summary)
    else:
        print(render(summary, directory))


def cmd_export(a: argparse.Namespace) -> None:
    entries, _ = load(Path(a.dir))
    if a.run:
        run = a.run.split(":", 1)[1] if a.run.startswith("researcher:") else a.run
        entries = [e for e in entries if e.get("run") == run]
    if not entries:
        fail("no search-log entries to export")
    if a.format == "json":
        text = json.dumps(entries, indent=1, ensure_ascii=False) + "\n"
    else:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(FIELDS)
        for e in entries:
            row = []
            for field in FIELDS:
                value = e.get(field)
                row.append(" ".join(value) if isinstance(value, list) else ("" if value is None else value))
            writer.writerow(row)
        text = buffer.getvalue()
    if a.out:
        # The byte-order mark lets spreadsheet programs open Arabic text correctly.
        Path(a.out).write_text(text, encoding="utf-8-sig" if a.format == "csv" else "utf-8")
        emit({"written": a.out, "entries": len(entries), "format": a.format})
    else:
        sys.stdout.write(text)


_ARABIC_MARKS = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_ARABIC_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه", "ک": "ك", "ی": "ي"})


def normalise_title(title: str) -> str:
    """A comparison key that ignores case, punctuation, accents and the usual Arabic spelling variants
    (hamza forms, ta marbuta, alif maqsura, diacritics, tatweel, Arabic-Indic digits)."""
    text = unicodedata.normalize("NFKC", title or "")
    text = _ARABIC_MARKS.sub("", text).translate(_ARABIC_LETTERS)
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    out = []
    for char in text.casefold():
        if char.isdigit():
            out.append(str(unicodedata.digit(char, char)))
        elif char.isalnum():
            out.append(char)
        else:
            out.append(" ")
    return " ".join("".join(out).split())


def normalise_doi(doi: str) -> str:
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", (doi or "").strip().lower())


def normalise_url(url: str) -> str:
    parts = urllib.parse.urlsplit((url or "").strip())
    host = parts.netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    query = "&".join(sorted(q for q in parts.query.split("&") if q and not q.lower().startswith(("utm_", "fbclid", "gclid"))))
    path = urllib.parse.unquote(parts.path).rstrip("/")
    return host + path + ("?" + query if query else "") if host else ""


def _keys(record: dict) -> list[tuple[str, str]]:
    keys = []
    doi = normalise_doi(str(record.get("doi") or ""))
    url = normalise_url(str(record.get("url") or ""))
    if not doi and url.startswith(("doi.org/", "dx.doi.org/")):
        doi = url.split("/", 1)[1].lower()
    if doi:
        keys.append(("doi", doi))
    if url and not url.startswith(("doi.org/", "dx.doi.org/")):
        keys.append(("url", url))
    title = normalise_title(str(record.get("title") or ""))
    if len(title) >= 12:
        keys.append(("title", title))
    return keys


def cmd_dedupe(a: argparse.Namespace) -> None:
    try:
        raw = sys.stdin.read() if a.path == "-" else Path(a.path).read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, ValueError) as exc:
        fail(f"could not read source records: {exc}")
    if isinstance(data, dict):
        data = next((value for value in data.values() if isinstance(value, list)), None)
    if not isinstance(data, list):
        fail("expected a JSON array of source records with id, title and, where known, doi and url")
    records = [r for r in data if isinstance(r, dict) and r.get("status") not in ("superseded", "retracted")]
    parent = list(range(len(records)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen: dict[tuple[str, str], int] = {}
    matched: dict[tuple[int, int], set[str]] = {}
    for index, record in enumerate(records):
        for key in _keys(record):
            if key in seen:
                first, second = find(seen[key]), find(index)
                matched.setdefault((seen[key], index), set()).add(key[0])
                if first != second:
                    parent[second] = first
            else:
                seen[key] = index
    groups: dict[int, list[int]] = {}
    for index in range(len(records)):
        groups.setdefault(find(index), []).append(index)
    duplicates = []
    for members in groups.values():
        if len(members) < 2:
            continue
        kinds = sorted({kind for (i, j), found in matched.items() if i in members and j in members for kind in found})
        duplicates.append({"ids": [str(records[i].get("id") or f"row {i + 1}") for i in members],
                           "matched_on": kinds,
                           "titles": [str(records[i].get("title") or "") for i in members]})
    in_groups = sum(len(g["ids"]) for g in duplicates)
    emit({"records": len(records), "duplicate_groups": duplicates, "records_in_groups": in_groups,
          "distinct_after_merge": len(records) - in_groups + len(duplicates),
          "note": "Candidates only: confirm each group before superseding a record. Translations and working-paper "
                  "versions of one work have different titles and are not detected here."})


def main() -> None:
    parser = argparse.ArgumentParser(prog="horus-evidence search-log", description="Search log for a literature review.")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="append one search to the run's log")
    add.add_argument("--run", required=True, help="researcher run id, or principal")
    add.add_argument("--rq", required=True, help="research question id (RQ-03) or the subject of the run")
    add.add_argument("--family", required=True, choices=FAMILIES + ("other",))
    add.add_argument("--source", required=True, help="database, portal, site or search engine")
    add.add_argument("--lang", required=True, help="language searched: ar, en, ...")
    add.add_argument("--query", required=True, help="the exact string as run")
    add.add_argument("--method", choices=METHODS, default="query")
    add.add_argument("--filters", default=None, help="limits applied: years, language, document type, site")
    add.add_argument("--hits", type=_count, default=None, help="results reported by the source, when it says")
    add.add_argument("--screened", type=_count, required=True)
    add.add_argument("--read", type=_count, default=None)
    add.add_argument("--included", type=_count, required=True)
    add.add_argument("--new", type=_count, required=True)
    add.add_argument("--src", nargs="*", default=[], help="ids of the included sources")
    add.add_argument("--notes", default=None)
    add.add_argument("--date", default=None, help="date of the search, YYYY-MM-DD (default today)")
    add.add_argument("--dry", type=_count, default=3, help="consecutive searches without a new source that the yield test needs")
    add.add_argument("--dir", default=DEFAULT_DIR)
    add.set_defaults(func=cmd_add)

    summary = sub.add_parser("summary", help="counts, yield by question and language, coverage numbers")
    summary.add_argument("--rq", default=None)
    summary.add_argument("--dry", type=_count, default=3)
    summary.add_argument("--json", action="store_true")
    summary.add_argument("--dir", default=DEFAULT_DIR)
    summary.set_defaults(func=cmd_summary)

    export = sub.add_parser("export", help="entries as JSON for content.search_log, or as CSV")
    export.add_argument("--run", default=None)
    export.add_argument("--format", choices=("json", "csv"), default="json")
    export.add_argument("--out", default=None)
    export.add_argument("--dir", default=DEFAULT_DIR)
    export.set_defaults(func=cmd_export)

    dedupe = sub.add_parser("dedupe", help="candidate duplicate sources by DOI, URL and normalised title")
    dedupe.add_argument("path", help="JSON file of source records, or - for standard input")
    dedupe.set_defaults(func=cmd_dedupe)

    args = parser.parse_args()
    if getattr(args, "dir", None):
        args.dir = str(workspace_dir(args.dir))
    args.func(args)


if __name__ == "__main__":
    main()
