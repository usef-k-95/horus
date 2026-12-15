"""OpenAlex works search and citation chasing.

    horus-evidence openalex "<query>" [--n 10] [--from-year 2015] [--lang ar] [--sort cited|relevance|recent] [--page 1]
    horus-evidence openalex --cites <DOI or W id> [--n 25] [--from-year 2020] [--lang ar]    forward: works that cite it
    horus-evidence openalex --references <DOI or W id> [--n 50]                              backward: works it cites

The output carries the total hits and a ready block for `horus-evidence search-log add`. OpenAlex answers without a key
on a small daily allowance shared by everyone on the network; set OPENALEX_API_KEY (a free key) for more.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from .._http import emit, fail, get, now

API = "https://api.openalex.org/works"
SORTS = {"cited": "cited_by_count:desc", "relevance": "relevance_score:desc", "recent": "publication_date:desc"}
FIELDS = "id,doi,title,publication_year,language,type,cited_by_count,is_retracted,primary_location,authorships,open_access"


def _call(url: str, params: dict) -> dict:
    key = os.environ.get("OPENALEX_API_KEY")
    # OpenAlex documents the key as the api_key query parameter. It is added only to the request
    # sent, never to the parameters echoed in the output, and it is removed from any error message.
    sent = {**params, "api_key": key} if key else params
    try:
        return get(url, sent).json()
    except Exception as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status == 404:
            fail("not in OpenAlex: check the DOI, or chase this source by hand from its reference list")
        if status == 429:
            fail("OpenAlex allowance or rate limit reached (HTTP 429): retry later, or set OPENALEX_API_KEY")
        message = str(exc).replace(key, "[key withheld]") if key else str(exc)
        fail(f"OpenAlex request failed: {message}")


def _seed(ref: str) -> dict:
    """Resolve a DOI or an OpenAlex work id to the work that citation chasing starts from."""
    ref = ref.strip()
    found = re.search(r"W\d+$", ref)
    if found and "doi.org" not in ref and not ref.startswith("10."):
        target = found.group(0)
    else:
        target = "doi:" + re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", ref, flags=re.I)
    work = _call(f"{API}/{target}", {"select": "id,doi,title,publication_year,cited_by_count,referenced_works_count"})
    return {"openalex_id": str(work.get("id", "")).rsplit("/", 1)[-1], "doi": work.get("doi"), "title": work.get("title"),
            "year": work.get("publication_year"), "cited_by": work.get("cited_by_count"), "references": work.get("referenced_works_count")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("query", nargs="?")
    ap.add_argument("--cites", default=None, help="DOI or OpenAlex id: list the works that cite it")
    ap.add_argument("--references", default=None, help="DOI or OpenAlex id: list the works it cites")
    ap.add_argument("--n", type=int, default=None, help="results per page, at most 100 (default 10, 25 when chasing)")
    ap.add_argument("--page", type=int, default=1)
    ap.add_argument("--from-year", type=int, default=None)
    ap.add_argument("--lang", default=None, help="language code of the work, such as ar or en")
    ap.add_argument("--sort", choices=sorted(SORTS), default="cited")
    a = ap.parse_args()
    if sum(bool(x) for x in (a.query, a.cites, a.references)) != 1:
        fail('give exactly one of: "<query>", --cites <DOI or id>, --references <DOI or id>')
    mode = "search" if a.query else ("forward" if a.cites else "backward")
    filters = []
    seed = None
    if mode != "search":
        seed = _seed(a.cites or a.references)
        filters.append(("cites:" if mode == "forward" else "cited_by:") + seed["openalex_id"])
    if a.from_year:
        filters.append(f"from_publication_date:{a.from_year}-01-01")
    if a.lang:
        filters.append(f"language:{a.lang}")
    params = {"per_page": max(1, min(a.n or (10 if mode == "search" else 25), 100)), "page": max(1, a.page), "select": FIELDS}
    if a.query:
        params["search"] = a.query
    if a.query or a.sort != "relevance":
        params["sort"] = SORTS[a.sort]
    if filters:
        params["filter"] = ",".join(filters)
    payload = _call(API, params)
    works = []
    for w in payload.get("results", []):
        source = (w.get("primary_location") or {}).get("source") or {}
        venue = source.get("display_name")
        retracted = bool(w.get("is_retracted"))
        journal_article = source.get("type") == "journal" and w.get("type") in ("article", "review")
        works.append({"title": w.get("title"), "year": w.get("publication_year"), "doi": w.get("doi"), "venue": venue,
                      "cited_by": w.get("cited_by_count"),
                      "authors": [x.get("author", {}).get("display_name") for x in w.get("authorships", [])][:5],
                      "open_access_url": (w.get("open_access") or {}).get("oa_url"),
                      "suggested_tier": None if retracted else ("A" if journal_article else "B"),
                      "openalex_id": str(w.get("id", "")).rsplit("/", 1)[-1], "language": w.get("language"),
                      "type": w.get("type"), "retracted": retracted, "retrieved_at": now()})
    hits = (payload.get("meta") or {}).get("count")
    query = a.query or ("cites " if mode == "forward" else "cited by ") + (
        re.sub(r"^https?://doi\.org/", "doi:", seed["doi"] or "") or seed["openalex_id"])
    emit({"query": query, "mode": mode, "seed": seed, "filters": ",".join(filters) or None, "sort": params.get("sort"),
          "hits": hits, "page": params["page"], "count": len(works), "works": works,
          "search_log": {"family": "academic", "source": "OpenAlex", "method": "query" if mode == "search" else mode,
                         "query": query, "filters": ",".join(filters) or None, "hits": hits},
          "note": "suggested_tier is a hint from the venue type: confirm peer review and resolve the DOI with horus-evidence crossref "
                  "before creating a source. The language tag is assigned by OpenAlex and can be missing or wrong."})


if __name__ == "__main__":
    main()
