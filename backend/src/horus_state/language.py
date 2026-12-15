"""The engagement's language switch (one per engagement) and the two registers it implies.

`settings.language.primary` is "ar" (default for new engagements) or "en". With "ar", everything that
reaches people is Arabic: written work in formal Modern Standard Arabic, spoken work in educated Egyptian
Arabic. With "en" the whole engagement runs in English. Internal working records stay in English either way.

Other packages read the switch through `engagement_language(workspace_or_service)`.

Engagement folders created before schema 0.4 carry no `settings.language` block. It is derived from the
record's own `languages[0]`, so those engagements stay in the language they were started in (English)."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any, Optional

PRIMARY_DEFAULT = "ar"
NUMERALS_DEFAULT = "latn"
SPOKEN_VARIETY_DEFAULT = {"ar": "ar-EG", "en": "en"}
LANGUAGE_NAMES = {"ar": "Arabic", "en": "English"}

# The registers, in the words every reader of the status line needs (the Principal, the workers, the operator).
REGISTERS = {
    "ar": {
        "written": "formal Modern Standard Arabic (الفصحى المعاصرة), the register of official Egyptian government correspondence",
        "spoken": "educated Egyptian Arabic (عامية المثقفين): Egyptian phonology and function words, MSA vocabulary for technical terms, respectful address, no slang",
    },
    "en": {"written": "English", "spoken": "English"},
}

_ARABIC = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LATIN = re.compile(r"[A-Za-zÀ-ɏ]")
_NOT_PROSE = re.compile(r"https?://\S+|www\.\S+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+|\b[A-Z]{2,5}-\d{1,8}\b")


def primary_of(code: Any) -> str:
    """"ar" for any Arabic language tag (ar, ar-EG, arb…), "en" for everything else."""
    return "ar" if str(code or "").strip().lower().startswith("ar") else "en"


def arabic_share(text: str) -> float:
    """Share of Arabic letters among the Arabic and Latin letters of a text, ignoring links, addresses and record ids.
    1.0 is all Arabic, 0.0 is all Latin (or no letters at all)."""
    prose = _NOT_PROSE.sub(" ", text or "")
    arabic = len(_ARABIC.findall(prose))
    latin = len(_LATIN.findall(prose))
    return arabic / (arabic + latin) if (arabic + latin) else 0.0


def is_mostly_arabic(text: str) -> bool:
    return arabic_share(text) >= 0.5


def _plain(value: Any) -> Any:
    """Models passed in code become dicts, so the same logic serves files and constructors."""
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="python", by_alias=True)
    return value


def language_block(engagement: Optional[dict]) -> dict:
    """The three language settings of an engagement record (a dict as stored), complete and coherent.
    An absent block is derived from `languages[0]`; with nothing to go on, the product default (Arabic) applies."""
    eng = engagement or {}
    settings = _plain(eng.get("settings")) or {}
    block = dict(_plain(settings.get("language")) or {})
    languages = [str(x) for x in (eng.get("languages") or []) if x]
    if block.get("primary") in ("ar", "en"):
        primary = block["primary"]
    elif languages:
        primary = primary_of(languages[0])
    else:
        primary = PRIMARY_DEFAULT
    variety = str(block.get("spoken_variety") or "").strip()
    if not variety or primary_of(variety) != primary:
        variety = next((l for l in languages if "-" in l and primary_of(l) == primary), SPOKEN_VARIETY_DEFAULT[primary])
    numerals = block.get("numerals") if block.get("numerals") in ("latn", "arab") else NUMERALS_DEFAULT
    return {"primary": primary, "spoken_variety": variety, "numerals": numerals}


def fill_engagement_language(data: dict) -> dict:
    """A copy of an engagement record with the language switch complete: `settings.language` present, the primary
    language first in `languages`, and `settings.meetings.default_language` set when it was missing.
    Values already in the record are kept; only what is absent is derived. Safe to apply any number of times."""
    out = dict(data)
    block = language_block(out)
    settings = dict(_plain(out.get("settings")) or {})
    settings["language"] = block
    meetings = dict(_plain(settings.get("meetings")) or {})
    if not meetings.get("default_language"):
        meetings["default_language"] = block["primary"]
    settings["meetings"] = meetings
    out["settings"] = settings
    languages = [str(x) for x in (out.get("languages") or []) if x]
    head = next((l for l in languages if primary_of(l) == block["primary"]), block["primary"])
    out["languages"] = [head] + [l for l in languages if l != head]
    return out


def engagement_language(workspace_or_service: Any, strict: bool = False) -> dict:
    """{"primary", "spoken_variety", "numerals"} for an engagement.

    Accepts a `Service`, a `Store`, an engagement folder (str or Path), or an engagement record (dict).
    Where no engagement exists the product defaults are returned (Arabic, ar-EG, latn); with `strict=True`
    a `NotFound` is raised instead, for callers that must not guess."""
    from .store import NotFound, Store  # lazy: the models import this module

    target = workspace_or_service
    if isinstance(target, dict):
        return language_block(target)
    store = getattr(target, "store", None) or (target if isinstance(target, Store) else None)
    if store is None:
        store = Store(Path(target).expanduser())
    try:
        return language_block(store.read("engagement"))
    except NotFound:
        if strict:
            raise
        return language_block({})


def describe(language: Optional[dict]) -> str:
    """One line that states the language and both registers, for the status view and the resume context."""
    block = language_block({"settings": {"language": language or {}}})
    primary = block["primary"]
    digits = "Arabic-Indic digits (٠-٩)" if block["numerals"] == "arab" else "Western digits (0-9)"
    if primary == "ar":
        return (
            "Language: **Arabic** (ar). Everything that reaches people is Arabic: written work in "
            + REGISTERS["ar"]["written"]
            + f"; spoken work in {REGISTERS['ar']['spoken']} ({block['spoken_variety']}); {digits}; Latin acronyms, record ids, links and numbers stay left-to-right. "
            "Internal records (state, evidence, analysis, logs) stay in English."
        )
    return "Language: **English** (en). The whole engagement runs in English only, written and spoken; internal records in English."


def switch_language(engagement: dict, primary: str, spoken_variety: Optional[str] = None, numerals: Optional[str] = None) -> dict:
    """The patch that moves an engagement to another primary language, keeping the three places coherent:
    `settings.language`, the head of `languages`, and `settings.meetings.default_language`."""
    if primary not in ("ar", "en"):
        raise ValueError("primary language must be ar or en")
    current = language_block(engagement)
    block = {
        "primary": primary,
        "spoken_variety": spoken_variety or (current["spoken_variety"] if primary_of(current["spoken_variety"]) == primary else SPOKEN_VARIETY_DEFAULT[primary]),
        "numerals": numerals or current["numerals"],
    }
    if primary_of(block["spoken_variety"]) != primary:
        raise ValueError(f"spoken variety {block['spoken_variety']!r} does not belong to language {primary!r}")
    if block["numerals"] not in ("latn", "arab"):
        raise ValueError("numerals must be latn or arab")
    languages = [str(x) for x in (copy.deepcopy(engagement.get("languages")) or []) if x]
    languages = [primary] if primary == "en" else [primary] + [l for l in languages if primary_of(l) != primary]
    return {"languages": languages, "settings": {"language": block, "meetings": {"default_language": primary}}}
