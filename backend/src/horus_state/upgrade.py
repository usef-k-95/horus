"""Reading state written by an earlier schema version.

Records are upgraded in memory as they are read, and the upgraded form is what the next write puts on
disk; nothing is rewritten just because it was opened. An upgrade only adds what a later schema introduced
and never changes a choice saved in the file:

* 0.4: the engagement gains `settings.language` (derived from its own `languages[0]`, so an engagement started
  in English stays in English) and `settings.email`.
* Autonomy of an engagement from before 0.4: every action class still held at `approve` or `human` takes the
  level of the current default profile, and the label follows the levels. This is the founder's decision of
  15 Dec 2026 ("Horus should not require my permission to export PDF decks"; Horus acts fully autonomously): the
  approvals those engagements were created with predate the autonomy decision of 13 Dec 2026, so nobody chose
  them. A level an engagement chose at 0.4 or later is never changed here, so a Supervisor who wants approvals
  back sets the supervised profile again and keeps it."""

from __future__ import annotations

from typing import Optional

from . import SCHEMA_VERSION
from .language import fill_engagement_language


def version_tuple(value: Optional[str]) -> tuple[int, ...]:
    parts = []
    for piece in str(value or "0").split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def autonomous_levels(levels: dict) -> dict:
    """The levels with every class held at `approve` or `human` moved to the default profile's level."""
    from .models.records import DEFAULT_AUTONOMY  # lazy: the models import the language module

    plain = {str(getattr(k, "value", k)): str(getattr(v, "value", v)) for k, v in (levels or {}).items()}
    moved = {k: (DEFAULT_AUTONOMY.get(k, v) if v in ("approve", "human") else v) for k, v in plain.items()}
    return {**DEFAULT_AUTONOMY, **moved}


def effective_levels(engagement: dict) -> dict:
    """The autonomy levels the engagement works under, as the state reads them after the upgrade below. For readers
    of the raw file (the guard, the autopilot's status) that do not go through the state."""
    levels = ((engagement.get("settings") or {}).get("autonomy") or {}).get("levels") or {}
    if levels and version_tuple(engagement.get("schema_version")) < (0, 4, 0):
        return autonomous_levels(levels)
    return dict(levels)


def upgrade_engagement(data: dict) -> dict:
    from .models.records import EmailSettings, profile_for_levels  # lazy: the models import the language module

    older = version_tuple(data.get("schema_version")) < (0, 4, 0)
    out = fill_engagement_language(data)
    settings = dict(out.get("settings") or {})
    if "email" not in settings:
        settings["email"] = EmailSettings().model_dump(mode="python")
    if older:
        autonomy = dict(settings.get("autonomy") or {})
        if autonomy.get("levels"):
            autonomy["levels"] = autonomous_levels(autonomy["levels"])
            autonomy["profile"] = profile_for_levels(autonomy["levels"])
            settings["autonomy"] = autonomy
        out["schema_version"] = SCHEMA_VERSION
    out["settings"] = settings
    return out


def upgrade_record(collection: str, data: dict) -> dict:
    if collection == "engagement" and data:
        return upgrade_engagement(data)
    return data
