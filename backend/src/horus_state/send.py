"""`horus send`: send an outbound email from the engagement state, with the safeguards that need nobody's consent.

The Principal drafts the email as a `communications` record (direction outbound, the letter in a Markdown file at
`body_path`, recipients as addresses or stakeholder ids, attachments as document ids, deliverable ids or files in
the engagement folder). What happens next depends on the engagement's autonomy level for the email's action class:

* `auto` or `notify`: `horus send COM-…` sends it at once. No approval step. The state gets a `not_required` approval
  record for the audit trail, the status `sent`, the Message-ID and the time; the operator gets a blind copy.
* `approve` or `human`: the email waits for the Supervisor, who previews it and runs `horus send COM-… --approve`.
  Rule 12 (no sending without an approved approval at these levels) stays enforced by the service.

Safeguards at every level: recipients must be people recorded in the engagement; a daily cap per engagement and per
recipient; no second send of the same record; attachments must be files inside the engagement folder, within the
size limit, and a deliverable version only when quality rule 5 is satisfied; nothing leaves a paused engagement.
A refusal is always an error that says what to do; nothing is skipped silently.

An email written in Arabic goes out as right-to-left HTML with a plain-text alternative; an English one as plain text.
`horus_mail` is imported lazily so previews keep working when mail is not configured."""

from __future__ import annotations

import fcntl
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Sequence

from .language import arabic_share
from .rules import actor_family, level_allows_without_approval, release_action_class
from .service import Service
from .store import NotFound, utcnow

SENDABLE_STATUSES = ("draft", "pending_approval", "approved")
HEADER_LINE = re.compile(r"^(?:[-*]\s+)?(?:\*\*)?(?P<key>[A-Za-z][A-Za-z -]{0,30}?)(?:\*\*)?:(?:\*\*)?(?:\s+(?P<value>.*))?$")
TRAILER_KEYS = {"attachments", "attachment", "log", "record", "status", "classification", "approval"}
ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
MESSAGE_ID = re.compile(r"^<[^<>\s]+@[^<>\s]+>$")
DELIVERABLE_REF = re.compile(r"^(DEL-[0-9A-Za-z]{1,8})(?:\s*[@#:]?\s*v?(\d+))?$", re.IGNORECASE)
MAX_ATTACHMENT_BYTES = 18 * 1024 * 1024  # all attachments together; encoded for the wire this is about 25 MB, the usual ceiling
WARN_ATTACHMENT_BYTES = 8 * 1024 * 1024  # many government mail servers refuse messages over 10 MB
RELEASED_STATUSES = ("supervisor_approved", "sent", "client_approved")
SENDER_FAMILIES = ("principal", "supervisor", "system")


class SendError(Exception):
    """Why the email cannot be prepared or sent, in plain words for the console."""


@dataclass
class Prepared:
    """Everything `horus send` would do, resolved from the state and ready to preview or send."""

    communication: dict
    approval: Optional[dict]
    other_pending: list[str] = field(default_factory=list)
    to: list[tuple[str, str]] = field(default_factory=list)  # (address, label)
    cc: list[tuple[str, str]] = field(default_factory=list)
    subject: str = ""
    body: str = ""
    body_path: Optional[Path] = None
    attachments: list[tuple[Path, str]] = field(default_factory=list)  # (path, label)
    in_reply_to: Optional[str] = None
    in_reply_to_id: Optional[str] = None
    dropped: list[str] = field(default_factory=list)  # metadata lines below the letter, not sent
    warnings: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    action_class: str = ""
    level: str = "approve"
    language: str = "en"  # the language this email is written in
    html: Optional[str] = None  # the right-to-left HTML part of an Arabic email
    signature: str = ""
    references: list[str] = field(default_factory=list)
    attachment_names: dict[str, str] = field(default_factory=dict)  # path -> file name on the wire
    releases: list[tuple[str, int]] = field(default_factory=list)  # deliverable versions to mark sent with this email
    sent_today: int = 0
    daily_cap: int = 0
    personal_blocked: bool = False  # the only sending address is a personal one, so this email waits for the Supervisor

    @property
    def id(self) -> str:
        return self.communication["id"]

    @property
    def to_addresses(self) -> list[str]:
        return [a for a, _ in self.to]

    @property
    def cc_addresses(self) -> list[str]:
        return [a for a, _ in self.cc]

    @property
    def sendable(self) -> bool:
        return not self.problems

    @property
    def direct(self) -> bool:
        """True when the autonomy level lets this email leave without the Supervisor's approval."""
        return level_allows_without_approval(self.level)


# ---- body -------------------------------------------------------------------------------------

def split_body(text: str) -> tuple[dict, str]:
    """Separate the Principal's metadata header from the letter.

    Three header conventions are recognised; anything else is the letter, verbatim:
    * a Markdown title (`# AP0 email …`) with metadata lines, then a `---` rule: the letter is what follows the first rule;
    * YAML-style front matter between two `---` rules: the letter is what follows the closing rule;
    * mail-style header lines (`Subject: …`, `To: …`, `Cc: …`) up to the first blank line: the letter is what follows.
    Returns the header fields (lower-case keys) and the letter."""
    text = text.lstrip("﻿")
    lines = text.split("\n")
    header_lines: list[str] = []
    body_lines: list[str] = lines
    if text.startswith("#"):
        for i, line in enumerate(lines):
            if line.strip() == "---":
                header_lines, body_lines = lines[:i], lines[i + 1 :]
                break
    elif lines and lines[0].strip() == "---":
        for i, line in enumerate(lines[1:], start=1):
            if line.strip() == "---":
                header_lines, body_lines = lines[1:i], lines[i + 1 :]
                break
    else:
        block: list[str] = []
        for i, line in enumerate(lines):
            if not line.strip():
                if block and _is_header_block(block):
                    header_lines, body_lines = block, lines[i + 1 :]
                break
            block.append(line)
    header: dict[str, str] = {}
    for line in header_lines:
        m = HEADER_LINE.match(line.strip())
        if m:
            header[m.group("key").strip().lower()] = (m.group("value") or "").strip()
    return header, "\n".join(body_lines)


def _is_header_block(block: list[str]) -> bool:
    keys = []
    for line in block:
        if line[:1].isspace():
            continue  # folded continuation
        m = HEADER_LINE.match(line.strip())
        if not m:
            return False
        keys.append(m.group("key").strip().lower())
    return bool(keys) and any(k in ("subject", "to", "cc") for k in keys)


def strip_markup(text: str) -> str:
    """Plain text for the wire: `**bold**` markers go, everything else stays as written."""
    return text.replace("**", "")


def split_trailer(letter: str) -> tuple[str, list[str]]:
    """Metadata the Principal leaves below the letter (`Attachments: none`, `Log: communications COM-004 {…}`):
    final paragraphs made only of such lines are not part of the email. Returns the letter and the dropped lines."""
    lines = letter.rstrip("\n").split("\n")
    dropped: list[str] = []
    while lines:
        start = len(lines)
        while start > 0 and lines[start - 1].strip():
            start -= 1
        block = lines[start:]
        if start == 0 or not block or not all(_is_trailer_line(line) for line in block):
            break  # the whole text is one paragraph, or the last paragraph is prose: keep it
        dropped = block + dropped
        lines = lines[:start]
        while lines and not lines[-1].strip():
            lines.pop()
    return "\n".join(lines), dropped


def _is_trailer_line(line: str) -> bool:
    m = HEADER_LINE.match(line.strip())
    return bool(m) and m.group("key").strip().lower() in TRAILER_KEYS


def prepare_body(text: str) -> tuple[dict, str, list[str]]:
    """The header fields, the letter as it goes on the wire, and the trailer lines dropped below it."""
    header, letter = split_body(text)
    letter, trailer = split_trailer(strip_markup(letter))
    letter = letter.strip("\n")
    return header, (letter + "\n") if letter else "", trailer


# ---- recipients ---------------------------------------------------------------------------------

def _address_of(entry: str) -> str:
    """The bare address inside `Name <address>` (or the entry itself), lower-case."""
    found = ADDRESS.findall(str(entry or ""))
    return (found[-1] if found else str(entry or "")).strip().lower()


def resolve_recipients(svc: Service, entries: list[str]) -> tuple[list[tuple[str, str]], list[str]]:
    """Addresses stay addresses; `STK-…` ids resolve through the stakeholder's contact email.
    Returns (address, label) pairs without duplicates and the list of entries that could not be resolved."""
    out: list[tuple[str, str]] = []
    problems: list[str] = []
    seen: set[str] = set()
    for raw in entries or []:
        entry = str(raw or "").strip()
        if not entry:
            continue
        if "@" in entry:
            address, label = entry, ""
        elif entry.upper().startswith("STK-"):
            try:
                person = svc.store.read("stakeholders", entry)
            except NotFound:
                problems.append(f"{entry} is not a stakeholder in this engagement")
                continue
            address = (person.get("contact") or {}).get("email") or person.get("email")
            if not address:
                problems.append(f"{entry} ({person.get('name')}) has no email address in its record: add contact.email or put the address in the communication")
                continue
            label = f"{entry} {person.get('name') or ''}".strip()
        else:
            problems.append(f"recipient {entry!r} is neither an email address nor a stakeholder id")
            continue
        key = _address_of(address)
        if key in seen:
            continue
        seen.add(key)
        out.append((address, label))
    return out, problems


def recorded_addresses(svc: Service) -> dict[str, str]:
    """Every address the engagement knows, with where it is recorded: stakeholders' contact emails, meeting
    participants, the original requester (inbox/request.json), and people who have written to Horus about this
    engagement (the sender of a recorded inbound communication). The operator's own address is added at send time."""
    known: dict[str, str] = {}

    def add(address, where: str) -> None:
        key = _address_of(address)
        if "@" in key:
            known.setdefault(key, where)

    for person in svc.store.iter_records("stakeholders"):
        contact = person.get("contact") or {}
        add(contact.get("email"), f"{person['id']} {person.get('name') or ''}".strip())
        if "@" in str(contact.get("assistant") or ""):
            add(contact.get("assistant"), f"assistant of {person['id']}")
    for meeting in svc.store.iter_records("meetings"):
        for participant in meeting.get("participants") or []:
            add(participant.get("email"), f"participant in {meeting['id']}")
    for com in svc.store.iter_records("communications"):
        if com.get("direction") == "inbound":
            add(com.get("from"), f"sender of {com['id']}")
    request = svc.store.workspace / "inbox" / "request.json"
    if request.is_file():
        try:
            import json

            add((json.loads(request.read_text(encoding="utf-8")) or {}).get("email"), "the original requester")
        except (ValueError, OSError):
            pass
    return known


def sent_since(svc: Service, hours: int = 24) -> list[dict]:
    """Outbound emails sent from this engagement in the last `hours`."""
    since = utcnow() - timedelta(hours=hours)
    out = []
    for com in svc.store.iter_records("communications"):
        if com.get("direction") != "outbound" or com.get("status") != "sent" or (com.get("channel") or "email") != "email":
            continue
        when = _as_datetime(com.get("date"))
        if when is not None and when >= since:
            out.append(com)
    return out


def cap_problems(svc: Service, addresses: Sequence[str], pending: Sequence[Sequence[str]] = ()) -> tuple[list[str], int, int]:
    """The daily caps every email from this engagement is held to, whichever command sends it (`horus send`, a calendar
    invitation from horus-calendar): settings.email.daily_send_cap emails in any 24 hours, and per_recipient_daily_cap
    to any one address. `pending` holds the recipients of emails that have left but are not recorded yet.
    Returns (problems, emails sent in the last 24 hours, the daily cap)."""
    email_settings = (svc.store.read("engagement").get("settings") or {}).get("email") or {}
    recent = [{_address_of(a) for a, _ in resolve_recipients(svc, list(c.get("to") or []) + list(c.get("cc") or []))[0]} for c in sent_since(svc)]
    recent += [{_address_of(a) for a in group} for group in pending]
    sent, cap = len(recent), int(email_settings.get("daily_send_cap", 50))
    problems: list[str] = []
    if sent >= cap:
        problems.append(f"the daily send cap is reached: {sent} emails left this engagement in the last 24 hours (settings.email.daily_send_cap is {cap}). The Supervisor can raise it: horus settings email --daily-send-cap N")
    per_recipient = int(email_settings.get("per_recipient_daily_cap", 8))
    for key in dict.fromkeys(_address_of(a) for a in addresses):
        count = sum(1 for group in recent if key in group)
        if count >= per_recipient:
            problems.append(f"{key} has already received {count} emails from this engagement in the last 24 hours (settings.email.per_recipient_daily_cap is {per_recipient}). Wait, or put what is left into one message")
    return problems, sent, cap


# ---- attachments ---------------------------------------------------------------------------------

def _inside(workspace: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(workspace.resolve())
        return True
    except ValueError:
        return False


def _clean_name(text: str, suffix: str) -> str:
    name = re.sub(r"[\x00-\x1f/\\:*?\"<>|]+", " ", str(text or ""))
    name = " ".join(name.split())[:120].strip(" .")
    return (name or "attachment") + suffix


def _version_file(svc: Service, version: dict) -> tuple[Optional[Path], Optional[str]]:
    """The file of a deliverable version that goes to people: the PDF first, else the first file that exists."""
    paths = {str(k): str(v) for k, v in (version.get("paths") or {}).items() if v}
    ordered = [v for k, v in paths.items() if k.lower() == "pdf"] + [v for v in paths.values() if v.lower().endswith(".pdf")] + list(paths.values())
    for rel in dict.fromkeys(ordered):
        path = Path(rel) if Path(rel).is_absolute() else svc.store.workspace / rel
        if path.is_file():
            note = None if path.suffix.lower() == ".pdf" else f"no PDF among the version's files; attaching {path.name}"
            return path, note
    return None, None


def _deliverable_attachment(svc: Service, deliverable_id: str, wanted: Optional[int]) -> tuple[Optional[dict], list[str], list[str]]:
    """A deliverable version as an attachment, only when quality rule 5 lets it leave: the five audits passed, the
    review resolved, and the release approved where the release class is at `approve` or `human`."""
    problems: list[str] = []
    warnings: list[str] = []
    try:
        deliverable = svc.store.read("deliverables", deliverable_id)
    except NotFound:
        return None, [f"attachment {deliverable_id} is not a deliverable in this engagement"], warnings
    v = wanted or int(deliverable.get("current_version") or 0)
    version = next((x for x in deliverable.get("versions") or [] if x.get("v") == v), None)
    name = f"{deliverable_id} v{v} ({deliverable.get('title')})"
    if version is None:
        return None, [f"attachment {deliverable_id} has no version {v}" if v else f"attachment {deliverable_id} ({deliverable.get('title')}) has no version yet"], warnings
    qa = version.get("qa") or {}
    failed = [k for k in ("visual", "logic", "traceability", "language", "sensitivity") if qa.get(k, "n/a") not in ("pass", "n/a")]
    if failed:
        problems.append(f"attachment {name} has not passed its audits ({', '.join(failed)}): rule 5 lets a version leave only with all five audits passed")
    if not (version.get("review") or {}).get("resolved"):
        problems.append(f"attachment {name}: the review is not resolved (rule 5)")
    if version.get("status") in ("superseded", "draft"):
        problems.append(f"attachment {name} is {version.get('status')}; attach the current, audited version")
    klass = release_action_class(deliverable.get("tier", "T2")).value
    if version.get("status") not in RELEASED_STATUSES and not level_allows_without_approval(svc.autonomy_level(klass)) and svc.approval_for("deliverables", deliverable_id, version=v) is None:
        problems.append(f"attachment {name} needs an approved release first ({klass} is at level {svc.autonomy_level(klass)}): request the approval for the version")
    path, note = _version_file(svc, version)
    if path is None:
        problems.append(f"attachment {name} has no file in the engagement folder (paths: {', '.join(str(x) for x in (version.get('paths') or {}).values()) or 'none'})")
        return None, problems, warnings
    if note:
        warnings.append(f"attachment {name}: {note}")
    title = str(deliverable.get("title") or deliverable_id)
    item = {"path": path, "label": f"{deliverable_id} v{v} {title}".strip(), "filename": _clean_name(title + (f" v{v}" if v > 1 else ""), path.suffix), "release": (deliverable_id, v) if version.get("status") != "sent" and version.get("status") != "client_approved" else None}
    return (None if problems else item), problems, warnings


def _resolve_attachments(svc: Service, refs: list[str]) -> tuple[list[dict], list[str], list[str]]:
    items: list[dict] = []
    problems: list[str] = []
    warnings: list[str] = []
    workspace = svc.store.workspace
    registered: dict[str, tuple[str, int]] = {}
    for deliverable in svc.store.iter_records("deliverables"):
        for version in deliverable.get("versions") or []:
            for rel in (version.get("paths") or {}).values():
                if rel:
                    registered[str((workspace / str(rel)).resolve())] = (deliverable["id"], int(version.get("v") or 0))
    for raw in refs or []:
        ref = str(raw or "").strip()
        if not ref:
            continue
        upper = ref.upper()
        if upper.startswith("DOC-"):
            try:
                doc = svc.store.read("documents", ref)
            except NotFound:
                problems.append(f"attachment {ref} is not a document in this engagement")
                continue
            rel = doc.get("path") or ""
            path = Path(rel) if Path(rel).is_absolute() else workspace / rel
            if not rel or not path.is_file():
                problems.append(f"attachment {ref} ({doc.get('title')}) points to {rel or 'no path'}, which is not a file in the engagement folder")
                continue
            items.append({"path": path, "label": f"{ref} {doc.get('title') or ''}".strip(), "filename": re.sub(r"^DOC-[0-9A-Za-z]+__", "", path.name), "release": None})
            continue
        m = DELIVERABLE_REF.match(ref)
        if m:
            item, found, notes = _deliverable_attachment(svc, m.group(1).upper(), int(m.group(2)) if m.group(2) else None)
            problems.extend(found)
            warnings.extend(notes)
            if item:
                items.append(item)
            continue
        looks_like_file = "/" in ref or "." in Path(ref).name
        if upper.split("-", 1)[0] in ("STK", "COM", "MTG", "APV", "EVD", "SRC") or not looks_like_file:
            problems.append(f"attachment {ref!r} is not a document id (DOC-…), a deliverable id (DEL-…, or DEL-…@v2 for one version) or a file in the engagement folder")
            continue
        path = Path(ref).expanduser()
        path = path if path.is_absolute() else workspace / path
        if not _inside(workspace, path):
            problems.append(f"attachment {ref!r} is outside the engagement folder: only files inside it can be attached")
            continue
        if not path.is_file():
            problems.append(f"attachment {ref!r} is not a file in the engagement folder")
            continue
        owner = registered.get(str(path.resolve()))
        if owner:  # a deliverable version's file named by its path: the same rule applies as naming the deliverable
            item, found, notes = _deliverable_attachment(svc, owner[0], owner[1])
            problems.extend(found)
            warnings.extend(notes)
            if item:
                items.append({**item, "path": path, "filename": item["filename"] if path.suffix.lower() == Path(item["filename"]).suffix.lower() else path.name})
            continue
        items.append({"path": path, "label": f"file {path.relative_to(workspace) if _inside(workspace, path) and path.is_relative_to(workspace) else path.name}", "filename": path.name, "release": None})
    total = 0
    for item in items:
        size = item["path"].stat().st_size
        total += size
        if size == 0:
            problems.append(f"attachment {item['label']} is an empty file")
    if total > MAX_ATTACHMENT_BYTES:
        problems.append(f"the attachments total {total / 1048576:.1f} MB; the limit is {MAX_ATTACHMENT_BYTES // 1048576} MB. Send a link or a smaller file")
    elif total > WARN_ATTACHMENT_BYTES:
        warnings.append(f"the attachments total {total / 1048576:.1f} MB; many government mail servers refuse messages over 10 MB")
    return items, problems, warnings


def resolve_attachments(svc: Service, refs: list[str]) -> tuple[list[tuple[Path, str]], list[str]]:
    """`DOC-…` ids resolve to the document's file; `DEL-…` (or `DEL-…@v2`) to the PDF of a deliverable version that
    quality rule 5 lets leave; a relative path to a file inside the engagement folder. Every file must exist."""
    items, problems, _ = _resolve_attachments(svc, refs)
    return [(item["path"], item["label"]) for item in items], problems


# ---- approvals and threading --------------------------------------------------------------------

def _as_datetime(value) -> Optional[datetime]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value))
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def expired(approval: dict) -> bool:
    exp = _as_datetime(approval.get("expires_at"))
    return bool(exp and exp < utcnow())


def _approvals_for(svc: Service, com: dict) -> list[dict]:
    targeting = [a for a in svc.store.iter_records("approvals") if (a.get("target") or {}).get("collection") == "communications" and (a.get("target") or {}).get("id") == com["id"]]
    return sorted(targeting, key=lambda a: (str(a.get("requested_at") or ""), a["id"]))


def find_approval(svc: Service, com: dict) -> tuple[Optional[dict], list[str]]:
    """The approval this email rides on: the record's `approval` field, else an approved approval targeting it,
    else the most recent pending one. Also returns the ids of other approvals still pending for the same email."""
    targeting = _approvals_for(svc, com)
    pending = [a for a in targeting if a.get("status") == "pending"]
    chosen: Optional[dict] = None
    if com.get("approval"):
        try:
            chosen = svc.store.read("approvals", com["approval"])
        except NotFound:
            chosen = None
    if chosen is None or chosen.get("status") not in ("approved", "pending"):
        approved = [a for a in targeting if a.get("status") == "approved" and not expired(a)]
        if approved:
            chosen = sorted(approved, key=lambda a: (str(a.get("decided_at") or ""), a["id"]))[-1]
        elif pending:
            chosen = pending[-1]
        else:
            chosen = None
    others = [a["id"] for a in pending if not chosen or a["id"] != chosen["id"]]
    return chosen, others


def thread_parent(svc: Service, com: dict, addresses: list[str]) -> Optional[dict]:
    """The most recent other communication exchanged with one of the same recipients that carries a Message-ID:
    an outbound email already sent to them, or an inbound email received from them. The new email threads under it.
    None starts a new thread."""
    ours = {_address_of(a) for a in addresses}
    candidates = []
    for other in svc.store.iter_records("communications"):
        ref = str(other.get("external_ref") or "").strip()
        if other["id"] == com["id"] or not ref:
            continue
        if other.get("direction") == "outbound" and other.get("status") == "sent":
            theirs, _ = resolve_recipients(svc, list(other.get("to") or []) + list(other.get("cc") or []))
            if ours & {_address_of(a) for a, _ in theirs}:
                candidates.append(other)
        elif other.get("direction") == "inbound" and MESSAGE_ID.match(ref) and _address_of(other.get("from")) in ours:
            candidates.append(other)
    if not candidates:
        return None
    return sorted(candidates, key=lambda c: (str(c.get("date") or ""), c["id"]))[-1]


def _thread(svc: Service, com: dict, addresses: list[str]) -> tuple[Optional[str], Optional[str], list[str], list[str]]:
    """(In-Reply-To, the communication it belongs to, References, warnings). The record's `thread_ref` decides when it
    is set: `new` starts a thread, a `COM-…` id or a Message-ID names what this email answers. Otherwise the latest
    exchange with the same recipients is used."""
    warnings: list[str] = []
    wanted = str(com.get("thread_ref") or "").strip()
    parent: Optional[dict] = None
    if wanted.lower() == "new":
        return None, None, [], warnings
    if MESSAGE_ID.match(wanted):
        return wanted, None, [wanted], warnings
    if wanted.upper().startswith("COM-"):
        try:
            parent = svc.store.read("communications", wanted)
        except NotFound:
            warnings.append(f"thread_ref names {wanted}, which is not a communication here; the email starts a new thread")
            return None, None, [], warnings
        if not str(parent.get("external_ref") or "").strip().startswith("<"):
            warnings.append(f"thread_ref names {wanted}, which carries no Message-ID (external_ref); the email starts a new thread")
            return None, None, [], warnings
    elif wanted:
        warnings.append(f"thread_ref {wanted!r} is neither `new`, a communication id nor a Message-ID; the usual threading applies")
    if parent is None:
        parent = thread_parent(svc, com, addresses)
    if parent is None:
        return None, None, [], warnings
    chain, node, hops = [], parent, 0
    while node is not None and hops < 20:
        ref = str(node.get("external_ref") or "").strip()
        if ref:
            chain.append(ref)
        up = str(node.get("thread_ref") or "").strip()
        if MESSAGE_ID.match(up):
            chain.append(up)
            break
        node = svc.store.read("communications", up) if up.upper().startswith("COM-") and up != node["id"] and svc.store.exists("communications", up) else None
        hops += 1
    references = list(dict.fromkeys(reversed(chain)))
    return str(parent.get("external_ref")).strip(), parent["id"], references, warnings


# ---- preparing ----------------------------------------------------------------------------------

def _personal_sender() -> tuple[Optional[str], bool]:
    """(the sending address, when it is on a free personal mail service; whether the operator allowed that)."""
    try:
        from horus_mail.client import MailSettings

        settings = MailSettings.load()
    except Exception:
        return None, False
    return settings.personal_address(), bool(getattr(settings, "allow_personal_mailbox", False))


def _mail_identity() -> tuple[Optional[str], Optional[str]]:
    """(sender address, operator address) when mail is configured on this machine; (None, None) otherwise."""
    try:
        from horus_mail.client import MailSettings

        settings = MailSettings.load()
    except Exception:
        return None, None
    return (settings.address or None), (settings.operator_email or None)


def prepare(svc: Service, com_id: str, operator_decides: bool = False) -> Prepared:
    """Resolve everything needed to send `com_id`. Raises SendError when the record is not an unsent outbound email;
    anything else that would block sending is collected in `problems` so the preview can show it all.
    `operator_decides` is set when the Supervisor approves this email by hand (`--approve`, `--send-only`): a check that
    only guards email leaving without anyone's approval then becomes a warning."""
    try:
        com = svc.store.read("communications", com_id)
    except NotFound:
        raise SendError(f"{com_id} is not a communication in this engagement ({svc.store.workspace})") from None
    if com.get("direction") != "outbound":
        raise SendError(f"{com_id} is an inbound communication; only outbound emails can be sent")
    if com.get("status") == "sent":
        raise SendError(f"{com_id} was already sent on {com.get('date')} (Message-ID {com.get('external_ref') or 'unknown'}); nothing to do. To write again, create a new communication")
    if com.get("status") not in SENDABLE_STATUSES:
        raise SendError(f"{com_id} has status {com.get('status')!r}; only {', '.join(SENDABLE_STATUSES)} can be sent")
    if (com.get("channel") or "email") != "email":
        raise SendError(f"{com_id} uses channel {com.get('channel')!r}; the console sends email only")

    from horus_mail import compose

    engagement = svc.store.read("engagement")
    email_settings = (engagement.get("settings") or {}).get("email") or {}
    sender_address, operator = _mail_identity()
    p = Prepared(communication=com, approval=None)
    p.action_class = svc.email_class(com)
    p.level = svc.autonomy_level(p.action_class)
    operator_sending = actor_family(svc.actor) in ("supervisor", "system")

    if engagement.get("status") == "paused":
        if operator_sending:
            p.warnings.append("the engagement is paused; you are sending as the Supervisor")
        else:
            p.problems.append("the engagement is paused: nothing is sent until the Supervisor resumes it (horus resume)")

    # the approval this email rides on
    p.approval, p.other_pending = find_approval(svc, com)
    history = _approvals_for(svc, com)
    if p.direct:
        latest = history[-1] if history else None
        if latest and latest.get("status") == "rejected":
            p.problems.append(f"the Supervisor turned this email down ({latest['id']}: {latest.get('note') or 'no reason recorded'}). Revise it, then call request_approval on it again so the record shows the new version")
        usable = [a for a in history if a.get("status") in ("approved", "not_required") and not expired(a)]
        if p.approval is None and usable:
            p.approval = usable[-1]
    elif p.approval is None:
        p.problems.append("no approval request for this email: the Principal must call request_approval on it first")
    elif p.approval.get("status") == "pending" and expired(p.approval):
        p.problems.append(f"approval {p.approval['id']} expired on {p.approval.get('expires_at')}; ask the Principal for a new request")
    elif p.approval.get("status") not in ("pending", "approved"):
        p.problems.append(f"approval {p.approval['id']} is {p.approval.get('status')}; ask the Principal for a new request")

    # the sending mailbox: Horus writes from its own mailbox, never from a person's private account
    personal, personal_allowed = _personal_sender()
    if personal and not personal_allowed:
        from horus_mail.client import PERSONAL_MAILBOX_PROBLEM, mask_address

        if p.direct and not operator_decides:
            p.personal_blocked = True
            p.problems.append(f"{PERSONAL_MAILBOX_PROBLEM} (it is {mask_address(personal)}). Nothing leaves from it without the Supervisor's approval: the Supervisor can approve this one email with horus send {com_id} --approve")
        else:
            p.warnings.append(f"Horus is set to write from a personal address ({mask_address(personal)}); this email leaves from it only because the Supervisor approves it. {PERSONAL_MAILBOX_PROBLEM}")

    # recipients: resolved, and recorded in the engagement
    p.to, to_problems = resolve_recipients(svc, com.get("to") or [])
    p.cc, cc_problems = resolve_recipients(svc, com.get("cc") or [])
    p.cc = [(a, l) for a, l in p.cc if _address_of(a) not in {_address_of(x) for x in p.to_addresses}]
    p.problems.extend(to_problems + cc_problems)
    if not p.to and not to_problems:
        p.problems.append("no recipient: the communication's `to` list is empty")
    known = recorded_addresses(svc)
    if operator:
        known.setdefault(operator.lower(), "the operator")
    for address, label in p.to + p.cc:
        if label or _address_of(address) in known:
            continue
        message = f"{_address_of(address)} is not recorded in this engagement: add the person as a stakeholder with contact.email (or as a meeting participant) and send again"
        (p.problems if p.direct else p.warnings).append(message if p.direct else f"{_address_of(address)} is not recorded in this engagement (no stakeholder, meeting participant, requester or earlier sender has this address)")

    # the caps: per engagement and per recipient, in any 24 hours (calendar invitations are held to the same function)
    caps, p.sent_today, p.daily_cap = cap_problems(svc, p.to_addresses + p.cc_addresses)
    p.problems.extend(caps)

    # attachments
    items, attachment_problems, attachment_warnings = _resolve_attachments(svc, com.get("attachments") or [])
    p.attachments = [(item["path"], item["label"]) for item in items]
    p.attachment_names = {str(item["path"]): item["filename"] for item in items}
    p.releases = [item["release"] for item in items if item.get("release")]
    p.problems.extend(attachment_problems)
    p.warnings.extend(attachment_warnings)

    # the letter, its language, the signature and the HTML part
    header: dict = {}
    letter = ""
    rel = com.get("body_path")
    if not rel:
        p.problems.append("no body: the communication has no body_path")
    else:
        p.body_path = Path(rel) if Path(rel).is_absolute() else svc.store.workspace / rel
        if not p.body_path.is_file():
            p.problems.append(f"body file {rel} does not exist in the engagement folder")
        else:
            header, letter, p.dropped = prepare_body(p.body_path.read_text(encoding="utf-8"))
            if not letter.strip():
                p.problems.append(f"body file {rel} has no text below its header")
    expected = com.get("language") or svc.language()["primary"]
    share = arabic_share(letter)
    written_in_arabic = share >= 0.5 or (expected == "ar" and share >= 0.3)
    p.language = "ar" if written_in_arabic else "en"
    if letter.strip() and expected == "ar" and not written_in_arabic:
        message = "this engagement writes to people in Arabic and this email is not written in Arabic. Write it in formal Arabic, or set `language: en` on the communication if this recipient is written to in English"
        (p.problems if p.direct else p.warnings).append(message)
    elif letter.strip() and expected == "en" and share >= 0.5:
        message = "this engagement runs in English and this email is written in Arabic. Write it in English, or set `language: ar` on the communication if this recipient is written to in Arabic"
        (p.problems if p.direct else p.warnings).append(message)
    if letter.strip():
        signed_address = None if personal else sender_address  # a personal address never goes into the signature
        p.signature = compose.signature_block(p.language, email_settings.get("signature") or {}, signed_address)
        if compose.already_signed(letter, p.signature):
            p.signature = ""
        p.body = compose.sign(letter, p.signature)
        if written_in_arabic:
            p.html = compose.to_html(letter, p.signature or None, direction="rtl", lang="ar")

    p.subject = " ".join((str(com.get("subject") or "").strip() or header.get("subject", "").strip()).split())
    if not p.subject:
        p.problems.append("no subject on the communication (and none in the body file's header)")
    elif header.get("subject") and header["subject"].strip() != p.subject:
        p.warnings.append(f"the body file's header gives a different subject: {header['subject'].strip()!r}; the record's subject is used")
    header_addresses = {a.lower() for key in ("to", "cc") for a in ADDRESS.findall(header.get(key, ""))}
    resolved = {_address_of(a) for a in p.to_addresses + p.cc_addresses}
    for extra in sorted(header_addresses - resolved):
        p.warnings.append(f"the body file's header names {extra}, which is not among the resolved recipients; the record's to/cc are used")

    p.in_reply_to, p.in_reply_to_id, p.references, thread_warnings = _thread(svc, com, p.to_addresses + p.cc_addresses)
    p.warnings.extend(thread_warnings)
    return p


# ---- preview -----------------------------------------------------------------------------------

def render_preview(p: Prepared, from_line: Optional[str] = None) -> str:
    com, apv = p.communication, p.approval
    lines = [f"{p.id}  outbound {com.get('channel') or 'email'}  status {com.get('status')}  classification {com.get('classification')}"]
    if p.personal_blocked:
        lines.append(f"Autonomy:    {p.action_class} is at level {p.level}, but Horus is set to write from a personal address: this email waits in the operator's queue (horus approvals) until the Supervisor approves it")
    elif p.direct:
        lines.append(f"Autonomy:    {p.action_class} is at level {p.level}: this email leaves without approval, with a blind copy to the operator")
    else:
        lines.append(f"Autonomy:    {p.action_class} is at level {p.level}: the Supervisor approves this email before it leaves")
    if apv:
        lines.append(f"Approval:    {apv['id']} {apv.get('status')} ({apv.get('action_class')}, risk {apv.get('risk_class')}) requested {str(apv.get('requested_at') or '')[:16]} by {apv.get('requested_by')}")
        lines.append(f"             {apv.get('summary') or ''}")
        if apv.get("status") == "approved":
            lines.append(f"             approved by {apv.get('decided_by')} on {str(apv.get('decided_at') or '')[:16]}")
    else:
        lines.append("Approval:    none" + (" yet: horus send puts it in the operator's queue" if p.personal_blocked else " (not needed; an audit record is written when the email is sent)" if p.direct else ""))
    if p.other_pending:
        lines.append(f"             also pending for this email, not decided by this command: {', '.join(p.other_pending)}")
    lines.append(f"From:        {from_line or '(mail settings not available)'}")
    lines.append("To:          " + (", ".join(_fmt_recipient(a, l) for a, l in p.to) or "none"))
    lines.append("Cc:          " + (", ".join(_fmt_recipient(a, l) for a, l in p.cc) or "none"))
    lines.append(f"Subject:     {p.subject or '(none)'}")
    lines.append(f"Format:      {'Arabic: right-to-left HTML with a plain-text alternative' if p.html else 'plain text'}" + (" · signature added from settings" if p.signature else ""))
    if p.in_reply_to:
        lines.append(f"Threading:   reply to {p.in_reply_to_id or 'the named message'} (In-Reply-To {p.in_reply_to})")
    else:
        lines.append("Threading:   new thread (no earlier sent email to these recipients carries a Message-ID)")
    lines.append("Attachments: " + (", ".join(f"{label} → {path}" for path, label in p.attachments) or "none"))
    lines.append(f"Sent today:  {p.sent_today} of {p.daily_cap} allowed in any 24 hours")
    if com.get("notes"):
        lines.append(f"Notes:       {str(com['notes']).strip()}")
    if p.dropped:
        lines.append(f"Not sent:    {len(p.dropped)} metadata line(s) below the letter: " + " | ".join(x.strip() for x in p.dropped))
    for w in p.warnings:
        lines.append(f"Warning:     {w}")
    body = p.body.rstrip("\n")
    lines.append(f"Body:        {p.body_path or '(none)'} ({len(body.splitlines())} lines, {len(body)} characters)")
    lines.append("-" * 72)
    lines.append(body or "(empty)")
    lines.append("-" * 72)
    if p.problems:
        lines.append("Cannot send until:")
        lines.extend(f"  - {x}" for x in p.problems)
    return "\n".join(lines)


def _fmt_recipient(address: str, label: str) -> str:
    return f"{address} ({label})" if label else address


# ---- actions -----------------------------------------------------------------------------------

def mail_settings():
    """The mail settings from backend/.env, or a SendError naming what is missing. Imported lazily."""
    try:
        from horus_mail.client import MailSettings
    except ImportError as exc:  # pragma: no cover - the package ships with the backend
        raise SendError(f"the mail package is not available: {exc}") from exc
    settings = MailSettings.load()
    missing = settings.missing()
    if missing:
        raise SendError("mail is not configured: " + ", ".join(missing) + ". Run ~/Horus/configure, or set them in backend/.env")
    return settings


def from_line() -> Optional[str]:
    try:
        settings = mail_settings()
    except SendError as exc:
        return f"({exc})"
    address = settings.from_address or settings.user
    personal = settings.personal_address() if hasattr(settings, "personal_address") else None
    if personal:
        from horus_mail.client import mask_address

        return f"{settings.from_name} <{mask_address(address)}> (a personal address, not the Horus mailbox)"
    return f"{settings.from_name} <{address}>"


def _require_sendable(p: Prepared) -> None:
    if p.problems:
        raise SendError("cannot send " + p.id + ":\n  - " + "\n  - ".join(p.problems))


@contextmanager
def _sending(svc: Service, com_id: str):
    """One sender at a time per email: a second process that tries to send the same record is refused, not queued."""
    path = svc.store.root / f".send-{com_id}.lock"
    with open(path, "a+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SendError(f"{com_id} is being sent by another process right now; check its status in a moment") from None
        try:
            fresh = svc.store.read("communications", com_id)
            if fresh.get("status") == "sent":
                raise SendError(f"{com_id} was already sent on {fresh.get('date')} (Message-ID {fresh.get('external_ref') or 'unknown'}); nothing to do")
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
    try:
        path.unlink()
    except OSError:
        pass


def queue_for_supervisor(svc: Service, p: Prepared, actor: Optional[str] = None) -> dict:
    """An email that may not leave on its own (Horus is set to write from a personal address) waits for the
    Supervisor: a `pending` approval, whatever the autonomy level says, so it is in `horus approvals`. One already
    pending for the email is reused. When the Horus mailbox exists, the next `horus send` turns it into the usual
    `not_required` audit record and sends; the Supervisor can send it at once with `horus send COM-… --approve`."""
    for approval in reversed(_approvals_for(svc, p.communication)):
        if approval.get("status") == "pending" and not expired(approval):
            return approval
    actor = actor or svc.actor
    record = {
        "target": {"collection": "communications", "id": p.id},
        "action_class": p.action_class,
        "risk_class": "high" if p.action_class == "decision_maker_email" else "medium",
        "summary": f"send: {p.subject}",
        "requested_by": actor,
        "requested_at": utcnow(),
        "autonomy_level_at_request": p.level,
        "status": "pending",
        "note": f"Horus is set to write from a personal address, so this email waits for the Supervisor (horus send {p.id} --approve) until the Horus mailbox exists",
    }
    return svc.create("approvals", record, actor=actor)


def send_direct(svc: Service, p: Prepared, actor: Optional[str] = None) -> dict:
    """Send an email whose action class is at `auto` or `notify`: no approval step. The audit record (`not_required`)
    is written first, the operator is blind-copied, and the communication is marked sent with its Message-ID."""
    actor = actor or svc.actor
    if actor_family(actor) not in SENDER_FAMILIES:
        raise SendError(f"{actor} may not send email: workers hand their drafts to the Principal")
    if not p.direct:
        raise SendError(f"{p.id} needs the Supervisor's approval: {p.action_class} is at level {p.level} in this engagement. Request the approval and stop; the Supervisor sends it with horus send {p.id} --approve")
    if p.personal_blocked and len(p.problems) == 1:
        queued = queue_for_supervisor(svc, p, actor)
        raise SendError(f"cannot send {p.id}: {p.problems[0]}. It now waits in the Supervisor's queue as {queued['id']} (horus approvals); carry on with other work")
    _require_sendable(p)
    settings = mail_settings()
    if p.level == "notify" and not settings.operator_email:
        raise SendError("level notify means the operator is told with a blind copy, and no operator address is set: set HORUS_OPERATOR_EMAIL (the operator runs ~/Horus/configure)")
    with _sending(svc, p.id):
        apv = svc.audit_approval({"collection": "communications", "id": p.id}, p.action_class, f"sent without approval: {p.subject}", actor=actor)
        if apv is None:  # the level changed between preparing and sending
            raise SendError(f"{p.id} needs the Supervisor's approval: the level for {p.action_class} is now {svc.autonomy_level(p.action_class)}")
        result = _send(svc, p, apv, settings, actor)
    result["approval_decided_now"] = False
    return result


def approve_and_send(svc: Service, p: Prepared, note: Optional[str] = None, actor: Optional[str] = None) -> dict:
    """Record the Supervisor's approval (if still pending), send, and mark the communication sent."""
    _require_sendable(p)
    settings = mail_settings()
    actor = actor or svc.actor
    apv = p.approval
    if apv is None:
        if not p.direct:
            raise SendError(f"{p.id} has no approval request to approve")
        # the level asks for nothing, but the Supervisor chose to approve this email: the record shows their decision
        apv = svc.request_approval({"collection": "communications", "id": p.id}, p.action_class, f"send: {p.subject}", actor=actor)
    decided = False
    if apv.get("status") in ("pending", "not_required"):
        apv = svc.decide_approval(apv["id"], "approved", note, actor=actor)
        decided = True
    elif apv.get("status") != "approved":
        raise SendError(f"approval {apv['id']} is {apv.get('status')}; it cannot be approved from here")
    elif expired(apv):
        raise SendError(f"approval {apv['id']} has expired; ask the Principal for a new request")
    with _sending(svc, p.id):
        result = _send(svc, p, apv, settings, actor)
    result["approval_decided_now"] = decided
    return result


def send_only(svc: Service, p: Prepared, actor: Optional[str] = None) -> dict:
    """Send an email whose approval was already approved (for example with `horus approve`)."""
    _require_sendable(p)
    settings = mail_settings()
    apv = p.approval
    if apv is None:
        raise SendError(f"{p.id} has no approval; " + ("send it with horus send " + p.id if p.direct else "the Principal must call request_approval on it first"))
    if apv.get("status") == "pending":
        raise SendError(f"approval {apv['id']} is still pending: use --approve to approve and send, or approve it first with horus approve {apv['id']}")
    if apv.get("status") != "approved" and not (p.direct and apv.get("status") == "not_required"):
        raise SendError(f"approval {apv['id']} is {apv.get('status')}; the email cannot be sent")
    if expired(apv):
        raise SendError(f"approval {apv['id']} has expired; ask the Principal for a new request")
    with _sending(svc, p.id):
        result = _send(svc, p, apv, settings, actor or svc.actor)
    result["approval_decided_now"] = False
    return result


def reject(svc: Service, p: Prepared, reason: str, actor: Optional[str] = None) -> dict:
    """Record a rejection with its reason and return the communication to draft."""
    if not (reason or "").strip():
        raise SendError("a reason is required to reject (--reason)")
    apv = p.approval
    if apv is None:
        raise SendError(f"{p.id} has no approval request to reject")
    if apv.get("status") not in ("pending", "not_required"):
        raise SendError(f"approval {apv['id']} is already {apv.get('status')}; only a pending approval can be rejected")
    actor = actor or svc.actor
    decided = svc.decide_approval(apv["id"], "rejected", reason, actor=actor)
    com = p.communication
    if com.get("status") != "draft":
        com = svc.update("communications", p.id, {"status": "draft"}, reason=f"rejected by {actor}: {reason}", actor=actor)
    return {"rejected": True, "id": p.id, "approval": decided["id"], "status": com.get("status")}


def _send(svc: Service, p: Prepared, apv: dict, settings, actor: str) -> dict:
    from horus_mail.client import MailClient

    recipients = {_address_of(a) for a in p.to_addresses + p.cc_addresses}
    operator = (getattr(settings, "operator_email", None) or "").strip()
    bcc = [operator] if operator and operator.lower() not in recipients else []
    attachments = [(path, p.attachment_names.get(str(path), path.name)) for path, _ in p.attachments]
    message_id = MailClient(settings).send(
        p.to_addresses,
        p.subject,
        p.body,
        cc=p.cc_addresses,
        html=p.html or False,
        attachments=attachments,
        in_reply_to=p.in_reply_to,
        bcc=bcc,
        references=p.references or None,
    )
    now = utcnow()
    direct = apv.get("status") == "not_required"
    reason = f"sent by {actor} without approval ({p.action_class} at level {p.level}), audit record {apv['id']}" if direct else f"sent from the console by {actor} under {apv['id']}"
    patch = {"status": "sent", "approval": apv["id"], "external_ref": message_id, "date": now}
    if p.in_reply_to_id and not p.communication.get("thread_ref"):
        patch["thread_ref"] = p.in_reply_to_id
    try:
        record = svc.update("communications", p.id, patch, reason=reason, actor=actor)
    except Exception as exc:
        raise SendError(f"THE EMAIL WAS SENT (Message-ID {message_id}) but {p.id} could not be marked sent: {exc}. Record it by hand: status sent, external_ref {message_id}, date {now.isoformat()}") from exc
    warnings = list(p.warnings)
    released = []
    for deliverable_id, v in p.releases:
        try:
            svc.release_version(deliverable_id, v, sent_in=p.id, actor=actor)
            released.append(f"{deliverable_id} v{v}")
        except Exception as exc:  # the email has left; say what is still to record
            warnings.append(f"{deliverable_id} v{v} went out with this email but could not be marked sent: {exc}")
    return {
        "sent": True,
        "id": p.id,
        "status": record.get("status"),
        "approval": apv["id"],
        "approval_status": apv.get("status"),
        "action_class": p.action_class,
        "level": p.level,
        "message_id": message_id,
        "to": p.to_addresses,
        "cc": p.cc_addresses,
        "bcc_operator": bool(bcc),
        "subject": p.subject,
        "language": p.language,
        "html": bool(p.html),
        "attachments": [str(path) for path, _ in p.attachments],
        "released": released,
        "in_reply_to": p.in_reply_to,
        "date": now,
        "warnings": warnings,
    }
