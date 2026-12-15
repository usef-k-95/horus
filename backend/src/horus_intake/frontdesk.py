"""The front desk: the answer to everything in the Horus mailbox that belongs to no engagement.

The watcher reads the mailbox on every pass, whether or not an engagement is switched on. Mail for an engagement goes
to that engagement. Mail a person wrote that belongs to none (no auto-reply, bounce, list mail or no-reply sender)
is queued here, and the front desk, an unattended Principal session in its own folder (~/Horus/frontdesk, with its
own state, so `horus send` and its safeguards apply as everywhere), reads each message and does one of four things:

* a scope of work, or a request for Horus to take on a piece of work: a hand-off that opens an engagement exactly as
  a scope sent through the website does (the folder, the request record, the documents, the acknowledgement in the
  requester's own thread, and the autopilot switched on for the kick-off);
* a request to see Horus at work: the same, as a demo;
* a message about an engagement that the matcher could not place (a new address, a forwarded thread): a hand-off
  that delivers it to that engagement, whose own session answers it;
* anything else a person wrote to Horus (a question, a partnership, the press): it answers it itself.

Spam, sales pitches and mail not meant for Horus get no answer; the session says why in its checkpoint.

A hand-off is a small JSON file the session writes into `handoff/` in its folder. The watcher checks it and acts on
it at its next pass (within two minutes), then moves it to `handoff/done/` with what happened. The session never
opens an engagement itself, and a hand-off can name as the requester only the sender of the message, unless the
operator forwarded it."""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import inbox, reader

CODE = "HORUS-FRONTDESK"
NAME = "Horus front desk"
# It answers at once, day and night, and never continues on its own: it wakes for new mail, and for a follow-up time
# it sets itself. The operator can change these with `~/Horus/autopilot budget HORUS-FRONTDESK`.
BUDGET = {"quiet_hours": "none", "max_runs_per_day": 40, "max_continue_per_day": 0, "max_turns": 80, "continue_gap_minutes": 5}
KINDS = ("engagement", "demo")
NOREPLY = re.compile(r"^(?:no[-_.]?reply|do[-_.]?not[-_.]?reply|mailer[-_.]?daemon|postmaster|bounces?|notifications?|alerts?|newsletters?)(?:[-_.+][^@]*)?@", re.I)
DOCUMENTS = (".pdf", ".docx", ".doc", ".odt", ".rtf", ".txt", ".md", ".xlsx", ".xls", ".csv", ".pptx", ".ppt")

README = """# Horus front desk

Horus answers here what reaches the Horus mailbox and belongs to no engagement: general questions, requests to see
Horus at work, scopes of work sent by email, and replies the watcher could not place. The watcher queues each message,
an unattended Horus session reads it and acts, and every email it sends is recorded in this folder's state, with a
blind copy to the operator.

- `handoff/`: what the session asked the watcher to do (open an engagement, route a message); `handoff/done/` keeps
  each one with its result.
- `FACTS.md`: the contact details the session may give, written by the watcher from the website's own text.
- `.horus/`: the state (communications, checkpoints) and `.horus/autopilot/` the runs.

Status: `~/Horus/autopilot status HORUS-FRONTDESK`. Switch it off: `~/Horus/autopilot off HORUS-FRONTDESK`.
"""


def folder_for(settings) -> Path:
    """`~/Horus/frontdesk` next to the engagements folder (HORUS_FRONTDESK_DIR moves it)."""
    forced = os.environ.get("HORUS_FRONTDESK_DIR")
    if forced:
        return Path(forced).expanduser()
    return Path(settings.engagements_dir).expanduser().parent / "frontdesk"


def exists(path: Path) -> bool:
    return (Path(path) / ".horus" / "engagement.yaml").is_file()


def is_frontdesk(path: Optional[Path]) -> bool:
    if not path or not exists(path):
        return False
    return str(reader.read_yaml(Path(path) / ".horus" / "engagement.yaml").get("code") or "") == CODE


def is_noreply(address: str) -> bool:
    return bool(address) and bool(NOREPLY.match(address.strip().lower()))


def operator_addresses() -> set[str]:
    # the same person the mail client blind-copies: HORUS_OPERATOR_EMAIL, else the address intake notices go to
    return reader.addresses(os.environ.get("HORUS_OPERATOR_EMAIL") or os.environ.get("HORUS_INTAKE_NOTIFY_EMAIL"))


def ensure(path: Path) -> Path:
    """The front desk with its own state, created the first time a message is queued for it. Its autopilot is
    switched on unless the operator switched it off."""
    from . import autopilot

    path = Path(path)
    if not exists(path):
        from horus_state.service import Service

        path.mkdir(parents=True, exist_ok=True)
        svc = Service(path, actor="system:intake")
        options: dict = {"supervisors": [os.environ.get("USER", "supervisor")]}
        params = inspect.signature(svc.init_engagement).parameters
        if "language" in params:
            options["language"] = "ar"
        if "received" in params:
            options["received"] = reader.utcnow().date().isoformat()
        svc.init_engagement(CODE, NAME, {"entity": "Horus", "country": "EGY"}, **options)
        (path / "handoff" / "done").mkdir(parents=True, exist_ok=True)
        (path / "README.md").write_text(README, encoding="utf-8")
        autopilot.log(f"{CODE}: the front desk was opened at {path}")
    switch = autopilot.read_switch(path)
    if switch.get("enabled") is not True and not switch.get("disabled_by"):
        autopilot.enable(path, by="frontdesk")
        switch = autopilot.read_switch(path)
        switch.setdefault("budget", dict(BUDGET))
        autopilot._write(autopilot.switch_path(path), switch)
        with autopilot.state_txn(path) as state:
            state["pending"]["kickoff"] = False  # the front desk has nothing to start: it wakes for mail and its own follow-ups
    write_facts(path)
    return path


def site_facts() -> dict:
    """The contact address and numbers as the website shows them (web/content/shared.py), so the front desk never
    gives a detail the site does not."""
    from .client import BACKEND

    facts = {"email": "horus@horushq.ai", "phones": [], "site": "https://horushq.ai/", "site_en": "https://horushq.ai/en/"}
    try:
        text = (BACKEND.parent / "web" / "content" / "shared.py").read_text(encoding="utf-8")
    except OSError:
        return facts
    found = re.search(r'^CONTACT\s*=\s*"([^"]+)"', text, flags=re.M)
    if found:
        facts["email"] = found.group(1)
    phones = re.search(r"^PHONES\s*=\s*\[(.*?)\]\s*$", text, flags=re.M | re.S)
    if phones:
        facts["phones"] = [shown for _, shown in re.findall(r'\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*\)', phones.group(1))]
    return facts


def write_facts(path: Path) -> None:
    facts = site_facts()
    lines = [
        "# What the front desk may give as contact details",
        "",
        "Written by the watcher from the website's own text; it is rewritten on every pass, so do not edit it.",
        "",
        f"- Email: {facts['email']}",
        *[f"- Telephone: {p}" for p in facts["phones"]],
        f"- Website (Arabic): {facts['site']}",
        f"- Website (English): {facts['site_en']}",
        f"- Send a scope of work: the form at {facts['site']}#start (or {facts['site_en']}#start), or reply with the scope attached",
        f"- Ask for a demo: the second form at the same place, or reply to say so",
        "",
    ]
    target = Path(path) / "FACTS.md"
    text = "\n".join(lines)
    try:
        if target.read_text(encoding="utf-8") == text:
            return
    except OSError:
        pass
    target.write_text(text, encoding="utf-8")


# ---- the queue ------------------------------------------------------------------------------------------------
def _mail_log(path: Path) -> Path:
    from . import autopilot

    return autopilot.ap_dir(path) / "mail.jsonl"


def queue(path: Path, message: "inbox.Message", why: str, now: datetime, message_id: Optional[str] = None) -> bool:
    """Put one message on the front desk's list. False when it was already there or handled. `message_id` is the
    Message-ID exactly as the sender wrote it (the key is lower-cased), so a reply can name it in In-Reply-To."""
    from . import autopilot

    ensure(path)
    entry = {**message.brief(), "sender": message.sender, "how": "frontdesk", "detail": why, "matched_at": reader.iso(now), "operator": message.sender in operator_addresses()}
    original = re.search(r"<[^<>\s]+@[^<>\s]+>", str(message_id or ""))
    if original:
        entry["message_id"] = original.group(0)
    with autopilot.state_txn(path) as state:
        known = {m.get("key") for m in state["pending"]["messages"] if isinstance(m, dict)} | set(state["done"].get("messages") or [])
        if message.key in known:
            return False
        state["pending"]["messages"].append(entry)
    log = _mail_log(path)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return True


def known_message(path: Path, ref: str) -> Optional[dict]:
    """A message the front desk was given, by its key (Message-ID) or its mailbox id."""
    ref = str(ref or "").strip()
    if not ref:
        return None
    wanted = {ref, ref.strip("<>").lower()}
    found = None
    try:
        with _mail_log(path).open("r", encoding="utf-8", errors="ignore") as fh:
            for raw in fh:
                try:
                    entry = json.loads(raw)
                except ValueError:
                    continue
                if wanted & {str(entry.get("key") or ""), str(entry.get("id") or "")}:
                    found = entry
    except OSError:
        return None
    return found


# ---- hand-offs ------------------------------------------------------------------------------------------------
def process_handoffs(settings, now: Optional[datetime] = None) -> list[dict]:
    """Act on what the front desk asked for since the last pass. Each file is handled once and kept in handoff/done/."""
    from . import autopilot

    path = folder_for(settings)
    box = path / "handoff"
    if not box.is_dir():
        return []
    now = now or reader.utcnow()
    results = []
    for item in sorted(box.glob("*.json")):
        try:
            data = json.loads(item.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not a JSON object")
        except (OSError, ValueError) as exc:
            data, result = {"file": item.name}, {"ok": False, "why": f"unreadable hand-off: {exc}"}
        else:
            try:
                result = handle(data, settings, path, now)
            except Exception as exc:  # noqa: BLE001
                result = {"ok": False, "why": f"{type(exc).__name__}: {exc}"}
        done = box / "done"
        done.mkdir(parents=True, exist_ok=True)
        stamp = now.astimezone().strftime("%Y%m%d-%H%M%S")
        (done / f"{stamp}-{item.name}").write_text(json.dumps({**data, "result": result, "processed_at": reader.iso(now)}, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        try:
            item.unlink()
        except OSError:
            pass
        autopilot.log(f"{CODE}: hand-off {item.name}: " + (result.get("what") or "") + ("" if result.get("ok") else f" refused: {result.get('why')}"))
        results.append(result)
    return results


def handle(data: dict, settings, path: Path, now: datetime) -> dict:
    action = str(data.get("action") or "").strip().lower()
    message = known_message(path, data.get("message") or "")
    if message is None:
        return {"ok": False, "why": "the hand-off names no message the front desk was given (use the id or the key from the wake message)"}
    if action == "route":
        return route(settings, message, str(data.get("engagement") or "").strip(), now)
    if action == "open":
        return open_engagement(settings, path, message, data, now)
    return {"ok": False, "why": f"unknown action {action!r}: use open or route"}


def find_engagement(settings, code: str) -> Optional[Path]:
    """The engagement folder for a code (the full code or its short form, EGY-2026-004)."""
    code = code.strip()
    if not code:
        return None
    for folder in reader.list_engagements(settings.engagements_dir):
        own = str(reader.read_yaml(folder / ".horus" / "engagement.yaml").get("code") or folder.name)
        if code.lower() in (own.lower(), folder.name.lower()) or re.match(rf"^{re.escape(code.lower())}(?:-|$)", own.lower()):
            return folder
    return None


def deliver(folder: Path, message: dict, how: str, detail: str, now: datetime, by: str = "frontdesk") -> dict:
    """Put a message on an engagement's list, switching its autopilot on first unless the operator switched it off."""
    from . import autopilot

    switch = autopilot.read_switch(folder)
    if switch.get("enabled") is not True:
        if switch.get("disabled_by"):
            return {"ok": False, "why": f"the operator switched the autopilot off for {folder.name}; the message is left for them"}
        autopilot.enable(folder, by=by, now=now)
        autopilot.log(f"{folder.name}: autopilot switched on because a message arrived for it ({how})")
    brief = {k: message.get(k) for k in ("key", "id", "from", "subject", "date", "has_attachments", "automatic")}
    with autopilot.state_txn(folder) as state:
        known = {m.get("key") for m in state["pending"]["messages"] if isinstance(m, dict)} | set(state["done"].get("messages") or [])
        if brief["key"] in known:
            return {"ok": True, "what": f"already with {folder.name}"}
        state["pending"]["messages"].append({**brief, "how": how, "detail": detail, "matched_at": reader.iso(now)})
    return {"ok": True, "what": f"delivered to {folder.name}"}


def route(settings, message: dict, code: str, now: datetime) -> dict:
    folder = find_engagement(settings, code)
    if folder is None:
        return {"ok": False, "why": f"no engagement {code!r} in {settings.engagements_dir}"}
    status = str(reader.read_yaml(folder / ".horus" / "engagement.yaml").get("status") or "active")
    if status != "active":
        return {"ok": False, "why": f"{folder.name} is {status}"}
    result = deliver(folder, message, "frontdesk", "the front desk placed it here", now)
    if result.get("ok"):
        result["engagement"] = folder.name
    return result


def request_id(message: dict) -> str:
    digest = hashlib.sha1(str(message.get("key") or message.get("id") or "").encode("utf-8")).hexdigest()[:10]
    day = (reader.parse_time(message.get("date")) or reader.utcnow()).strftime("%Y%m%d")
    return f"MAIL-{day}-{digest}"


def open_engagement(settings, path: Path, message: dict, data: dict, now: datetime) -> dict:
    """Open an engagement (or a demo) from an email, the way a website request is opened."""
    from . import engage, texts

    kind = str(data.get("kind") or "engagement").strip().lower()
    if kind not in KINDS:
        return {"ok": False, "why": f"kind must be one of {', '.join(KINDS)}"}
    person = data.get("requester") if isinstance(data.get("requester"), dict) else {}
    sender = str(message.get("sender") or "").lower()
    email = next(iter(sorted(reader.addresses(person.get("email")))), "") or sender
    if not email or "@" not in email:
        return {"ok": False, "why": "no requester address"}
    if email != sender and sender not in operator_addresses():
        return {"ok": False, "why": f"the requester must be the sender of the message ({sender or 'unknown'}) unless the operator forwarded it"}
    language = str(data.get("language") or "").strip().lower()
    request = {
        "id": request_id(message),
        "kind": kind,
        "channel": "email",
        "received_at": message.get("date") or reader.iso(now),
        "name": str(person.get("name") or "").strip()[:160],
        "title": str(person.get("title") or "").strip()[:120],
        "email": email,
        "phone": str(person.get("phone") or "").strip()[:40],
        "organisation": str(person.get("organisation") or data.get("organisation") or "").strip()[:200],
        "country": str(person.get("country") or data.get("country") or "").strip()[:60],
        "language": language if language in texts.LANGUAGES else "",
        "scope_text": str(data.get("summary") or "").strip()[:20000],
        "message_id": message.get("message_id") or (f"<{message['key']}>" if "@" in str(message.get("key") or "") and not str(message.get("key")).startswith("id:") else None),
        "subject": message.get("subject") or "",
        "page": "the Horus mailbox",
        "forwarded_by_operator": sender in operator_addresses() and email != sender,
    }
    fetched = str(data.get("fetched") or "").strip()
    source = (path / fetched).resolve() if fetched else None
    if source is not None and (not source.is_dir() or path.resolve() not in source.parents):
        source = None
    result = engage.open_from_email(request, settings, source=source, do_ack=bool(data.get("acknowledge", True)))
    what = f"opened {result.get('code')} ({kind}) for {request['organisation'] or email}" if result.get("code") else ""
    return {"ok": bool(result.get("code")), "what": what or result.get("skipped") or "", "why": result.get("error") or "", **{k: v for k, v in result.items() if k in ("code", "acknowledged", "autopilot", "skipped")}}


def pick_scope_file(folder: Path) -> Optional[Path]:
    """The first document among what came with the email, for the acknowledgement's wording."""
    for p in sorted(Path(folder).rglob("*")):
        if p.is_file() and p.suffix.lower() in DOCUMENTS and p.name != "message.txt":
            return p
    return None


def copy_fetched(source: Path, dest: Path) -> list[Path]:
    """Copy what `horus-mail fetch` saved (the text and the attachments) into the engagement's inbox."""
    dest.mkdir(parents=True, exist_ok=True)
    copied = []
    for p in sorted(Path(source).rglob("*")):
        if p.is_file() and not p.is_symlink():
            target = dest / p.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)
            copied.append(target)
    return copied
