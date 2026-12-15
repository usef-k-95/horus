"""The scheduling operations Horus uses: schedule, reschedule (update), cancel, status and slots.

Each takes an engagement workspace and a meeting id (MTG-…). The meeting record in the engagement state gives
the participants and their email addresses; this module creates the meeting on Google Meet or Zoom, sends the
invitation, and writes back what the state schema holds (join_url, platform, scheduled_at, status, the
scheduling block). Everything else (event id, conference details, the invitation's UID and sequence, guests'
answers, history) is kept in <engagement>/meetings/<MTG-id>/calendar.json.

Safeguards:
* Guests are only the people on the meeting record. There is no way to add an address from the command line.
* The autonomy level of the action class `meeting_scheduling` decides: `approve` needs an approved approval
  that matches exactly what is about to be sent, and otherwise stops; `auto` and `notify` proceed and leave a
  `not_required` approval; `notify` also tells the operator; `human` stops.
* A paused engagement sends nothing.
* Running a command twice never creates a second meeting or a second round of invitations."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, make_msgid
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from . import ics, slots as slots_mod, wording
from .config import SETUP_COMMAND, CalendarSettings
from .errors import ApprovalRequired, CalendarError, NotConfigured
from .google import EventExists, GoogleCalendar, GoogleMeet, build_google_auth, conference_state, utc_stamp
from .net import Http
from .zoom import ZoomAuth, ZoomClient

ACTION_CLASS = "meeting_scheduling"
DEFAULT_TIMEZONE = slots_mod.DEFAULT_TIMEZONE
DEFAULT_DURATION = {"kickoff": 60, "pm_checkin": 30, "steering": 60, "interview": 45, "workshop": 120, "readout": 60, "final_presentation": 90, "internal": 30}
OPEN_STATUSES = ("proposed", "requested", "scheduled", "cancelled")
CONFERENCE_WAIT = (1, 1, 2, 3, 5, 8, 10, 10, 10, 10)  # seconds between looks at a pending Meet link: about a minute
_MEETING_ID = re.compile(r"^[A-Za-z]{2,6}-\d{1,8}$")


# =============================================================================================
# small helpers
# =============================================================================================
def as_utc(value: Any) -> Optional[datetime]:
    """A datetime in UTC from what the state store or a JSON file holds (datetime or ISO text; naive means UTC)."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        moment = value
    else:
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


def parse_start(text: str, timezone_name: str) -> datetime:
    """A start time as typed: "2026-12-20 10:00" or "2026-12-20T10:00" means local time in `timezone_name`;
    a value with an offset or a Z keeps it."""
    raw = (text or "").strip()
    candidate = raw.replace(" ", "T", 1) if re.match(r"^\d{4}-\d{2}-\d{2} \d", raw) else raw
    if candidate.endswith("Z"):
        candidate = candidate[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise CalendarError(f"'{text}' is not a date and time.", hint="Write it as 2026-12-20 10:00 (local time) or 2026-12-20T10:00:00+02:00.", code="bad_time") from exc
    if not re.search(r"\d{2}:\d{2}", candidate):
        raise CalendarError(f"'{text}' has a date but no time of day.", hint="Write it as 2026-12-20 10:00.", code="bad_time")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=slots_mod.zone(timezone_name))
    return moment.astimezone(timezone.utc)


def outside_working_hours(start: datetime, minutes: int, hours: slots_mod.WorkingHours = slots_mod.WorkingHours()) -> Optional[str]:
    """Why a meeting at `start` falls outside the client's working week (Sunday to Thursday, 09:00 to 17:00 in Cairo,
    the rule `slots` proposes times by), or None when it does not."""
    local = start.astimezone(slots_mod.zone(hours.timezone_name))
    end = local + timedelta(minutes=minutes)
    when = f"{local.strftime('%A %d %B %Y, %H:%M')} to {end.strftime('%H:%M')} Cairo time"
    if local.weekday() not in hours.weekdays:
        return f"The chosen time, {when}, falls on a {local.strftime('%A')}, outside the client's working week (Sunday to Thursday)"
    if local.time() < hours.start or end.time() > hours.end or end.date() != local.date():
        return f"The chosen time, {when}, is outside working hours (09:00 to 17:00 Cairo time)"
    return None


def new_event_id() -> str:
    """A Google Calendar event id (lowercase base32hex: a-v and 0-9), chosen here so that a repeated create is harmless."""
    return "horus" + base64.b32hexencode(secrets.token_bytes(15)).decode("ascii").lower()


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _digest(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]


def engagement_language(svc: Any) -> dict:
    """{"primary", "numerals"} for the engagement: the shared helper when present, else the engagement record."""
    try:
        from horus_state.language import engagement_language as shared

        block = shared(svc)
        return {"primary": "ar" if block.get("primary") == "ar" else "en", "numerals": block.get("numerals") or "latn"}
    except ImportError:
        pass
    eng = svc.store.read("engagement")
    block = ((eng.get("settings") or {}).get("language")) or {}
    primary = block.get("primary") or ((eng.get("languages") or ["ar"])[0])
    return {"primary": "ar" if str(primary).lower().startswith("ar") else "en", "numerals": block.get("numerals") or "latn"}


# =============================================================================================
# the scheduler
# =============================================================================================
class Scheduler:
    def __init__(
        self,
        workspace: Path | str,
        *,
        settings: Optional[CalendarSettings] = None,
        http: Optional[Http] = None,
        state: Any = None,
        actor: str = "principal",
        clock: Callable[[], float] = time.time,
        mail_settings: Any = None,
        smtp_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        self.workspace = Path(workspace).expanduser()
        self.settings = settings or CalendarSettings.load()
        self.http = http or Http()
        self.clock = clock
        if state is None:
            from horus_state.service import Service

            state = Service(self.workspace, actor=actor, session_id="horus-calendar")
        self.svc = state
        self._mail_settings = mail_settings
        self.smtp_factory = smtp_factory
        self._google: Optional[tuple[GoogleCalendar, GoogleMeet]] = None
        self._zoom: Optional[ZoomClient] = None

    # ---- time, clients, files ----------------------------------------------------------------
    def now(self) -> datetime:
        return datetime.fromtimestamp(self.clock(), timezone.utc)

    def google(self) -> tuple[GoogleCalendar, GoogleMeet]:
        if self._google is None:
            auth = build_google_auth(self.settings, self.http, clock=self.clock)
            self._google = (GoogleCalendar(auth, self.http), GoogleMeet(auth, self.http))
        return self._google

    def zoom(self) -> ZoomClient:
        if self._zoom is None:
            missing = self.settings.zoom_missing()
            if missing:
                raise NotConfigured(missing[0])
            s = self.settings
            self._zoom = ZoomClient(ZoomAuth(s.zoom_account_id or "", s.zoom_client_id or "", s.zoom_client_secret or "", self.http, clock=self.clock), self.http)
        return self._zoom

    def mail(self) -> Any:
        if self._mail_settings is None:
            self._mail_settings = ics.load_mail_settings()
        return self._mail_settings

    def mail_ready(self) -> bool:
        try:
            return not ics.mail_missing(self.mail())
        except Exception:
            return False

    def _folder(self, meeting_id: str) -> Path:
        return self.workspace / "meetings" / meeting_id

    def calendar_file(self, meeting_id: str) -> Path:
        return self._folder(meeting_id) / "calendar.json"

    def load_calendar(self, meeting_id: str) -> dict:
        path = self.calendar_file(meeting_id)
        if not path.is_file():
            return {"schema": 1, "meeting": meeting_id, "state": "none", "history": [], "approval_requests": {}}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise CalendarError(
                f"The file {path} is damaged and cannot be read.",
                hint="Do not delete it: it holds the identifiers of the meeting Horus created. Open it, repair the JSON, or restore it from a backup.",
                code="calendar_file",
            ) from exc
        data.setdefault("history", [])
        data.setdefault("approval_requests", {})
        data.setdefault("state", "none")
        return data

    def save_calendar(self, meeting_id: str, data: dict) -> None:
        data["updated_at"] = iso(self.now())
        _atomic_write(self.calendar_file(meeting_id), json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n")

    def _log(self, cal: dict, action: str, **detail: Any) -> None:
        cal["history"].append({"at": iso(self.now()), "action": action, **{k: v for k, v in detail.items() if v is not None}})

    # ---- the meeting record ------------------------------------------------------------------
    def meeting(self, meeting_id: str) -> dict:
        if not _MEETING_ID.match(meeting_id or ""):
            raise CalendarError(f"'{meeting_id}' is not a meeting id.", hint="Meeting ids look like MTG-001. List them with: horus list meetings.", code="bad_meeting_id")
        try:
            return self.svc.get("meetings", meeting_id)
        except Exception as exc:
            if type(exc).__name__ in ("NotFound", "FileNotFoundError", "KeyError"):
                raise CalendarError(
                    f"There is no meeting {meeting_id} in the engagement at {self.workspace}.",
                    hint="Check the meeting id and that --workspace points at the engagement folder.",
                    code="meeting_not_found",
                ) from exc
            raise

    def guests(self, meeting: dict, *, allow_missing_email: bool = False) -> tuple[list[dict], list[str]]:
        """The people to invite, taken only from the meeting record: (guests, notes). Raises when a client or
        stakeholder participant has no usable email address, unless `allow_missing_email` is set."""
        guests: list[dict] = []
        notes: list[str] = []
        lacking: list[str] = []
        seen: set[str] = set()
        for index, participant in enumerate(meeting.get("participants") or [], start=1):
            role = participant.get("role") or "stakeholder"
            if role == "horus":
                continue
            name, email, ref = participant.get("name"), participant.get("email"), participant.get("stakeholder")
            if ref and (not email or not name):
                try:
                    person = self.svc.get("stakeholders", ref)
                    name = name or person.get("name")
                    email = email or ((person.get("contact") or {}).get("email"))
                except Exception:
                    pass
            label = name or ref or f"participant {index}"
            email = (email or "").strip()
            if not email or not ics.valid_email(email):
                problem = f"{label} has no email address" if not email else f"{label} has an email address that is not valid ({email})"
                if role in ("client", "stakeholder"):
                    lacking.append(problem)
                else:
                    notes.append(f"{problem} on the meeting record and was not invited.")
                continue
            if email.lower() in seen:
                continue
            seen.add(email.lower())
            guests.append({"email": email, "name": name, "role": role, "stakeholder": ref, "response": "needsAction"})
        if lacking and not allow_missing_email:
            raise CalendarError(
                "Not everyone can be invited: " + "; ".join(lacking) + ".",
                hint="Add the email address to the participant on the meeting record (or to the stakeholder's contact), then run the command again. To invite only the others, add --allow-missing-email.",
                code="guest_without_email",
                detail={"missing": lacking},
            )
        notes.extend(f"{problem} and was not invited." for problem in lacking)
        if not guests:
            raise CalendarError(
                "Nobody on the meeting record has an email address, so there is no one to invite.",
                hint="Add the participants and their email addresses to the meeting record, then run the command again.",
                code="no_guests",
            )
        return guests, notes

    # ---- what is about to happen ---------------------------------------------------------------
    def _plan(self, meeting: dict, cal: dict, *, platform: Optional[str], start: Optional[str | datetime], duration_min: Optional[int], timezone_name: Optional[str], title: Optional[str], message: Optional[str], agenda: Optional[Sequence[str]], language: Optional[str], signature: Optional[str], access_type: Optional[str], allow_missing_email: bool, keep_time: bool = False) -> dict:
        warnings: list[str] = []
        scheduling = meeting.get("scheduling") or {}
        slot = scheduling.get("selected_slot") or {}
        stored = cal.get("invitation") or {}

        tz_name = timezone_name or cal.get("timezone") or (slot.get("timezone") if slot.get("timezone") not in (None, "", "UTC") else None) or DEFAULT_TIMEZONE
        slots_mod.zone(tz_name)

        if isinstance(start, datetime):
            begin: Optional[datetime] = as_utc(start)
        elif start:
            begin = parse_start(start, tz_name)
        elif keep_time and cal.get("start"):
            begin = as_utc(cal["start"])
        else:
            begin = as_utc(slot.get("start")) or as_utc(meeting.get("scheduled_at"))
        if begin is None:
            raise CalendarError(
                "No date and time has been chosen for this meeting.",
                hint="Pass --start, for example --start \"2026-12-20 10:00\" (Cairo time), or run the slots command to see free times.",
                code="no_time",
            )

        minutes = duration_min
        if minutes is None and keep_time and cal.get("duration_min"):
            minutes = int(cal["duration_min"])
        if minutes is None and slot.get("start") and slot.get("end") and not start:
            span = as_utc(slot["end"]) - as_utc(slot["start"])  # type: ignore[operator]
            minutes = int(span.total_seconds() // 60) if span.total_seconds() > 0 else None
        if minutes is None:
            minutes = meeting.get("time_budget_min") or ((meeting.get("plan") or {}).get("time_budget_min")) or meeting.get("duration_min") or DEFAULT_DURATION.get(str(meeting.get("kind")), 60)
        minutes = int(minutes)
        if not 10 <= minutes <= 480:
            raise CalendarError(f"A meeting of {minutes} minutes cannot be scheduled.", hint="Choose a length between 10 minutes and 8 hours with --duration.", code="bad_duration")
        outside = outside_working_hours(begin, minutes) if start else None
        if outside:  # a client may ask for such a time, so Horus goes on and says so
            warnings.append(f"{outside}. Horus went ahead because the time was given with --start; check that the client asked for it.")

        chosen_platform = (platform or cal.get("platform") or meeting.get("platform") or "").lower() or None
        if chosen_platform in ("google_meet", "googlemeet", "google"):
            chosen_platform = "meet"
        if chosen_platform not in (None, "meet", "zoom"):
            if platform:
                raise CalendarError(f"Horus cannot create meetings on '{platform}'.", hint="Use --platform meet (Google Meet) or --platform zoom.", code="bad_platform")
            chosen_platform = None  # the record says teams or other: fall back to what Horus can create
        if chosen_platform is None:
            chosen_platform = "meet" if self.settings.google_ready() or not self.settings.zoom_ready() else "zoom"

        lang_block = engagement_language(self.svc)
        lang = (language or stored.get("language") or lang_block["primary"]).lower()
        lang = "ar" if lang.startswith("ar") else "en"
        kind = str(meeting.get("kind") or "internal")

        final_title = (title or stored.get("title") or "").strip()
        if not final_title:
            record_title = str(meeting.get("title") or "").strip()
            if record_title and (wording.mostly_arabic(record_title) if lang == "ar" else True):
                final_title = record_title
            else:
                final_title = wording.default_title(kind, lang)
                warnings.append(f"The title on the meeting record is not in Arabic, so the standard title «{final_title}» was used. To set the title guests see, pass --title.")
        final_message = message if message is not None else stored.get("message")
        if agenda is not None:
            final_agenda = [a for a in agenda if a and a.strip()]
        elif stored.get("agenda") is not None:
            final_agenda = list(stored["agenda"])
        else:
            items = [str(item.get("item") or "").strip() for item in meeting.get("agenda") or [] if isinstance(item, dict)]
            items = [i for i in items if i]
            if items and lang == "ar" and not all(wording.mostly_arabic(i) for i in items):
                warnings.append("The agenda on the meeting record is not in Arabic, so the invitation carries no agenda. To include one, pass --agenda once per item.")
                items = []
            final_agenda = items

        guests, notes = self.guests(meeting, allow_missing_email=allow_missing_email)
        warnings.extend(notes)
        access = (access_type or self.settings.meet_access_type or "OPEN").upper()
        if access not in ("OPEN", "TRUSTED", "RESTRICTED"):
            raise CalendarError(f"'{access_type}' is not a Google Meet access type.", hint="Use open, trusted or restricted.", code="bad_access")
        return {
            "platform": chosen_platform,
            "start": begin,
            "end": begin + timedelta(minutes=minutes),
            "duration_min": minutes,
            "timezone": tz_name,
            "language": lang,
            "numerals": lang_block["numerals"],
            "kind": kind,
            "title": final_title,
            "message": final_message,
            "agenda": final_agenda,
            "signature": signature if signature is not None else stored.get("signature"),
            "guests": guests,
            "access_type": access,
            "warnings": warnings,
        }

    def _check_future(self, plan: dict) -> None:
        if plan["start"] <= self.now() + timedelta(minutes=5):
            local = plan["start"].astimezone(slots_mod.zone(plan["timezone"]))
            raise CalendarError(
                f"The chosen time ({local.strftime('%Y-%m-%d %H:%M')} {plan['timezone']}) has already passed or is only minutes away.",
                hint="Choose a later time with --start.",
                code="time_passed",
            )

    def _check_configured(self, plan: dict, cal: dict) -> str:
        """Stops before anything is created when a credential is missing. Returns the channel the invitation will use."""
        channel = cal.get("invite_channel")
        if plan["platform"] == "meet":
            missing = self.settings.google_missing()
            if missing:
                raise NotConfigured(missing[0])
            return "google_calendar"
        missing = self.settings.zoom_missing()
        if missing:
            raise NotConfigured(missing[0])
        if channel in ("google_calendar", "email"):
            return channel
        if self.settings.google_ready():
            return "google_calendar"
        if self.mail_ready():
            return "email"
        raise NotConfigured(
            "Zoom can create the meeting, but Horus has no way to send the invitation: Google Calendar is not connected and the mailbox is not set up for sending.",
            hint=f"Run {SETUP_COMMAND} to connect Google Calendar, or ~/Horus/configure to set up the mailbox.",
        )

    def _invitation(self, plan: dict, *, join_url: str, passcode: Optional[str] = None, meeting_number: Optional[str] = None, change: Optional[str] = None, reason: Optional[str] = None) -> wording.Invitation:
        contact = self.settings.contact_email()
        if not contact and plan["platform"] == "meet":
            try:
                contact = self.google()[0].auth.account
            except CalendarError:
                contact = None
        return wording.compose(
            wording.InvitationInput(
                language=plan["language"], kind=plan["kind"], title=plan["title"], start=plan["start"], duration_min=plan["duration_min"], timezone_name=plan["timezone"],
                platform=plan["platform"], join_url=join_url, message=plan["message"], agenda=plan["agenda"], passcode=passcode, meeting_number=meeting_number,
                contact_email=contact, signature=plan["signature"], numerals=plan["numerals"], change=change, reason=reason,
            )
        )

    def _describe(self, operation: str, meeting_id: str, plan: dict) -> str:
        local = plan["start"].astimezone(slots_mod.zone(plan["timezone"]))
        who = ", ".join(g["email"] for g in plan["guests"])
        verb = {"schedule": "Schedule", "reschedule": "Move", "update": "Update the invitation of", "cancel": "Cancel"}[operation]
        where = wording.PLATFORM_NAMES.get(plan["platform"], plan["platform"])
        return f"{verb} {meeting_id} «{plan['title']}» on {where}: {local.strftime('%a %d %b %Y %H:%M')} {plan['timezone']}, {plan['duration_min']} min; guests: {who}"[:480]

    def _fingerprint(self, operation: str, plan: dict, reason: Optional[str] = None) -> str:
        return _digest({
            "operation": operation, "platform": plan["platform"], "start": iso(plan["start"]), "duration": plan["duration_min"], "timezone": plan["timezone"],
            "guests": sorted(g["email"].lower() for g in plan["guests"]), "language": plan["language"], "title": plan["title"], "message": plan["message"] or "",
            "agenda": list(plan["agenda"]), "signature": plan["signature"] or "", "reason": reason or "",
        })

    def _remember_invitation(self, cal: dict, plan: dict) -> None:
        cal["invitation"] = {"language": plan["language"], "title": plan["title"], "message": plan["message"], "agenda": list(plan["agenda"]), "signature": plan["signature"]}

    def _write_preview(self, meeting_id: str, plan: dict, operation: str, reason: Optional[str]) -> Path:
        change = {"reschedule": "rescheduled", "cancel": "cancelled"}.get(operation)
        note = "(the link is added when the meeting is created)" if plan["language"] == "en" else "(يضاف الرابط عند إنشاء الاجتماع)"
        text = self._invitation(plan, join_url=plan.get("join_url") or note, change=change, reason=reason)
        path = self._folder(meeting_id) / "invitation.txt"
        guests = "\n".join(f"  {g['name'] or ''} <{g['email']}>".replace("  <", " <") for g in plan["guests"])
        _atomic_write(path, f"{text.title}\n\nTo:\n{guests}\n\n{text.plain}")
        return path

    # ---- autonomy ----------------------------------------------------------------------------
    def _approvals(self, meeting_id: str) -> list[dict]:
        found = []
        for approval in self.svc.store.iter_records("approvals"):
            target = approval.get("target") or {}
            if target.get("collection") == "meetings" and target.get("id") == meeting_id and approval.get("action_class") == ACTION_CLASS:
                found.append(approval)
        found.sort(key=lambda a: (str(a.get("requested_at") or ""), str(a.get("id"))))
        return found

    def _authorise(self, meeting_id: str, cal: dict, *, operation: str, plan: dict, reason: Optional[str] = None) -> dict:
        """{"level", "approval"}: the approval this action rides on (None at auto and notify, written after the action).
        Raises `ApprovalRequired` when the Supervisor has to decide first; nothing has been created or sent by then."""
        paused = getattr(self.svc, "paused", None)
        if callable(paused) and paused():
            raise ApprovalRequired("The engagement is paused, so Horus sends nothing and schedules nothing.", hint="Resume it first (horus resume), then run the command again.", code="paused")
        level = str(self.svc.autonomy_level(ACTION_CLASS))
        summary = self._describe(operation, meeting_id, plan)
        if level in ("auto", "notify"):
            return {"level": level, "approval": None, "summary": summary}
        if level != "approve":
            preview = self._write_preview(meeting_id, plan, operation, reason)
            raise ApprovalRequired(
                f"This engagement is set so that a person schedules meetings (autonomy level '{level}'). Horus prepared the details and stopped: {summary}.",
                hint=f"Send the invitation yourself (the text is in {preview}), or let Horus do it by changing the level: horus settings autonomy --set meeting_scheduling=notify.",
                code="human_only",
            )
        fingerprint = self._fingerprint(operation, plan, reason)
        requests = cal.get("approval_requests") or {}
        used = {entry.get("approval") for entry in cal.get("history") or [] if entry.get("approval")}
        now = self.now()
        relevant = self._approvals(meeting_id)

        def expired(approval: dict) -> bool:
            limit = as_utc(approval.get("expires_at"))
            return bool(limit and limit < now)

        for approval in reversed(relevant):
            if approval.get("status") != "approved" or approval["id"] in used or expired(approval):
                continue
            asked = requests.get(approval["id"])
            if asked is None or asked.get("fingerprint") == fingerprint:
                return {"level": level, "approval": approval["id"], "summary": summary}
        for approval in reversed(relevant):
            asked = requests.get(approval["id"]) or {}
            if asked.get("fingerprint") != fingerprint:
                continue
            if approval.get("status") == "pending":
                raise ApprovalRequired(
                    f"Waiting for the Supervisor: approval {approval['id']} for this exact request is still pending. Nothing was created or sent.",
                    approval_id=approval["id"],
                    hint=f"Approve it (horus approve {approval['id']}), then run the same command again.",
                )
            if approval.get("status") == "rejected":
                raise ApprovalRequired(
                    f"The Supervisor rejected this request ({approval['id']}" + (f": {approval.get('note')}" if approval.get("note") else "") + "). Nothing was created or sent.",
                    approval_id=approval["id"],
                    hint="Change the time, the guests or the wording and run the command again; a changed request is put to the Supervisor anew.",
                    code="approval_rejected",
                )
        self._remember_invitation(cal, plan)
        preview = self._write_preview(meeting_id, plan, operation, reason)
        request = self.svc.request_approval({"collection": "meetings", "id": meeting_id}, ACTION_CLASS, f"{summary}; text: meetings/{meeting_id}/{preview.name}"[:500])
        cal.setdefault("approval_requests", {})[request["id"]] = {"operation": operation, "fingerprint": fingerprint, "requested_at": iso(now), "summary": summary}
        self.save_calendar(meeting_id, cal)
        superseded = [a["id"] for a in relevant if a.get("status") == "approved" and a["id"] not in used and not expired(a)]
        extra = f" (Approval {', '.join(superseded)} was given for a different time, guest list or wording, so it does not cover this.)" if superseded else ""
        raise ApprovalRequired(
            f"Scheduling needs the Supervisor's approval at this engagement's autonomy level. Request {request['id']} was created; nothing was created or sent.{extra}",
            approval_id=request["id"],
            hint=f"Read the invitation in {preview}, approve it (horus approve {request['id']}), then run the same command again.",
        )

    def _audit(self, meeting_id: str, grant: dict, done: str) -> Optional[str]:
        """The approval record of an action that went ahead: the approved one, or a `not_required` record written now."""
        if grant.get("approval"):
            return grant["approval"]
        target = {"collection": "meetings", "id": meeting_id}
        audit = getattr(self.svc, "audit_approval", None)
        if callable(audit):
            latest = (self._approvals(meeting_id) or [None])[-1]
            record = audit(target, ACTION_CLASS, done[:500], reuse=bool(latest and latest.get("status") == "pending"))
        else:
            record = self.svc.request_approval(target, ACTION_CLASS, done[:500])
        return record["id"] if record else None

    def _tell_operator(self, grant: dict, subject: str, lines: Sequence[str]) -> Optional[bool]:
        """At level `notify` the operator is told by email. Best effort: a failure here never undoes the action.
        Returns True (sent), False (could not be sent) or None (not applicable)."""
        if grant.get("level") != "notify":
            return None
        if grant.get("operator_copied"):
            return True  # the operator already holds a blind copy of the invitation itself
        operator = self.settings.operator_email
        if not operator or not ics.valid_email(operator):
            return False
        try:
            mail = self.mail()
            sender, name = ics.sender_of(mail)
            msg = EmailMessage(policy=policy.SMTP)
            msg["Subject"] = subject
            msg["From"] = formataddr((name, sender))
            msg["To"] = operator
            msg["Date"] = format_datetime(self.now())
            msg["Message-ID"] = make_msgid(domain=sender.rsplit("@", 1)[-1] if "@" in sender else None)
            msg.set_content("\n".join(lines) + "\n", subtype="plain", charset="utf-8", cte="base64")
            ics.send_email(mail, msg, [operator], smtp_factory=self.smtp_factory)
            return True
        except Exception:
            return False

    # ---- writing the meeting record -----------------------------------------------------------
    def _write_record(self, meeting_id: str, cal: dict, approval_id: Optional[str], reason: str) -> None:
        meeting = self.svc.get("meetings", meeting_id)
        start, end = as_utc(cal["start"]), as_utc(cal["end"])
        scheduling: dict[str, Any] = {
            "status": "awaiting_reply",
            "selected_slot": {"start": start, "end": end, "timezone": cal["timezone"], "status": "proposed"},
            "calendar_event_id": cal.get("event_id"),
            "organiser": "horus",
        }
        if approval_id:
            scheduling["approval"] = approval_id
        patch: dict[str, Any] = {"join_url": cal["conference"]["join_url"], "platform": cal["platform"], "scheduled_at": start, "status": "scheduled", "mode": "virtual", "scheduling": scheduling}
        if not meeting.get("time_budget_min"):
            patch["time_budget_min"] = int(cal["duration_min"])
        self.svc.update("meetings", meeting_id, patch, reason=reason)

    def _write_cancelled(self, meeting_id: str, approval_id: Optional[str], reason: Optional[str]) -> None:
        scheduling: dict[str, Any] = {"status": "cancelled"}
        if approval_id:
            scheduling["approval"] = approval_id
        self.svc.update("meetings", meeting_id, {"status": "cancelled", "join_url": None, "scheduling": scheduling}, reason="horus-calendar: meeting cancelled" + (f" ({reason})" if reason else ""))

    def _begin_sync(self, cal: dict, grant: dict, done: str) -> None:
        """Note in calendar.json that the outside world has changed and the engagement record still has to follow."""
        cal["sync"] = {"grant": {"level": grant.get("level"), "approval": grant.get("approval")}, "summary": done}

    def _finish(self, meeting_id: str, cal: dict, record: Callable[[Optional[str]], None]) -> Optional[str]:
        """After the outside world changed: write the audit record, then the meeting record. Each step is remembered in
        calendar.json, so a failure here is repaired by the next command, without a second invitation."""
        sync = cal.setdefault("sync", {})
        grant = sync.get("grant") or {}
        done = sync.get("summary") or f"{meeting_id}: {cal.get('state')}"
        try:
            if not sync.get("approval_done"):
                sync["approval"] = self._audit(meeting_id, grant, done)
                sync["approval_done"] = True
                for entry in reversed(cal["history"]):
                    if entry.get("action") in ("create", "rescheduled", "updated", "cancel"):
                        entry["approval"] = sync["approval"]
                        break
                self.save_calendar(meeting_id, cal)
            if not sync.get("record_done"):
                record(sync.get("approval"))
                sync["record_done"] = True
                self.save_calendar(meeting_id, cal)
            self._record_mail(meeting_id, cal, sync.get("approval"))
        except CalendarError:
            raise
        except Exception as exc:
            raise CalendarError(
                f"THE ACTION WAS CARRIED OUT ({done}) but the engagement record could not be updated: {type(exc).__name__}: {exc}",
                hint="Nothing needs to be sent again. Fix what the message names, then run the same command again: it only completes the record.",
                code="state_write_failed",
            ) from exc
        return sync.get("approval")

    def _repair(self, meeting_id: str, cal: dict) -> bool:
        """Complete the engagement record after a run that changed the outside world and was interrupted before it
        could write the record. True when something was completed."""
        sync = cal.get("sync") or {}
        mail_pending = any(not entry.get("communication") for entry in cal.get("outbox") or [])
        if cal.get("state") not in ("scheduled", "cancelled") or "grant" not in sync or (sync.get("approval_done") and sync.get("record_done") and not mail_pending):
            return False
        note = "horus-calendar: record completed after an interrupted run"
        if cal["state"] == "scheduled":
            self._finish(meeting_id, cal, lambda approval_id: self._write_record(meeting_id, cal, approval_id, note))
        else:
            self._finish(meeting_id, cal, lambda approval_id: self._write_cancelled(meeting_id, approval_id, None))
        return True

    # =============================================================================================
    # schedule
    # =============================================================================================
    def schedule(
        self,
        meeting_id: str,
        *,
        platform: Optional[str] = None,
        start: Optional[str | datetime] = None,
        duration_min: Optional[int] = None,
        timezone_name: Optional[str] = None,
        title: Optional[str] = None,
        message: Optional[str] = None,
        agenda: Optional[Sequence[str]] = None,
        language: Optional[str] = None,
        signature: Optional[str] = None,
        access_type: Optional[str] = None,
        allow_missing_email: bool = False,
        replace_existing: bool = False,
        dry_run: bool = False,
    ) -> dict:
        """Create the meeting and send the invitations. Returns join_url, event_id, platform, invites_sent and more."""
        meeting = self.meeting(meeting_id)
        cal = self.load_calendar(meeting_id)
        status = str(meeting.get("status") or "proposed")
        if cal.get("state") == "scheduled":
            return self._already_scheduled(meeting_id, cal, start=start, timezone_name=timezone_name)
        if status not in OPEN_STATUSES:
            raise CalendarError(f"Meeting {meeting_id} has the status '{status}', so it cannot be scheduled now.", hint="Create a new meeting record for a new meeting.", code="meeting_closed")
        if meeting.get("join_url") and status != "cancelled" and not cal.get("draft") and not replace_existing:
            organiser = (meeting.get("scheduling") or {}).get("organiser") or "someone else"
            raise CalendarError(
                f"Meeting {meeting_id} already has a link that Horus did not create (organiser: {organiser}). Creating another would give the guests two invitations.",
                hint="If Horus should host this meeting instead, run the command again with --replace-existing and tell the first organiser to cancel theirs.",
                code="already_has_link",
            )
        plan = self._plan(meeting, cal, platform=platform, start=start, duration_min=duration_min, timezone_name=timezone_name, title=title, message=message, agenda=agenda, language=language, signature=signature, access_type=access_type, allow_missing_email=allow_missing_email)
        self._check_future(plan)
        if dry_run:
            return self._preview(meeting_id, plan, cal)
        channel = self._check_configured(plan, cal)
        if channel == "email":
            self._mail_safeguards([g["email"] for g in plan["guests"]], cal)  # refused before a Zoom meeting is made for nothing
        grant = self._authorise(meeting_id, cal, operation="schedule", plan=plan)
        self._remember_invitation(cal, plan)
        if cal.get("state") == "cancelled":
            cal.pop("draft", None)
            cal.pop("sync", None)
        warnings = list(plan["warnings"])
        if plan["platform"] == "meet":
            sent = self._create_meet(meeting_id, cal, plan, warnings)
        else:
            sent = self._create_zoom(meeting_id, cal, plan, channel, grant, warnings)
        cal.update({
            "state": "scheduled", "platform": plan["platform"], "start": iso(plan["start"]), "end": iso(plan["end"]), "timezone": plan["timezone"], "duration_min": plan["duration_min"],
            "attendees": plan["guests"], "invites_sent": sent, "warnings": warnings,
        })
        cal.pop("draft", None)
        where = wording.PLATFORM_NAMES[plan["platform"]]
        done = self._describe("schedule", meeting_id, plan).replace("Schedule", "Scheduled", 1) + f"; {sent} invitation(s) sent"
        self._begin_sync(cal, grant, done)
        self._log(cal, "create", platform=plan["platform"], event_id=cal.get("event_id"), start=cal["start"], invited=[g["email"] for g in plan["guests"]], channel=cal.get("invite_channel"), level=grant["level"], approval=grant.get("approval"))
        self.save_calendar(meeting_id, cal)
        approval_id = self._finish(meeting_id, cal, lambda apv: self._write_record(meeting_id, cal, apv, f"horus-calendar: {where} meeting created and {sent} invitation(s) sent"))
        local = plan["start"].astimezone(slots_mod.zone(plan["timezone"]))
        told = self._tell_operator(grant, f"Horus scheduled a meeting: {plan['title']}", [
            f"Horus created a {where} meeting and sent the invitations (autonomy level: notify).",
            "",
            f"Meeting: {meeting_id}  {plan['title']}",
            f"When: {local.strftime('%A %d %B %Y, %H:%M')} {plan['timezone']} ({plan['duration_min']} minutes)",
            f"Link: {cal['conference']['join_url']}",
            "Guests: " + ", ".join(g["email"] for g in plan["guests"]),
            f"Engagement folder: {self.workspace}",
            f"Audit record: {approval_id or 'none'}",
        ] + ([""] + ["Note: " + w for w in warnings] if warnings else []))
        return self._result(meeting_id, cal, grant, approval_id, told, invites_sent=sent)

    def _result(self, meeting_id: str, cal: dict, grant: dict, approval_id: Optional[str], told: Optional[bool], **extra: Any) -> dict:
        conference = cal.get("conference") or {}
        out = {
            "ok": True,
            "meeting": meeting_id,
            "platform": cal.get("platform"),
            "join_url": conference.get("join_url"),
            "event_id": cal.get("event_id"),
            "invites_sent": cal.get("invites_sent", 0),
            "invited": [a["email"] for a in cal.get("attendees") or []],
            "invite_channel": cal.get("invite_channel"),
            "start": cal.get("start"),
            "end": cal.get("end"),
            "timezone": cal.get("timezone"),
            "language": (cal.get("invitation") or {}).get("language"),
            "autonomy_level": grant.get("level"),
            "approval": approval_id,
            "operator_notified": told,
            "warnings": list(cal.get("warnings") or []),
            "calendar_file": str(self.calendar_file(meeting_id)),
        }
        if conference.get("passcode"):
            out["passcode"] = conference["passcode"]
        if told is False:
            out["warnings"].append(self._operator_warning())
        out.update(extra)
        return out

    def _operator_warning(self) -> str:
        if not self.settings.operator_email:
            return "The operator was not told by email because HORUS_OPERATOR_EMAIL is not set (the engagement log records the action). Set it with ~/Horus/configure."
        return f"The operator ({self.settings.operator_email}) could not be told by email; the engagement log records the action. Check the mailbox settings with ~/Horus/configure."

    def _preview(self, meeting_id: str, plan: dict, cal: dict) -> dict:
        note = "(the link is added when the meeting is created)" if plan["language"] == "en" else "(يضاف الرابط عند إنشاء الاجتماع)"
        text = self._invitation(plan, join_url=note)
        missing = self.settings.google_missing() if plan["platform"] == "meet" else self.settings.zoom_missing()
        return {
            "ok": True, "dry_run": True, "meeting": meeting_id, "platform": plan["platform"], "start": iso(plan["start"]), "end": iso(plan["end"]), "timezone": plan["timezone"],
            "duration_min": plan["duration_min"], "language": plan["language"], "title": text.title, "would_invite": [g["email"] for g in plan["guests"]],
            "autonomy_level": str(self.svc.autonomy_level(ACTION_CLASS)), "not_configured": missing, "warnings": plan["warnings"], "invitation_text": text.plain,
        }

    def _already_scheduled(self, meeting_id: str, cal: dict, *, start: Optional[str | datetime], timezone_name: Optional[str]) -> dict:
        """A repeated create: nothing is created or sent again; an unfinished record update is completed."""
        if start:
            asked = as_utc(start) if isinstance(start, datetime) else parse_start(start, timezone_name or cal.get("timezone") or DEFAULT_TIMEZONE)
            if asked and abs((asked - as_utc(cal["start"])).total_seconds()) >= 60:  # type: ignore[operator]
                raise CalendarError(
                    f"Meeting {meeting_id} is already scheduled for another time ({cal['start']}).",
                    hint="To move it, use the update command with --start; guests then receive the new time.",
                    code="already_scheduled",
                )
        repaired = self._repair(meeting_id, cal)
        sync = cal.get("sync") or {}
        grant = {"level": (sync.get("grant") or {}).get("level") or str(self.svc.autonomy_level(ACTION_CLASS))}
        note = "This meeting was already scheduled by Horus. Nothing was created or sent again." + (" The engagement record, left incomplete by an interrupted run, was completed." if repaired else "")
        return self._result(meeting_id, cal, grant, sync.get("approval"), None, already_scheduled=True, note=note)

    # ---- Google Meet ---------------------------------------------------------------------------
    def _event_times(self, plan: dict) -> dict:
        return {"start": {"dateTime": utc_stamp(plan["start"]), "timeZone": plan["timezone"]}, "end": {"dateTime": utc_stamp(plan["end"]), "timeZone": plan["timezone"]}}

    @staticmethod
    def _attendees(guests: Sequence[dict], existing: Sequence[dict] = ()) -> list[dict]:
        known = {str(a.get("email") or "").lower(): a for a in existing}
        out = []
        for guest in guests:
            kept = known.get(guest["email"].lower())
            if kept:
                out.append(kept)
            else:
                entry = {"email": guest["email"], "responseStatus": "needsAction"}
                if guest.get("name"):
                    entry["displayName"] = guest["name"]
                out.append(entry)
        return out

    def _create_meet(self, meeting_id: str, cal: dict, plan: dict, warnings: list[str]) -> int:
        gcal, gmeet = self.google()
        draft = cal.get("draft") if (cal.get("draft") or {}).get("platform") == "meet" else None
        if not draft:
            draft = {"platform": "meet", "event_id": new_event_id(), "request_id": uuid.uuid4().hex, "created_at": iso(self.now())}
            cal["draft"] = draft
            self.save_calendar(meeting_id, cal)  # the identifiers are on disk before Google hears of them
        engagement = ""
        try:
            engagement = str(self.svc.store.read("engagement").get("code") or "")
        except Exception:
            pass

        def body() -> dict:
            return {
                "id": draft["event_id"],
                "summary": plan["title"],
                **self._event_times(plan),
                "conferenceData": {"createRequest": {"requestId": draft["request_id"], "conferenceSolutionKey": {"type": "hangoutsMeet"}}},
                "guestsCanInviteOthers": True,
                "guestsCanModify": False,
                "guestsCanSeeOtherGuests": True,
                "extendedProperties": {"private": {"horusMeeting": meeting_id, "horusEngagement": engagement}},
            }

        event: Optional[dict] = None
        for _ in range(3):
            try:
                event = gcal.insert_event(body(), conference=True, send_updates="none")  # no guests yet: nobody is told anything
                break
            except EventExists:
                event = gcal.get_event(draft["event_id"])  # a repeated run: continue with the entry made earlier
                if event is not None and event.get("status") != "cancelled":
                    break
                draft.update({"event_id": new_event_id(), "request_id": uuid.uuid4().hex})
                self.save_calendar(meeting_id, cal)
                event = None
        if event is None:
            raise CalendarError("Google Calendar kept refusing the new calendar entry.", hint="Run the same command again in a minute.", code="google_error")

        state, link, code = conference_state(event)
        asked_again = False
        while state != "success":
            for delay in CONFERENCE_WAIT:
                if state != "pending":
                    break
                self.http.sleep(delay)
                event = gcal.get_event(draft["event_id"]) or event
                state, link, code = conference_state(event)
            if state == "success" or asked_again:
                break
            if state in ("failure", "none"):
                draft["request_id"] = uuid.uuid4().hex  # Google ignores a repeated request id, so a retry needs a new one
                self.save_calendar(meeting_id, cal)
                event = gcal.patch_event(draft["event_id"], {"conferenceData": {"createRequest": {"requestId": draft["request_id"], "conferenceSolutionKey": {"type": "hangoutsMeet"}}}}, send_updates="none")
                state, link, code = conference_state(event)
                asked_again = True
            else:
                break
        if state != "success" or not link:
            if state == "pending":
                raise CalendarError(
                    "Google made the calendar entry but has not produced the Meet link yet (it is still 'pending' after a minute). No guest has been told anything.",
                    hint="Run the same command again in a minute or two: Horus continues with the same entry and sends the invitations once the link exists.",
                    code="conference_pending",
                    detail={"event_id": draft["event_id"]},
                )
            raise CalendarError(
                "Google made the calendar entry but could not create a Meet link for it. No guest has been told anything.",
                hint="Check that Google Meet is switched on for the Horus user (admin.google.com > Apps > Google Workspace > Google Meet > Service status: ON for everyone), then run the same command again.",
                code="conference_failed",
                detail={"event_id": draft["event_id"]},
            )

        room = gmeet.configure(code or "", access_type=plan["access_type"], bot_account=self.settings.meet_bot_account)
        warnings.extend(room["warnings"])
        if room.get("access_type") == "RESTRICTED":
            warnings.append("The Meet room is restricted to invited guests: the Horus notetaker has to be let in by a guest unless it joins with an invited Google account.")

        invitation = self._invitation(plan, join_url=link)
        wanted = self._attendees(plan["guests"])
        present = {str(a.get("email") or "").lower() for a in event.get("attendees") or []}
        if present and present == {g["email"].lower() for g in plan["guests"]}:
            sent = len(wanted)  # an earlier run already sent them and was interrupted before it could say so
        else:
            event = gcal.patch_event(draft["event_id"], {"summary": invitation.title, "description": invitation.plain, "attendees": wanted}, send_updates="all")
            sent = len(wanted)
        cal.update({
            "invite_channel": "google_calendar",
            "event_id": draft["event_id"],
            "event": {"id": draft["event_id"], "html_link": event.get("htmlLink"), "ical_uid": event.get("iCalUID"), "sequence": event.get("sequence"), "account": gcal.auth.account},
            "conference": {"type": "meet", "id": code, "join_url": link, "space": room.get("space"), "access_type": room.get("access_type"), "bot_member": room.get("bot_member")},
        })
        return sent

    # ---- Zoom ------------------------------------------------------------------------------------
    def _create_zoom(self, meeting_id: str, cal: dict, plan: dict, channel: str, grant: dict, warnings: list[str]) -> int:
        zoom = self.zoom()
        host = self.settings.zoom_user or ""
        draft = cal.get("draft") if (cal.get("draft") or {}).get("platform") == "zoom" else None
        if not draft:
            draft = {"platform": "zoom", "created_at": iso(self.now())}
            cal["draft"] = draft
        made = draft.get("zoom")
        if made and zoom.get_meeting(made["id"]) is None:
            made = None  # the meeting from an interrupted run is gone: make a new one
        if not made:
            made = zoom.create_meeting(host, topic=plan["title"], start=plan["start"], duration_min=plan["duration_min"], timezone_name=plan["timezone"])
            draft["zoom"] = made
            self.save_calendar(meeting_id, cal)  # a repeated run reuses this meeting instead of creating another
        warnings.extend(made.get("warnings") or [])
        number = re.sub(r"(\d{3})(\d{4})(\d+)", r"\1 \2 \3", made["id"]) if made["id"].isdigit() and len(made["id"]) >= 10 else made["id"]
        invitation = self._invitation(plan, join_url=made["join_url"], passcode=made.get("passcode"), meeting_number=number)
        conference = {"type": "zoom", "id": made["id"], "join_url": made["join_url"], "passcode": made.get("passcode"), "host": made.get("host_email") or host, "settings": made.get("settings")}

        if channel == "google_calendar":
            gcal, _ = self.google()
            if not draft.get("event_id"):
                draft["event_id"] = new_event_id()
                self.save_calendar(meeting_id, cal)
            body = {
                "id": draft["event_id"], "summary": invitation.title, "description": invitation.plain, "location": made["join_url"], **self._event_times(plan),
                "attendees": self._attendees(plan["guests"]), "guestsCanInviteOthers": True, "guestsCanModify": False, "guestsCanSeeOtherGuests": True,
                "extendedProperties": {"private": {"horusMeeting": meeting_id, "zoomMeeting": made["id"]}},
            }
            try:
                event = gcal.insert_event(body, conference=False, send_updates="all")
            except EventExists:
                event = gcal.get_event(draft["event_id"])
                if event is None or event.get("status") == "cancelled":
                    draft["event_id"] = new_event_id()
                    self.save_calendar(meeting_id, cal)
                    body["id"] = draft["event_id"]
                    event = gcal.insert_event(body, conference=False, send_updates="all")
            cal.update({"invite_channel": "google_calendar", "event_id": draft["event_id"], "conference": conference,
                        "event": {"id": draft["event_id"], "html_link": event.get("htmlLink"), "ical_uid": event.get("iCalUID"), "sequence": event.get("sequence"), "account": gcal.auth.account}})
            return len(plan["guests"])

        cal.update({"invite_channel": "email", "conference": conference})
        accepted = self._send_imip(meeting_id, cal, plan, invitation, method="REQUEST", grant=grant, warnings=warnings)
        cal["event_id"] = cal["uid"]
        return accepted

    def _mail_safeguards(self, addresses: Sequence[str], cal: dict) -> None:
        """The checks `horus send` makes before any email leaves (horus_state.send), made before an invitation leaves:
        every guest is recorded in the engagement, and the daily caps hold, counting invitations sent but not yet recorded."""
        from horus_state import send as sending

        known = sending.recorded_addresses(self.svc)
        problems = [f"{a} is not recorded in this engagement" for a in addresses if a.strip().lower() not in known]
        pending = [entry.get("to") or [] for entry in cal.get("outbox") or [] if not entry.get("communication")]
        problems += sending.cap_problems(self.svc, addresses, pending)[0]
        if problems:
            raise CalendarError(
                "Horus did not send the invitation: " + "; ".join(problems) + ".",
                hint="Nothing was sent. Run the same command again once the caps allow it; only the Supervisor can raise them (horus settings email).",
                code="mail_held",
                detail={"problems": problems},
            )

    def _keep_sent(self, meeting_id: str, cal: dict, method: str, msg: EmailMessage, invitation: wording.Invitation, guests: Sequence[dict]) -> None:
        """Remember an invitation email that has left, with its text in the meeting folder, until `_finish` records it."""
        outbox = cal.setdefault("outbox", [])
        name = f"sent-{len(outbox) + 1:02d}-{method.lower()}.txt"
        to = [g["email"] for g in guests]
        _atomic_write(self._folder(meeting_id) / name, f"Subject: {invitation.subject}\nTo: {', '.join(to)}\nMessage-ID: {msg['Message-ID']}\n\n{invitation.plain}")
        outbox.append({
            "method": method, "message_id": str(msg["Message-ID"]), "date": iso(self.now()), "subject": invitation.subject, "to": to,
            "stakeholders": [g["stakeholder"] for g in guests if g.get("stakeholder")], "body": f"meetings/{meeting_id}/{name}",
        })
        self.save_calendar(meeting_id, cal)

    def _record_mail(self, meeting_id: str, cal: dict, approval_id: Optional[str]) -> None:
        """Each invitation email that left becomes an outbound `communications` record, as `horus send` leaves one, so
        that the engagement's history, rule 12 and the daily caps count it like any other email. Written once."""
        for entry in cal.get("outbox") or []:
            if entry.get("communication"):
                continue
            what = "cancellation" if entry.get("method") == "CANCEL" else "invitation"
            record = self.svc.create("communications", {
                "channel": "email", "direction": "outbound", "from": "Horus", "to": list(entry["to"]), "date": entry["date"],
                "subject": entry.get("subject"), "summary": f"Calendar {what} for {meeting_id}, sent by email by horus-calendar",
                "body_path": entry.get("body"), "classification": "scheduling", "action_class": ACTION_CLASS, "approval": approval_id,
                "related": list(dict.fromkeys([meeting_id, *(entry.get("stakeholders") or [])])), "external_ref": entry.get("message_id"), "status": "sent",
            })
            entry["communication"] = record["id"]
            self.save_calendar(meeting_id, cal)

    def _send_imip(self, meeting_id: str, cal: dict, plan: dict, invitation: wording.Invitation, *, method: str, grant: dict, warnings: list[str]) -> int:
        """Send the invitation (or its update or cancellation) as an email that calendars understand, under the safeguards
        of `horus send`: guests recorded in the engagement, the daily caps, a blind copy to the operator, never from a
        personal mailbox (ics.send_email). `_finish` then records it as an outbound communication."""
        self._mail_safeguards([g["email"] for g in plan["guests"]], cal)
        mail = self.mail()
        sender, sender_name = ics.sender_of(mail)
        if not cal.get("uid"):
            domain = sender.rsplit("@", 1)[-1] if "@" in sender else "horus.invalid"
            cal["uid"] = f"{meeting_id.lower()}-{secrets.token_hex(6)}@{domain}"
            cal["sequence"] = 0
            cal["created_at"] = iso(self.now())
        elif not cal.pop("sequence_reserved", False):
            cal["sequence"] = int(cal.get("sequence") or 0) + 1
        cal["sequence_reserved"] = True
        self.save_calendar(meeting_id, cal)
        guests = [ics.Attendee(email=g["email"], name=g.get("name")) for g in plan["guests"]]
        conference = cal.get("conference") or {}
        obj = ics.CalendarObject(
            uid=cal["uid"], sequence=int(cal["sequence"]), start=plan["start"], end=plan["end"], summary=invitation.title, organizer_email=sender, organizer_name=sender_name,
            attendees=guests, description=invitation.plain, html_description=invitation.html, location=conference.get("join_url"), url=conference.get("join_url"),
            created=as_utc(cal.get("created_at")), stamp=self.now(),
        )
        text = ics.build_cancel(obj) if method == "CANCEL" else ics.build_request(obj)
        msg = ics.build_email(calendar_text=text, method=method, subject=invitation.subject, plain=invitation.plain, html=invitation.html, from_address=sender, from_name=sender_name, to=guests, language=plan["language"], date=self.now())
        recipients = [g.email for g in guests]
        operator = self.settings.operator_email
        copied = bool(operator) and ics.valid_email(operator) and operator.lower() not in {r.lower() for r in recipients}
        if copied:
            recipients.append(operator)  # a blind copy, as horus send gives one at every level: in the envelope only, never in the headers
        outcome = ics.send_email(mail, msg, recipients, smtp_factory=self.smtp_factory)
        if copied and operator not in outcome["refused"]:
            grant["operator_copied"] = True
        cal.pop("sequence_reserved", None)
        for address, why in outcome["refused"].items():
            warnings.append(f"The mail server refused {address} ({why}); that guest did not receive the invitation.")
        told = [g for g in plan["guests"] if g["email"] in outcome["accepted"]]
        if told:
            self._keep_sent(meeting_id, cal, method, msg, invitation, told)
        return len(told)

    # =============================================================================================
    # update (reschedule, new wording, changed guest list)
    # =============================================================================================
    def update(
        self,
        meeting_id: str,
        *,
        start: Optional[str | datetime] = None,
        duration_min: Optional[int] = None,
        timezone_name: Optional[str] = None,
        title: Optional[str] = None,
        message: Optional[str] = None,
        agenda: Optional[Sequence[str]] = None,
        signature: Optional[str] = None,
        reason: Optional[str] = None,
        allow_missing_email: bool = False,
    ) -> dict:
        """Move the meeting and/or change its invitation or guest list (the guest list follows the meeting record)."""
        meeting = self.meeting(meeting_id)
        cal = self.load_calendar(meeting_id)
        if self._repair(meeting_id, cal):
            meeting = self.meeting(meeting_id)
        if cal.get("state") != "scheduled":
            raise CalendarError(
                f"Meeting {meeting_id} has not been scheduled by Horus, so there is nothing to update.",
                hint="Use the create command first." if cal.get("state") in ("none", "cancelled") else "Run the create command again to finish the interrupted scheduling first.",
                code="not_scheduled",
            )
        status = str(meeting.get("status") or "")
        if status not in ("proposed", "requested", "scheduled"):
            raise CalendarError(f"Meeting {meeting_id} has the status '{status}', so its invitation cannot be changed.", code="meeting_closed")
        plan = self._plan(meeting, cal, platform=None, start=start, duration_min=duration_min, timezone_name=timezone_name, title=title, message=message, agenda=agenda, language=None, signature=signature, access_type=None, allow_missing_email=allow_missing_email, keep_time=True)
        previous_start, previous_minutes = as_utc(cal["start"]), int(cal["duration_min"])
        moved = abs((plan["start"] - previous_start).total_seconds()) >= 60 or plan["duration_min"] != previous_minutes  # type: ignore[operator]
        old = cal.get("invitation") or {}
        reworded = any((plan[key] or None) != (old.get(key) or None) for key in ("title", "message", "signature")) or list(plan["agenda"]) != list(old.get("agenda") or [])
        before = {a["email"].lower() for a in cal.get("attendees") or []}
        after = {g["email"].lower() for g in plan["guests"]}
        guests_changed = before != after
        grant_level = str(self.svc.autonomy_level(ACTION_CLASS))
        if not (moved or reworded or guests_changed):
            return self._result(meeting_id, cal, {"level": grant_level}, (cal.get("sync") or {}).get("approval"), None, changed=False, invites_sent=0, note="Nothing differs from what the guests already have, so nothing was sent.")
        if moved:
            self._check_future(plan)
        operation = "reschedule" if moved else "update"
        conference = cal.get("conference") or {}
        plan["join_url"] = conference.get("join_url")
        if cal.get("invite_channel") != "google_calendar":
            self._mail_safeguards([g["email"] for g in plan["guests"]], cal)  # refused before the Zoom meeting is changed
        grant = self._authorise(meeting_id, cal, operation=operation, plan=plan, reason=reason)
        warnings = list(plan["warnings"])
        change = "rescheduled" if moved else "updated"
        invitation = self._invitation(plan, join_url=conference.get("join_url") or "", passcode=conference.get("passcode"), meeting_number=self._zoom_number(conference), change="rescheduled" if moved else None, reason=reason if moved else None)

        if cal.get("platform") == "zoom" and (moved or title):
            self.zoom().update_meeting(conference["id"], topic=plan["title"], start=plan["start"] if moved else None, duration_min=plan["duration_min"] if moved else None, timezone_name=plan["timezone"] if moved else None)
        sent = 0
        if cal.get("invite_channel") == "google_calendar":
            gcal, _ = self.google()
            event = gcal.get_event(cal["event_id"])
            if event is None or event.get("status") == "cancelled":
                raise CalendarError(
                    "The calendar entry for this meeting no longer exists in Google Calendar (it was deleted by hand).",
                    hint="Run the cancel command to close it in Horus, then create the meeting again.",
                    code="event_missing",
                )
            patch: dict[str, Any] = {"summary": invitation.title, "description": invitation.plain}
            if moved:
                patch.update(self._event_times(plan))
            if guests_changed:
                patch["attendees"] = self._attendees(plan["guests"], event.get("attendees") or [])
            event = gcal.patch_event(cal["event_id"], patch, send_updates="all")
            cal.setdefault("event", {})["sequence"] = event.get("sequence")
            sent = len(plan["guests"])
        else:
            sent = self._send_imip(meeting_id, cal, plan, invitation, method="REQUEST", grant=grant, warnings=warnings)
            removed = [a for a in cal.get("attendees") or [] if a["email"].lower() not in after]
            if removed:
                gone_plan = {**plan, "guests": removed}
                cancel_text = self._invitation(plan, join_url="", change="cancelled")
                self._send_imip(meeting_id, cal, gone_plan, cancel_text, method="CANCEL", grant={"level": "auto"}, warnings=warnings)

        answers = {a["email"].lower(): a for a in cal.get("attendees") or []}
        for guest in plan["guests"]:
            earlier = answers.get(guest["email"].lower())
            if earlier and not moved:
                guest["response"] = earlier.get("response", "needsAction")
        self._remember_invitation(cal, plan)
        cal.update({"start": iso(plan["start"]), "end": iso(plan["end"]), "timezone": plan["timezone"], "duration_min": plan["duration_min"], "attendees": plan["guests"], "invites_sent": sent, "warnings": warnings})
        done = self._describe(operation, meeting_id, plan).replace("Move", "Moved", 1).replace("Update the invitation of", "Updated the invitation of", 1) + f"; {sent} guest(s) told"
        self._begin_sync(cal, grant, done)
        self._log(cal, change, start=cal["start"], previous_start=iso(previous_start) if moved else None, invited=[g["email"] for g in plan["guests"]], reason=reason, level=grant["level"], approval=grant.get("approval"))  # type: ignore[arg-type]
        self.save_calendar(meeting_id, cal)

        def record(approval_id: Optional[str]) -> None:
            patch_record: dict[str, Any] = {"scheduling": {"calendar_event_id": cal.get("event_id")}}
            if approval_id:
                patch_record["scheduling"]["approval"] = approval_id
            if moved:
                patch_record["scheduled_at"] = plan["start"]
                patch_record["scheduling"].update({"status": "awaiting_reply", "selected_slot": {"start": plan["start"], "end": plan["end"], "timezone": plan["timezone"], "status": "proposed"}})
            self.svc.update("meetings", meeting_id, patch_record, reason=f"horus-calendar: meeting {change}; {sent} guest(s) told")

        approval_id = self._finish(meeting_id, cal, record)
        local = plan["start"].astimezone(slots_mod.zone(plan["timezone"]))
        told = self._tell_operator(grant, f"Horus {'moved' if moved else 'updated'} a meeting: {plan['title']}", [
            f"Horus {'moved the meeting to a new time' if moved else 'updated the invitation'} and told the guests (autonomy level: notify).",
            "",
            f"Meeting: {meeting_id}  {plan['title']}",
            f"When: {local.strftime('%A %d %B %Y, %H:%M')} {plan['timezone']} ({plan['duration_min']} minutes)",
            f"Link: {conference.get('join_url')}",
            "Guests: " + ", ".join(g["email"] for g in plan["guests"]),
            f"Audit record: {approval_id or 'none'}",
        ] + ([f"Reason given: {reason}"] if reason else []))
        return self._result(meeting_id, cal, grant, approval_id, told, changed=True, rescheduled=moved, invites_sent=sent)

    def reschedule(self, meeting_id: str, start: str | datetime, **options: Any) -> dict:
        """Move the meeting to a new start time; guests receive the change."""
        return self.update(meeting_id, start=start, **options)

    @staticmethod
    def _zoom_number(conference: dict) -> Optional[str]:
        if conference.get("type") != "zoom":
            return None
        number = str(conference.get("id") or "")
        return re.sub(r"(\d{3})(\d{4})(\d+)", r"\1 \2 \3", number) if number.isdigit() and len(number) >= 10 else number or None

    # =============================================================================================
    # cancel
    # =============================================================================================
    def cancel(self, meeting_id: str, *, reason: Optional[str] = None) -> dict:
        """Cancel the meeting Horus created; guests are told. A half-made meeting that no guest has heard of is removed quietly."""
        meeting = self.meeting(meeting_id)
        cal = self.load_calendar(meeting_id)
        state = cal.get("state")
        if state == "cancelled":
            repaired = self._repair(meeting_id, cal)
            return {"ok": True, "meeting": meeting_id, "already_cancelled": True, "note": "This meeting was already cancelled. Nothing was sent again." + (" The engagement record, left incomplete by an interrupted run, was completed." if repaired else "")}
        self._repair(meeting_id, cal)
        if state != "scheduled":
            if cal.get("draft"):
                self._discard_draft(meeting_id, cal)
                return {"ok": True, "meeting": meeting_id, "cancelled": True, "guests_told": 0, "note": "The meeting had not been announced to anyone; the unfinished entry was removed."}
            raise CalendarError(
                f"Horus did not create a meeting for {meeting_id}, so it has nothing to cancel.",
                hint="If someone else sent the invitation, ask them to cancel it, and set the meeting's status in the engagement state.",
                code="not_scheduled",
            )
        plan = {
            "platform": cal["platform"], "start": as_utc(cal["start"]), "end": as_utc(cal["end"]), "duration_min": int(cal["duration_min"]), "timezone": cal.get("timezone") or DEFAULT_TIMEZONE,
            "language": (cal.get("invitation") or {}).get("language") or engagement_language(self.svc)["primary"], "numerals": engagement_language(self.svc)["numerals"],
            "kind": str(meeting.get("kind") or "internal"), "title": (cal.get("invitation") or {}).get("title") or str(meeting.get("title") or ""),
            "message": None, "agenda": [], "signature": (cal.get("invitation") or {}).get("signature"), "guests": list(cal.get("attendees") or []), "warnings": [],
        }
        grant = self._authorise(meeting_id, cal, operation="cancel", plan=plan, reason=reason)
        warnings: list[str] = []
        conference = cal.get("conference") or {}
        told = 0
        if cal.get("invite_channel") == "google_calendar":
            gcal, _ = self.google()
            removed = gcal.delete_event(cal["event_id"], send_updates="all")
            told = len(plan["guests"]) if removed else 0
            if not removed:
                warnings.append("The calendar entry was already gone from Google Calendar, so Google sent no cancellation now.")
        elif plan["guests"]:
            text = self._invitation(plan, join_url="", change="cancelled", reason=reason)
            told = self._send_imip(meeting_id, cal, plan, text, method="CANCEL", grant=grant, warnings=warnings)
        if cal.get("platform") == "zoom" and conference.get("id"):
            try:
                self.zoom().delete_meeting(conference["id"])
            except CalendarError as exc:
                warnings.append(f"The guests were told, but the Zoom meeting itself could not be deleted: {exc.message} Delete it by hand in zoom.us > Meetings.")
        done = self._describe("cancel", meeting_id, plan).replace("Cancel", "Cancelled", 1) + f"; {told} guest(s) told"
        cal.update({"state": "cancelled", "cancelled_at": iso(self.now()), "warnings": warnings})
        self._begin_sync(cal, grant, done)
        self._log(cal, "cancel", reason=reason, guests_told=told, level=grant["level"], approval=grant.get("approval"))
        self.save_calendar(meeting_id, cal)
        approval_id = self._finish(meeting_id, cal, lambda apv: self._write_cancelled(meeting_id, apv, reason))
        operator_told = self._tell_operator(grant, f"Horus cancelled a meeting: {plan['title']}", [
            "Horus cancelled a meeting and told the guests (autonomy level: notify).",
            "",
            f"Meeting: {meeting_id}  {plan['title']}",
            f"Was planned for: {cal['start']} ({plan['timezone']})",
            "Guests: " + ", ".join(g["email"] for g in plan["guests"]),
            f"Audit record: {approval_id or 'none'}",
        ] + ([f"Reason given: {reason}"] if reason else []))
        if operator_told is False:
            warnings = warnings + [self._operator_warning()]
        return {"ok": True, "meeting": meeting_id, "cancelled": True, "platform": cal.get("platform"), "event_id": cal.get("event_id"), "guests_told": told, "autonomy_level": grant["level"], "approval": approval_id, "operator_notified": operator_told, "warnings": warnings}

    def _discard_draft(self, meeting_id: str, cal: dict) -> None:
        draft = cal.get("draft") or {}
        try:
            if draft.get("event_id") and self.settings.google_ready():
                self.google()[0].delete_event(draft["event_id"], send_updates="none")
            if (draft.get("zoom") or {}).get("id") and self.settings.zoom_ready():
                self.zoom().delete_meeting(draft["zoom"]["id"])
        finally:
            cal.pop("draft", None)
            self._log(cal, "draft_discarded")
            self.save_calendar(meeting_id, cal)

    # =============================================================================================
    # status
    # =============================================================================================
    def status(self, meeting_id: str, *, reply_ics: Optional[str] = None) -> dict:
        """Who has answered. Reads the guests' answers from Google Calendar; for email invitations, records the answer
        in a guest's reply (`reply_ics`: the text of the .ics file attached to the reply)."""
        meeting = self.meeting(meeting_id)
        cal = self.load_calendar(meeting_id)
        if self._repair(meeting_id, cal):
            meeting = self.meeting(meeting_id)
        if cal.get("state") != "scheduled":
            return {
                "ok": True, "meeting": meeting_id, "scheduled_by_horus": False, "state": cal.get("state"), "meeting_status": meeting.get("status"), "join_url": meeting.get("join_url"),
                "note": "Horus has not scheduled this meeting." if cal.get("state") == "none" else f"State in calendar.json: {cal.get('state')}.",
            }
        warnings: list[str] = []
        attendees = cal.get("attendees") or []
        event_missing = False
        if cal.get("invite_channel") == "google_calendar":
            gcal, _ = self.google()
            event = gcal.get_event(cal["event_id"])
            if event is None or event.get("status") == "cancelled":
                event_missing = True
                warnings.append("The calendar entry no longer exists in Google Calendar (it was deleted by hand). Guests may have received a cancellation from Google. Run the cancel command to close it in Horus, then create the meeting again if it should still take place.")
            else:
                answers = {str(a.get("email") or "").lower(): a for a in event.get("attendees") or []}
                for guest in attendees:
                    answer = answers.get(guest["email"].lower())
                    if answer:
                        guest["response"] = answer.get("responseStatus") or "needsAction"
                        if answer.get("comment"):
                            guest["comment"] = answer["comment"]
                cal.setdefault("event", {})["sequence"] = event.get("sequence")
        elif reply_ics:
            reply = ics.read_reply(reply_ics)
            if reply.get("uid") and reply["uid"] != cal.get("uid"):
                raise CalendarError("That reply belongs to a different invitation (its UID does not match this meeting).", code="reply_mismatch")
            if reply.get("method") not in (None, "REPLY"):
                raise CalendarError(f"That file is not a guest's reply (its method is {reply.get('method')}).", code="reply_mismatch")
            words = {"ACCEPTED": "accepted", "DECLINED": "declined", "TENTATIVE": "tentative", "NEEDS-ACTION": "needsAction"}
            for item in reply["replies"]:
                for guest in attendees:
                    if guest["email"].lower() == item["email"]:
                        guest["response"] = words.get(item["partstat"], "needsAction")
        counts = {key: sum(1 for g in attendees if g.get("response", "needsAction") == key) for key in ("accepted", "declined", "tentative", "needsAction")}
        confirmed = counts["accepted"] >= 1 and counts["declined"] == 0 and not event_missing
        cal["attendees"] = attendees
        seen = next((entry.get("responses") for entry in reversed(cal["history"]) if entry.get("action") == "status"), None)
        if seen != counts:
            self._log(cal, "status", responses=counts)
        self.save_calendar(meeting_id, cal)
        scheduling = meeting.get("scheduling") or {}
        wanted = "confirmed" if confirmed else "awaiting_reply"
        if scheduling.get("status") in ("awaiting_reply", "confirmed", "not_started", "slots_proposed") and scheduling.get("status") != wanted and str(meeting.get("status")) == "scheduled":
            patch: dict[str, Any] = {"scheduling": {"status": wanted}}
            if scheduling.get("selected_slot"):
                patch["scheduling"]["selected_slot"] = {"status": "accepted" if confirmed else "proposed"}
            self.svc.update("meetings", meeting_id, patch, reason=f"horus-calendar: guests' answers read ({counts['accepted']} accepted, {counts['declined']} declined)")
        if counts["declined"]:
            names = ", ".join(g.get("name") or g["email"] for g in attendees if g.get("response") == "declined")
            warnings.append(f"Declined: {names}. Consider proposing another time (the slots command), then the update command with --start.")
        conference = cal.get("conference") or {}
        return {
            "ok": True, "meeting": meeting_id, "scheduled_by_horus": True, "platform": cal.get("platform"), "join_url": conference.get("join_url"), "event_id": cal.get("event_id"),
            "invite_channel": cal.get("invite_channel"), "start": cal.get("start"), "end": cal.get("end"), "timezone": cal.get("timezone"),
            "responses": counts, "confirmed": confirmed, "event_missing": event_missing,
            "attendees": [{"email": g["email"], "name": g.get("name"), "role": g.get("role"), "response": g.get("response", "needsAction"), **({"comment": g["comment"]} if g.get("comment") else {})} for g in attendees],
            "warnings": warnings,
        }

    # =============================================================================================
    # slots
    # =============================================================================================
    def slots(
        self,
        meeting_id: Optional[str] = None,
        *,
        duration_min: Optional[int] = None,
        days: int = 10,
        start_from: Optional[str | date | datetime] = None,
        count: int = 3,
        hours: Optional[str] = None,
        weekdays: Optional[str] = None,
        timezone_name: Optional[str] = None,
        exclude_dates: Sequence[str | date] = (),
        min_notice_hours: int = 24,
        save: bool = False,
    ) -> dict:
        """Free times on the Horus calendar inside working hours (default Sunday to Thursday, 09:00 to 17:00, Cairo)."""
        meeting = self.meeting(meeting_id) if meeting_id else None
        tz_name = timezone_name or DEFAULT_TIMEZONE
        tz = slots_mod.zone(tz_name)
        opening, closing = slots_mod.parse_hours(hours) if hours else (slots_mod.WorkingHours().start, slots_mod.WorkingHours().end)
        working = slots_mod.WorkingHours(weekdays=slots_mod.parse_weekdays(weekdays) if weekdays else slots_mod.SUNDAY_TO_THURSDAY, start=opening, end=closing, timezone_name=tz_name)
        minutes = duration_min
        if minutes is None and meeting:
            minutes = meeting.get("time_budget_min") or ((meeting.get("plan") or {}).get("time_budget_min")) or meeting.get("duration_min") or DEFAULT_DURATION.get(str(meeting.get("kind")), 60)  # the order `schedule` uses
        minutes = int(minutes or 60)
        now = self.now()
        earliest = now + timedelta(hours=max(0, min_notice_hours))
        if start_from:
            if isinstance(start_from, datetime):
                asked = as_utc(start_from)
            elif isinstance(start_from, date):
                asked = datetime.combine(start_from, opening, tzinfo=tz).astimezone(timezone.utc)
            else:
                text = str(start_from).strip()
                asked = datetime.combine(date.fromisoformat(text), opening, tzinfo=tz).astimezone(timezone.utc) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else parse_start(text, tz_name)
            earliest = max(earliest, asked)  # type: ignore[type-var]
        latest = earliest + timedelta(days=max(1, days))
        excluded = [d if isinstance(d, date) else date.fromisoformat(str(d)) for d in exclude_dates]

        warnings: list[str] = []
        busy: list[tuple[datetime, datetime]] = []
        checked = "engagement_only"
        if self.settings.google_ready():
            periods, note = self.google()[0].busy(earliest, latest)
            busy.extend(periods)
            checked = "google_calendar"
            if note:
                warnings.append(note)
        else:
            warnings.append("Google Calendar is not connected, so only this engagement's own meetings were treated as busy. " + self.settings.google_missing()[0])
        for other in self.svc.store.iter_records("meetings"):
            if other.get("status") not in ("scheduled", "requested", "joining", "in_progress") or (meeting_id and other.get("id") == meeting_id):
                continue
            begin = as_utc(other.get("scheduled_at"))
            if begin:
                busy.append((begin, begin + timedelta(minutes=int(other.get("time_budget_min") or other.get("duration_min") or 60))))
        found = slots_mod.propose(busy, duration_min=minutes, earliest=earliest, latest=latest, hours=working, count=count, exclude_dates=excluded)
        language = engagement_language(self.svc)
        out = []
        for slot in found:
            local = slot["start"]
            if language["primary"] == "ar":
                label = f"{wording.ar_short_date(local, language['numerals'])}، الساعة {wording.ar_time(local, language['numerals'])} {wording.ar_zone(tz_name)}"
            else:
                label = f"{wording.en_date(local)} at {wording.en_time(local)} {wording.en_zone(tz_name)}"
            out.append({"start": slot["start"].isoformat(), "end": slot["end"].isoformat(), "start_utc": iso(slot["start"]), "timezone": tz_name, "text": label})
        if not out:
            warnings.append("No free time was found in this period. Widen it with --days, or change the working hours.")
        if save and meeting_id and out:
            current = (meeting or {}).get("scheduling") or {}
            if current.get("status") in (None, "not_started", "slots_proposed", "rescheduling"):
                self.svc.update("meetings", meeting_id, {"scheduling": {"status": "slots_proposed", "proposed_slots": [{"start": s["start"], "end": s["end"], "timezone": tz_name, "status": "proposed"} for s in found]}}, reason="horus-calendar: free times proposed")
            else:
                warnings.append(f"The proposals were not saved on the meeting record because its scheduling status is '{current.get('status')}'.")
        return {
            "ok": True, "meeting": meeting_id, "duration_min": minutes, "timezone": tz_name,
            "working_hours": {"days": [name for name, number in slots_mod.WEEKDAY_NAMES.items() if number in working.weekdays], "from": opening.strftime("%H:%M"), "to": closing.strftime("%H:%M")},
            "searched": {"from": iso(earliest), "to": iso(latest)}, "busy_source": checked, "slots": out, "warnings": warnings,
        }


# =============================================================================================
# the operations as plain functions: workspace and meeting id first
# =============================================================================================
def _scheduler(workspace: Path | str, options: dict) -> Scheduler:
    keys = ("settings", "http", "state", "actor", "clock", "mail_settings", "smtp_factory")
    return Scheduler(workspace, **{key: options.pop(key) for key in keys if key in options})


def schedule(workspace: Path | str, meeting_id: str, **options: Any) -> dict:
    return _scheduler(workspace, options).schedule(meeting_id, **options)


def reschedule(workspace: Path | str, meeting_id: str, start: str | datetime, **options: Any) -> dict:
    return _scheduler(workspace, options).reschedule(meeting_id, start, **options)


def update(workspace: Path | str, meeting_id: str, **options: Any) -> dict:
    return _scheduler(workspace, options).update(meeting_id, **options)


def cancel(workspace: Path | str, meeting_id: str, **options: Any) -> dict:
    return _scheduler(workspace, options).cancel(meeting_id, **options)


def status(workspace: Path | str, meeting_id: str, **options: Any) -> dict:
    return _scheduler(workspace, options).status(meeting_id, **options)


def slots(workspace: Path | str, meeting_id: Optional[str] = None, **options: Any) -> dict:
    return _scheduler(workspace, options).slots(meeting_id, **options)
