"""From a website request to an engagement Horus is working on: the folder, the state, the request in the inbox,
the acknowledgement to the requester in their language, and the hand-over to the autopilot, which starts the
Principal and keeps the engagement moving (autopilot.py).

The intake starts nothing itself any more. It opens the engagement in the language the requester chose on the
website (Arabic unless they chose English), acknowledges through the same sending path the Principal uses
(`horus send`: recorded in state, blind copy to the operator, right-to-left HTML for Arabic), switches the autopilot
on for the new engagement and marks it as waiting for its kick-off. The next autopilot pass starts it."""

from __future__ import annotations

import inspect
import json
import os
import re
import subprocess
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from . import autopilot, runner, texts
from .client import IntakeSettings, SiteClient, config_dir
from .countries import arabic_key, iso3


def ledger_file() -> Path:
    return config_dir() / "intake-ledger.json"


def log_file() -> Path:
    return config_dir() / "intake.log"


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def log(message: str) -> None:
    path = log_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"{now_iso()} {message}\n")


def notify_mac(title: str, text: str) -> None:
    """A macOS notification for the operator; silent when osascript is unavailable or HORUS_NO_NOTIFY is set."""
    if os.environ.get("HORUS_NO_NOTIFY"):
        return
    try:
        subprocess.run(["osascript", "-e", f"display notification {json.dumps(text)} with title {json.dumps(title)}"], check=False, capture_output=True, timeout=10, env=runner.child_env())
    except Exception:  # noqa: BLE001
        pass


# ---- naming ------------------------------------------------------------------------------------
# The folder name is Latin whatever language the request is in. Words that name what an Arabic-speaking government
# body does, after `arabic_key`, so `وزارة المالية` becomes `finance` and not a transliteration nobody can read.
AR_SLUG_WORDS = {
    "الماليه": "finance", "الصحه": "health", "التعليم": "education", "التربيه": "education", "النقل": "transport", "الاتصالات": "communications",
    "التخطيط": "planning", "الاستثمار": "investment", "الكهرباء": "electricity", "الطاقه": "energy", "البييه": "environment", "السياحه": "tourism",
    "الثقافه": "culture", "الزراعه": "agriculture", "الصناعه": "industry", "التجاره": "trade", "العدل": "justice", "الداخليه": "interior",
    "الخارجيه": "foreign-affairs", "الاسكان": "housing", "البترول": "petroleum", "العمل": "labour", "الشباب": "youth", "الرياضه": "sport",
    "التضامن": "solidarity", "التموين": "supply", "الري": "irrigation", "الاوقاف": "awqaf", "الطيران": "aviation", "التنميه": "development",
    "الضرايب": "tax", "الجمارك": "customs", "الاقتصاد": "economy", "المركزي": "central-bank", "الوزراء": "cabinet", "الرقابه": "oversight",
    "الاحصاء": "statistics", "المياه": "water", "الرقمي": "digital", "الرقميه": "digital", "التكنولوجيا": "technology", "المعلومات": "information",
    "السكان": "population", "الهجره": "migration", "الدفاع": "defence", "الاعلام": "media", "البلديات": "municipal", "البلديه": "municipal",
    "الموارد": "resources", "التعاون": "cooperation", "البحث": "research", "الاجتماعي": "social", "الاجتماعيه": "social", "المحليه": "local",
}


def _arabic_word(token: str) -> Optional[str]:
    """The English word for an Arabic one, also when it carries a joined particle (`والتعليم`, `للاستثمار`, `بالصحه`)."""
    forms = [token]
    if token.startswith("لل"):
        forms.append("ال" + token[2:])
    if token[:1] in ("و", "ب", "ل") and len(token) > 3:
        forms.append(token[1:])
        if token[1:].startswith("لل"):
            forms.append("ال" + token[3:])
    return next((AR_SLUG_WORDS[f] for f in forms if f in AR_SLUG_WORDS), None)


def slugify(text: str, limit: int = 18) -> str:
    raw = text or ""
    ascii_text = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode().lower()
    ascii_text = re.sub(r"\b(the|of|and|for|ministry|department|authority|agency|government|national|general|office)\b", " ", ascii_text)
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    if not slug:
        words = [word for word in (_arabic_word(w) for w in arabic_key(raw).split()) if word]
        slug = "-".join(dict.fromkeys(words))
    if len(slug) > limit:
        slug = slug[:limit].rsplit("-", 1)[0] if "-" in slug[:limit] else slug[:limit]
    return slug.strip("-") or "scope"


def derive_code(request: dict, engagements_dir: Path) -> str:
    """`EGY-2026-003-finance` for an engagement, `DEMO-2026-001-finance` for a demo; the number is one more than the highest used this year."""
    kind = request.get("kind") or "engagement"
    prefix = "DEMO" if kind == "demo" else (iso3(request.get("country") or "") or "INT")
    year = (request.get("received_at") or now_iso())[:4]
    existing = [p.name for p in engagements_dir.iterdir()] if engagements_dir.exists() else []
    used = [int(m.group(1)) for name in existing for m in [re.match(rf"^[A-Z]+-{year}-(\d{{3}})(-|$)", name)] if m]
    n = max(used, default=0) + 1
    slug = slugify(request.get("organisation") or "")
    while True:
        code = f"{prefix}-{year}-{n:03d}-{slug}"
        if code not in existing:
            return code
        n += 1


def engagement_name(request: dict) -> str:
    org = (request.get("organisation") or "").strip()
    first_line = next((ln.strip() for ln in (request.get("scope_text") or "").splitlines() if ln.strip()), "")
    if not first_line and request.get("attachment"):
        first_line = Path(request["attachment"].get("name", "")).stem.replace("_", " ").replace("-", " ").strip()
    first_line = re.sub(r"\s+", " ", first_line)[:90].rstrip(" .,;:،")
    if request.get("kind") == "demo":
        return f"Demo for {org}" + (f": {first_line}" if first_line else "")
    return f"{org}: {first_line}" if first_line else f"{org}: scope of work"


# ---- the ledger: what this Mac has already taken -------------------------------------------------
class Ledger:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or ledger_file()
        self.data: dict = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except ValueError:
                self.data = {}

    def has(self, request_id: str) -> bool:
        return request_id in self.data

    def get(self, request_id: str) -> dict:
        return self.data.get(request_id, {})

    def put(self, request_id: str, **fields) -> None:
        entry = self.data.setdefault(request_id, {})
        entry.update(fields)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, sort_keys=True), encoding="utf-8")


# ---- the engagement folder ---------------------------------------------------------------------
def init_engagement(folder: Path, code: str, request: dict, language: Optional[str] = None) -> str:
    """Create the engagement state in the language the requester chose. Returns the language that was set."""
    from horus_state.service import Service

    language = language if language in texts.LANGUAGES else texts.request_language(request)
    folder.mkdir(parents=True, exist_ok=True)
    country = iso3(request.get("country") or "") or (request.get("country") or "").strip()[:60] or "unknown"
    svc = Service(folder, actor="principal")
    options: dict = {"supervisors": [os.environ.get("USER", "supervisor")], "received": (request.get("received_at") or now_iso())[:10]}
    accepted = inspect.signature(svc.init_engagement).parameters
    if "language" in accepted:
        options["language"] = language  # the engagement's language switch (settings.language.primary)
    elif "languages" in accepted:
        options["languages"] = [language]  # a state package from before the switch: the first listed language decides
    svc.init_engagement(code, engagement_name(request), {"entity": (request.get("organisation") or "").strip()[:200], "country": country}, **options)
    return language


def write_request(folder: Path, request: dict, scope_file: Optional[Path]) -> Path:
    inbox = folder / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    kind = "demo request" if request.get("kind") == "demo" else "scope of work"
    if scope_file:
        document = scope_file.name
    elif request.get("attachment"):
        document = "(attached on the site but not downloaded: " + str(request["attachment"].get("name", "")) + ")"
    else:
        document = "(none attached)"
    language = texts.request_language(request)
    by_email = request.get("channel") == "email"
    if by_email:
        chosen = "the language of the email, as the front desk read it" if str(request.get("language") or "").strip() else "the default: the front desk named no language"
    else:
        chosen = "chosen on the website" if str(request.get("language") or "").strip() else "the default: the request named no language"
    lines = [
        f"# {'Email' if by_email else 'Website'} request {request.get('id', '')}: {kind}",
        "",
        f"- Received: {request.get('received_at', '')}",
        f"- Channel: email to the Horus mailbox, Message-ID {request.get('message_id') or '(unknown)'}, subject \"{request.get('subject') or ''}\"" if by_email else f"- Channel: web form at {request.get('page') or 'horushq.ai'}",
        f"- Requester: {request.get('name', '')}" + (f", {request['title']}" if request.get("title") else ""),
        f"- Email: {request.get('email', '')}",
    ]
    if request.get("phone"):
        lines.append(f"- Contact number: {request['phone']}")
    lines += [
        f"- Organisation: {request.get('organisation', '')}",
        f"- Country: {request.get('country', '') or '(not given)'}",
        f"- Language: {texts.language_name(language)} ({chosen})",
    ]
    if request.get("forwarded_by_operator"):
        lines.append("- Forwarded by the operator: the requester did not write to Horus themselves")
    if request.get("kind") == "demo" and request.get("preferred_week"):
        lines.append(f"- Preferred week: {request['preferred_week']}")
    lines.append(f"- Scope document: {document}")
    if by_email:
        lines.append("- The email itself and everything attached to it: inbox/email/")
    heading = "The request as the front desk summarised it" if by_email else "Scope as submitted"
    empty = "(no scope: a request for a call that presents Horus with a demo)" if request.get("kind") == "demo" else "(no text; see the document)"
    lines += ["", f"## {heading}", "", (request.get("scope_text") or empty).strip(), ""]
    path = inbox / "request.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    (inbox / "request.json").write_text(json.dumps(request, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def git_commit(folder: Path, message: str) -> None:
    """The engagement folder keeps its own history (it is not part of the Horus repository)."""
    env = runner.child_env()
    try:
        if not (folder / ".git").exists():
            subprocess.run(["git", "init", "-q"], cwd=folder, check=False, capture_output=True, timeout=30, env=env)
        subprocess.run(["git", "add", "-A"], cwd=folder, check=False, capture_output=True, timeout=60, env=env)
        subprocess.run(["git", "commit", "-q", "-m", message], cwd=folder, check=False, capture_output=True, timeout=60, env=env)
    except Exception:  # noqa: BLE001
        pass


# ---- the acknowledgement to the requester -----------------------------------------------------
ACK_BODY = "inbox/acknowledgement.md"
ACK_RECEIPT = "inbox/acknowledgement-sent.md"


def acknowledge(folder: Path, request: dict, code: str, *, scope_file: Optional[Path] = None, today: Optional[date] = None) -> dict:
    """Write the acknowledgement in the requester's language and send it from the engagement state, exactly as the
    Principal sends: `horus send` checks the recipient, blind-copies the operator, records the Message-ID and marks
    the communication sent. Nothing is sent around the state: when that path refuses or fails, no acknowledgement
    goes out, the reason is logged, and the Principal's first email opens with the thanks instead.

    Returns {"sent", "recorded", "communication", "message_id", "promised_by", "language", "why"}."""
    ack = texts.acknowledgement(request, code, scope_file=scope_file.name if scope_file else None, today=today, country=iso3(request.get("country") or ""))
    result = {"sent": False, "recorded": False, "communication": None, "message_id": None, "promised_by": ack["promised_by"], "language": ack["language"], "why": ""}
    body = folder / ACK_BODY
    body.parent.mkdir(parents=True, exist_ok=True)
    body.write_text(ack["text"], encoding="utf-8")
    try:
        from horus_state import send as sending
        from horus_state.service import Service
    except Exception as exc:  # noqa: BLE001
        result["why"] = f"the sending tools are not available: {exc}"
        return result
    svc = Service(folder, actor="system:intake")
    try:
        record = svc.create(
            "communications",
            {
                "channel": "email",
                "direction": "outbound",
                "from": "Horus",
                "to": [request["email"]],
                "date": datetime.now(timezone.utc),
                "subject": ack["subject"],
                "summary": f"Acknowledgement of the website request {request.get('id') or ''}: received and filed under {code}; first reading promised by the end of {ack['promised_by']}.".replace("  ", " "),
                "body_path": ACK_BODY,
                "classification": "client_pm",
                "action_class": "client_pm_email",
                "status": "draft",
                **({"thread_ref": request["message_id"]} if str(request.get("message_id") or "").startswith("<") else {}),
            },
        )
        result["communication"] = record["id"]
        prepared = sending.prepare(svc, record["id"])
        if not prepared.direct:
            result["why"] = f"this engagement holds client emails for approval ({prepared.action_class} is at level {prepared.level}); the draft is {record['id']}"
            svc.request_approval({"collection": "communications", "id": record["id"]}, prepared.action_class, "Acknowledgement of the website request (fixed text)", risk_class="low")
            return result
        sent = sending.send_direct(svc, prepared)
    except Exception as exc:  # noqa: BLE001
        text = " ".join(str(exc).split())
        if "WAS SENT" in text:  # it left, but the state could not be updated: say so, and never send it twice
            found = re.search(r"Message-ID\s+(<[^>]+>)", text)
            result.update(sent=True, message_id=found.group(1) if found else None, why=text[:300])
        else:
            result["why"] = text[:300]
            return result
    else:
        result.update(sent=True, recorded=True, message_id=sent.get("message_id"))
    lines = [
        "# Acknowledgement sent",
        "",
        f"- To: {request['email']}",
        f"- Sent: {now_iso()}",
        f"- Message-ID: {result['message_id'] or '(unknown)'}",
        f"- Subject: {ack['subject']}",
        f"- Language: {texts.language_name(ack['language'])}",
        f"- Promised by: {ack['promised_by']} (the end of that day): the first reading of the brief, the questions and the kick-off proposal",
        f"- Text: {ACK_BODY}",
        "",
    ]
    if result["recorded"]:
        lines.append(f"Recorded in the engagement state as {result['communication']} (sent; no approval needed at this engagement's autonomy level, blind copy to the operator).")
    else:
        lines.append(f"NOT recorded as sent in the engagement state ({result['why']}). The draft record is {result['communication']}: mark it sent, do not send it again.")
    (folder / ACK_RECEIPT).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return result


# ---- the hand-over to the autopilot --------------------------------------------------------------
def hand_over(folder: Path, by: str = "intake") -> None:
    """Switch the autopilot on for an engagement opened from the website and mark it as waiting for its kick-off."""
    autopilot.enable(folder, by=by)
    with autopilot.state_txn(folder) as state:
        state["pending"]["kickoff"] = True


# ---- orchestration -----------------------------------------------------------------------------
def process(request: dict, client: SiteClient, settings: IntakeSettings, ledger: Ledger, *, do_ack: bool = True, do_kickoff: bool = True) -> dict:
    rid = request.get("id") or "REQ-unknown"
    if ledger.has(rid):
        entry = ledger.get(rid)
        if not entry.get("acked"):
            try:
                client.ack(rid, "taken", entry.get("code"))
                ledger.put(rid, acked=True)
            except Exception as exc:  # noqa: BLE001
                log(f"{rid}: ack retry failed: {exc}")
        return {"id": rid, "code": entry.get("code"), "skipped": "already taken by this Mac"}

    settings.engagements_dir.mkdir(parents=True, exist_ok=True)
    code = derive_code(request, settings.engagements_dir)
    folder = settings.engagements_dir / code
    try:
        language = init_engagement(folder, code, request)
    except Exception as exc:  # noqa: BLE001
        log(f"{rid}: could not initialise {code}: {exc}")
        raise
    scope_file = None
    if request.get("attachment"):
        try:
            scope_file = client.download(rid, folder / "inbox", fallback_name=request["attachment"].get("name") or "scope")
        except Exception as exc:  # noqa: BLE001
            log(f"{code}: scope document download failed: {exc}")
    write_request(folder, request, scope_file)
    ledger.put(rid, code=code, folder=str(folder), taken_at=now_iso(), acked=False, language=language)
    try:
        client.ack(rid, "taken", code)
        ledger.put(rid, acked=True)
    except Exception as exc:  # noqa: BLE001
        log(f"{code}: ack failed, will retry: {exc}")
    git_commit(folder, f"Engagement {code} opened from website request {rid}")
    org = request.get("organisation") or "an organisation"
    log(f"{rid}: engagement {code} created for {org} ({request.get('kind')}, {texts.language_name(language)})")

    ack = {"sent": False, "why": "acknowledgements are switched off"}
    if do_ack and settings.auto_ack:
        try:
            ack = acknowledge(folder, request, code, scope_file=scope_file)
        except Exception as exc:  # noqa: BLE001
            ack = {"sent": False, "why": f"{type(exc).__name__}: {exc}"}
        if ack.get("sent"):
            log(f"{code}: acknowledgement sent to the requester in {texts.language_name(language)}" + ("" if ack.get("recorded") else f" (not recorded in state: {ack.get('why')})"))
        else:
            log(f"{code}: no acknowledgement sent: {ack.get('why')}")
        git_commit(folder, "Acknowledgement of the website request")
    started = False
    if do_kickoff and settings.autostart:
        hand_over(folder)
        started = True
        log(f"{code}: autopilot on; the kick-off starts at the next pass")
    ledger.put(rid, acknowledged=bool(ack.get("sent")), autopilot=started)
    what = "demo request" if request.get("kind") == "demo" else "engagement"
    notify_mac("Horus", f"New {what} {code} from {org}." + (" Horus is starting on it." if started else f" Horus has not been started on it: ~/Horus/autopilot on {code}"))
    return {"id": rid, "code": code, "folder": str(folder), "language": language, "scope_file": str(scope_file) if scope_file else None, "acknowledged": bool(ack.get("sent")), "autopilot": started}


def open_from_email(request: dict, settings: IntakeSettings, *, source: Optional[Path] = None, do_ack: bool = True, do_kickoff: bool = True, ledger: Optional[Ledger] = None) -> dict:
    """Open an engagement (or a demo) for a request the front desk read in the Horus mailbox, exactly as a website
    request is opened: the folder and its state, the request record, the email and its attachments in inbox/email/,
    the acknowledgement in the requester's own thread, and the autopilot on for the kick-off. `request` carries the
    same keys as a website request, with channel "email" and the Message-ID of the email."""
    from . import frontdesk

    ledger = ledger or Ledger()
    rid = request.get("id") or "MAIL-unknown"
    if ledger.has(rid):
        return {"id": rid, "code": ledger.get(rid).get("code"), "skipped": "already opened from this email"}
    settings.engagements_dir.mkdir(parents=True, exist_ok=True)
    code = derive_code(request, settings.engagements_dir)
    folder = settings.engagements_dir / code
    try:
        language = init_engagement(folder, code, request)
    except Exception as exc:  # noqa: BLE001
        log(f"{rid}: could not initialise {code}: {exc}")
        return {"id": rid, "code": None, "error": f"could not initialise {code}: {exc}"}
    scope_file = None
    if source is not None:
        try:
            frontdesk.copy_fetched(source, folder / "inbox" / "email")
            scope_file = frontdesk.pick_scope_file(folder / "inbox" / "email")
        except OSError as exc:
            log(f"{code}: the email's files could not be copied: {exc}")
    write_request(folder, request, scope_file)
    ledger.put(rid, code=code, folder=str(folder), taken_at=now_iso(), acked=True, language=language, channel="email")
    git_commit(folder, f"Engagement {code} opened from an email ({rid})")
    org = request.get("organisation") or "an organisation"
    log(f"{rid}: engagement {code} opened from an email for {org} ({request.get('kind')}, {texts.language_name(language)})")
    ack = {"sent": False, "why": "the front desk asked for no acknowledgement"}
    if do_ack and settings.auto_ack:
        try:
            ack = acknowledge(folder, request, code, scope_file=scope_file)
        except Exception as exc:  # noqa: BLE001
            ack = {"sent": False, "why": f"{type(exc).__name__}: {exc}"}
        log(f"{code}: " + ("acknowledgement sent in the requester's thread" if ack.get("sent") else f"no acknowledgement sent: {ack.get('why')}"))
        git_commit(folder, "Acknowledgement of the email request")
    started = False
    if do_kickoff and settings.autostart:
        hand_over(folder, by="frontdesk")
        started = True
    ledger.put(rid, acknowledged=bool(ack.get("sent")), autopilot=started)
    what = "demo request" if request.get("kind") == "demo" else "engagement"
    notify_mac("Horus", f"New {what} {code} from {org}, by email." + (" Horus is starting on it." if started else ""))
    return {"id": rid, "code": code, "folder": str(folder), "language": language, "acknowledged": bool(ack.get("sent")), "autopilot": started}


def _pull_state_file() -> Path:
    return config_dir() / "intake-state.json"


def note_pull(error: Optional[str]) -> bool:
    """Remember whether the last look at the site failed, so the same failure is logged once and not every two minutes.
    Returns True when this is news (a new failure, a different one, or the first success after failures)."""
    path = _pull_state_file()
    try:
        before = json.loads(path.read_text(encoding="utf-8")).get("pull_error")
    except (OSError, ValueError, AttributeError):
        before = None
    if (error or None) == (before or None):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"pull_error": error or None, "since": now_iso()}), encoding="utf-8")
    return True


def pull(client: SiteClient, settings: IntakeSettings, *, do_ack: bool = True, do_kickoff: bool = True, ledger: Optional[Ledger] = None) -> list[dict]:
    ledger = ledger or Ledger()
    results = []
    for request in client.pending():
        try:
            results.append(process(request, client, settings, ledger, do_ack=do_ack, do_kickoff=do_kickoff))
        except Exception as exc:  # noqa: BLE001
            log(f"{request.get('id')}: failed: {exc}")
            results.append({"id": request.get("id"), "error": str(exc)})
    return results
