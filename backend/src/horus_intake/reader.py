"""Read-only views of engagement folders for the autopilot.

The autopilot looks at every engagement on every pass, including ones it must never touch, so it reads the state
files directly (YAML records and the event log) and never goes through the state service: nothing here writes, takes
the state lock, or fails because one record does not validate. A record that cannot be read is skipped."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterator, Optional

import yaml

_Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-']+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(moment: Optional[datetime]) -> Optional[str]:
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z") if moment else None


def parse_time(value: Any, *, naive_is_local: bool = False) -> Optional[datetime]:
    """An aware datetime from what a record holds: a datetime, an ISO 8601 string or an email date. A time without an
    offset is read as UTC (state timestamps), or as this Mac's local time when the caller says it was written by hand."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value).strip()
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = parsedate_to_datetime(text)
            except (TypeError, ValueError):
                return None
    if parsed.tzinfo is None:
        parsed = parsed.astimezone() if naive_is_local else parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def read_yaml(path: Path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = yaml.load(handle, Loader=_Loader)
    except (OSError, yaml.YAMLError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def records(folder: Path, collection: str) -> Iterator[dict]:
    base = Path(folder) / ".horus" / collection
    if not base.is_dir():
        return
    for path in sorted(base.glob("*.yaml")):
        record = read_yaml(path)
        if record:
            record.setdefault("id", path.stem)
            yield record


def is_engagement(folder: Path) -> bool:
    return (Path(folder) / ".horus" / "engagement.yaml").is_file()


def list_engagements(engagements_dir: Path) -> list[Path]:
    if not Path(engagements_dir).is_dir():
        return []
    return sorted(p for p in Path(engagements_dir).iterdir() if p.is_dir() and is_engagement(p))


# ---- checkpoints -----------------------------------------------------------------------------------
@dataclass
class Checkpoint:
    id: str
    ts: Optional[datetime]
    done: list[str] = field(default_factory=list)
    next: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    waiting_on: list[str] = field(default_factory=list)
    wake_at: Optional[datetime] = None
    wake_at_raw: Optional[str] = None


def _strings(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [str(value)]


def last_checkpoint(folder: Path) -> Optional[Checkpoint]:
    """The most recent checkpoint in the event log, with the two fields the autopilot acts on: `waiting_on` and
    `wake_at`. A `wake_at` written without an offset is read as this Mac's local time."""
    path = Path(folder) / ".horus" / "events.jsonl"
    last = None
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as handle:
            for raw in handle:
                if '"checkpoint"' not in raw:
                    continue
                try:
                    event = json.loads(raw)
                except ValueError:
                    continue
                if event.get("op") == "checkpoint":
                    last = event
    except OSError:
        return None
    if not last:
        return None
    body = last.get("checkpoint") or {}
    raw_wake = body.get("wake_at")
    return Checkpoint(
        id=str(last.get("id") or ""),
        ts=parse_time(last.get("ts")),
        done=_strings(body.get("done")),
        next=_strings(body.get("next")),
        blockers=_strings(body.get("blockers")),
        waiting_on=_strings(body.get("waiting_on")),
        wake_at=parse_time(raw_wake, naive_is_local=True),
        wake_at_raw=str(raw_wake) if raw_wake else None,
    )


# ---- meetings --------------------------------------------------------------------------------------
@dataclass
class MeetingInfo:
    id: str
    title: str
    kind: str
    status: str
    scheduled_at: Optional[datetime]
    platform: Optional[str] = None
    has_link: bool = False
    conduct_mode: Optional[str] = None
    mode: Optional[str] = None

    def key(self) -> str:
        """One wake per meeting and start time: a meeting that is moved is due again at its new time."""
        return f"{self.id}@{iso(self.scheduled_at)}"


def meetings(folder: Path) -> list[MeetingInfo]:
    out = []
    for record in records(folder, "meetings"):
        out.append(
            MeetingInfo(
                id=str(record.get("id") or ""),
                title=str(record.get("title") or ""),
                kind=str(record.get("kind") or ""),
                status=str(record.get("status") or ""),
                scheduled_at=parse_time(record.get("scheduled_at")),
                platform=record.get("platform"),
                has_link=bool(record.get("join_url")),
                conduct_mode=record.get("conduct_mode"),
                mode=record.get("mode"),
            )
        )
    return out


def upcoming_meetings(folder: Path, now: datetime, *, within_minutes: Optional[int] = None, late_minutes: int = 0) -> list[MeetingInfo]:
    """Meetings still at `scheduled` (nobody has joined) that start after `now - late_minutes`, soonest first."""
    out = []
    for meeting in meetings(folder):
        if meeting.status != "scheduled" or not meeting.scheduled_at or meeting.mode in ("in_person", "phone"):
            continue
        minutes = (meeting.scheduled_at - now).total_seconds() / 60
        if minutes < -late_minutes:
            continue
        if within_minutes is not None and minutes > within_minutes:
            continue
        out.append(meeting)
    return sorted(out, key=lambda m: m.scheduled_at)


# ---- the engagement as the autopilot sees it -------------------------------------------------------------
@dataclass
class EngagementView:
    folder: Path
    code: str
    name: str = ""
    status: str = "active"
    phase: str = ""
    language: str = "ar"
    autonomy_profile: str = ""
    email_level: str = ""
    checkpoint: Optional[Checkpoint] = None
    request: Optional[dict] = None
    pending_approvals: list[tuple[str, str]] = field(default_factory=list)


def engagement_language(folder: Path, engagement: Optional[dict] = None) -> str:
    """"ar" or "en" for an engagement. What the engagement file says explicitly wins: its language switch, then the
    first language it lists (engagements opened before the switch existed list ["en"] and must stay English). Only
    when the file says nothing: the website request, then the state package's own default."""
    engagement = engagement if engagement is not None else read_yaml(Path(folder) / ".horus" / "engagement.yaml")
    primary = str((((engagement.get("settings") or {}).get("language") or {}).get("primary")) or "").lower()
    if primary in ("ar", "en"):
        return primary
    listed = [str(x).lower() for x in (engagement.get("languages") or [])]
    if listed and listed[0][:2] in ("ar", "en"):
        return listed[0][:2]
    request = read_json(Path(folder) / "inbox" / "request.json", {}) or {}
    chosen = str(request.get("language") or "").lower()
    if chosen[:2] in ("ar", "en"):
        return chosen[:2]
    try:
        from horus_state.language import engagement_language as from_state  # provided by the state package when present

        primary = str((from_state(folder) or {}).get("primary") or "").lower()
        if primary in ("ar", "en"):
            return primary
    except Exception:  # noqa: BLE001
        pass
    return "ar"


def _effective_level(engagement: dict, action_class: str) -> str:
    try:
        from horus_state.upgrade import effective_levels

        return str(effective_levels(engagement).get(action_class) or "")
    except Exception:  # noqa: BLE001
        return str((((engagement.get("settings") or {}).get("autonomy") or {}).get("levels") or {}).get(action_class) or "")


def load_view(folder: Path) -> EngagementView:
    folder = Path(folder)
    engagement = read_yaml(folder / ".horus" / "engagement.yaml")
    autonomy = (engagement.get("settings") or {}).get("autonomy") or {}
    approvals = [(str(a.get("id")), str(a.get("summary") or "")[:120]) for a in records(folder, "approvals") if a.get("status") == "pending"]
    request = read_json(folder / "inbox" / "request.json")
    return EngagementView(
        folder=folder,
        code=str(engagement.get("code") or folder.name),
        name=str(engagement.get("name") or ""),
        status=str(engagement.get("status") or "active"),
        phase=str(engagement.get("phase") or ""),
        language=engagement_language(folder, engagement),
        autonomy_profile=str(autonomy.get("profile") or ""),
        email_level=_effective_level(engagement, "client_pm_email"),
        checkpoint=last_checkpoint(folder),
        request=request if isinstance(request, dict) else None,
        pending_approvals=approvals,
    )


# ---- who and what belongs to an engagement (for matching new mail) ------------------------------------------
def addresses(value: Any) -> set[str]:
    """Every email address in a header value, a list of them, or a record field; lower-cased."""
    if value is None:
        return set()
    if isinstance(value, dict):
        value = [v for v in value.values() if isinstance(v, str)]
    if isinstance(value, (list, tuple, set)):
        found: set[str] = set()
        for item in value:
            found |= addresses(item)
        return found
    text = str(value)
    parsed = {addr.lower() for _, addr in getaddresses([text]) if "@" in addr}
    return parsed | {m.lower() for m in EMAIL_RE.findall(text)}


def message_ids(value: Any) -> set[str]:
    """Message-IDs from a header value or a list, without the angle brackets, lower-cased."""
    if value is None:
        return set()
    if isinstance(value, (list, tuple, set)):
        found: set[str] = set()
        for item in value:
            found |= message_ids(item)
        return found
    text = str(value)
    bracketed = re.findall(r"<([^<>\s]+)>", text)
    tokens = bracketed or [t for t in re.split(r"[\s,]+", text) if "@" in t]
    return {t.strip().strip("<>").lower() for t in tokens if t.strip()}


@dataclass
class Correspondence:
    """What ties mail to one engagement: the messages Horus has on record for it, and the people recorded in it."""

    code: str
    threads: dict[str, str] = field(default_factory=dict)  # message-id -> the communication that carries it
    people: dict[str, str] = field(default_factory=dict)  # address -> where it is recorded


def correspondence(folder: Path, code: Optional[str] = None) -> Correspondence:
    folder = Path(folder)
    out = Correspondence(code=code or folder.name)
    for com in records(folder, "communications"):
        for ref in (com.get("external_ref"), com.get("thread_ref")):
            for mid in message_ids(ref):
                out.threads.setdefault(mid, str(com.get("id")))
        for key in ("from", "from_party", "to", "cc"):
            for addr in addresses(com.get(key)):
                out.people.setdefault(addr, str(com.get("id")))
    for person in records(folder, "stakeholders"):
        for addr in addresses((person.get("contact") or {}).get("email")):
            out.people.setdefault(addr, str(person.get("id")))
    for meeting in records(folder, "meetings"):
        for participant in meeting.get("participants") or []:
            if isinstance(participant, dict):
                for addr in addresses(participant.get("email")):
                    out.people.setdefault(addr, str(meeting.get("id")))
    request = read_json(folder / "inbox" / "request.json", {}) or {}
    for addr in addresses(request.get("email")):
        out.people.setdefault(addr, "the email request" if request.get("channel") == "email" else "the website request")
    for mid in message_ids(request.get("message_id")):  # an engagement the front desk opened from an email
        out.threads.setdefault(mid, "the request email")
    ack = folder / "inbox" / "acknowledgement-sent.md"
    if ack.is_file():
        try:
            match = re.search(r"^- Message-ID:\s*(.+)$", ack.read_text(encoding="utf-8", errors="ignore"), flags=re.M)
        except OSError:
            match = None
        if match:
            for mid in message_ids(match.group(1)):
                out.threads.setdefault(mid, "the acknowledgement")
    return out
