"""`horus-calendar check`: what is configured, what is missing, and harmless read-only calls when credentials exist.

Nothing here creates, changes or sends anything. Secrets are never printed."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from . import ics, slots as slots_mod
from .config import SETUP_COMMAND, CalendarSettings, file_is_private
from .errors import CalendarError
from .google import (
    DELEGATION_PATH, REQUIRED_SCOPES, SCOPE_EVENTS, SCOPE_FREEBUSY, SCOPE_MEET_CREATED, SCOPE_MEET_SETTINGS, SCOPE_PURPOSE,
    GoogleCalendar, GoogleMeet, OAuthUserAuth, ServiceAccountAuth, build_google_auth,
)
from .net import Http
from .zoom import APP_PATH, RECOMMENDED_SCOPES, ZoomAuth, ZoomClient

OK, PROBLEM, NOTE = "ok", "problem", "note"


def _line(level: str, text: str, hint: Optional[str] = None) -> dict:
    return {"level": level, "text": text, **({"what_to_do": hint} if hint else {})}


def _from_error(exc: CalendarError) -> dict:
    return _line(PROBLEM, exc.message, exc.hint)


def check_google(settings: CalendarSettings, http: Http, *, live: bool, clock: Callable[[], float]) -> dict:
    lines: list[dict] = []
    mode = settings.google_mode()
    out: dict[str, Any] = {"mode": mode, "ready": False, "account": None, "lines": lines}
    if mode is None:
        lines.extend(_line(PROBLEM, text) for text in settings.google_missing())
        return out
    try:
        auth = build_google_auth(settings, http, clock=clock)
    except CalendarError as exc:
        lines.append(_from_error(exc))
        return out

    granted_ok = True
    if isinstance(auth, OAuthUserAuth):
        try:
            data = auth.data()
        except CalendarError as exc:
            lines.append(_from_error(exc))
            return out
        out["account"] = data.get("account")
        lines.append(_line(OK, f"Connected by Google sign-in as {data.get('account') or '(account not recorded)'}."))
        if settings.google_user and data.get("account") and settings.google_user.lower() != str(data["account"]).lower():
            lines.append(_line(PROBLEM, f"The sign-in belongs to {data['account']}, but HORUS_GOOGLE_USER says {settings.google_user}. Meetings would be created on the calendar of {data['account']}.", f"Run {SETUP_COMMAND} and sign in as the Horus mailbox user."))
        if not file_is_private(settings.google_oauth_token_file):
            lines.append(_line(PROBLEM, f"The sign-in file {settings.google_oauth_token_file} can be read by other users of this Mac.", f"Run {SETUP_COMMAND} again; it stores the file so that only you can read it."))
        if settings.google_sa_file.is_file():
            lines.append(_line(NOTE, "A service-account key file is also present; it is not used while the Google sign-in exists."))
        if live:
            try:
                auth.token([])
            except CalendarError as exc:
                lines.append(_from_error(exc))
                return out
            for scope in REQUIRED_SCOPES:
                if scope in auth.granted:
                    lines.append(_line(OK, f"Permission to {SCOPE_PURPOSE[scope]}."))
                else:
                    granted_ok = granted_ok and scope != SCOPE_EVENTS
                    lines.append(_line(PROBLEM, f"Missing permission to {SCOPE_PURPOSE[scope]}.", auth.scope_hint(scope)))
            if SCOPE_EVENTS not in auth.granted:
                return out
    elif isinstance(auth, ServiceAccountAuth):
        try:
            key = auth.key()
        except CalendarError as exc:
            lines.append(_from_error(exc))
            return out
        out["account"] = settings.google_user
        lines.append(_line(OK, f"Service account {key.get('client_email')} acting as {settings.google_user} (domain-wide delegation)."))
        lines.append(_line(NOTE, f"Client ID for the delegation entry: {key.get('client_id')}. Scopes for the entry: {', '.join(REQUIRED_SCOPES)}"))
        if str(settings.google_user or "").lower().endswith(("@gmail.com", "@googlemail.com")):
            lines.append(_line(PROBLEM, f"{settings.google_user} is a personal Gmail address. A service account can act only as a user of your Google Workspace.", f"Run {SETUP_COMMAND} and enter the Horus mailbox of your Workspace domain."))
        if not file_is_private(settings.google_sa_file):
            lines.append(_line(PROBLEM, f"The key file {settings.google_sa_file} can be read by other users of this Mac.", f"Run {SETUP_COMMAND} again; it stores the file so that only you can read it."))
        if live:
            refused = []
            for scope in REQUIRED_SCOPES:
                try:
                    auth.token([scope])
                    lines.append(_line(OK, f"Permission to {SCOPE_PURPOSE[scope]}."))
                except CalendarError as exc:
                    refused.append(scope)
                    if exc.code != "google_delegation":
                        lines.append(_from_error(exc))
                        return out
            if len(refused) == len(REQUIRED_SCOPES):
                lines.append(_line(PROBLEM, f"Google does not let the service account act as {settings.google_user} yet.", f"In {DELEGATION_PATH}, add client ID {key.get('client_id')} with these scopes: {', '.join(REQUIRED_SCOPES)}. A new entry usually works within minutes and can take up to 24 hours."))
                return out
            for scope in refused:
                lines.append(_line(PROBLEM, f"Missing permission to {SCOPE_PURPOSE[scope]}.", auth.scope_hint(scope)))
            if SCOPE_EVENTS in refused:
                return out
    if not live:
        out["ready"] = True
        lines.append(_line(NOTE, "Credentials are in place; no call to Google was made (run without --offline to test them)."))
        return out

    calendar, meet = GoogleCalendar(auth, http), GoogleMeet(auth, http)
    now = datetime.fromtimestamp(clock(), timezone.utc)
    try:
        calendar.list_events(now, now + timedelta(days=1), max_results=1)
        lines.append(_line(OK, "Google Calendar answered: the Horus calendar can be read."))
        out["ready"] = True
    except CalendarError as exc:
        lines.append(_from_error(exc))
        return out
    try:
        busy = calendar.freebusy(now, now + timedelta(days=7))
        lines.append(_line(OK, f"Free/busy answered: {len(busy)} busy period(s) in the next seven days."))
    except CalendarError as exc:
        lines.append(_line(PROBLEM, "Free/busy could not be read (free times will be worked out from the list of events instead): " + exc.message, exc.hint))
    try:
        meet.get_space("aaa-bbbb-ccc")  # a room that does not exist: the answer shows whether the Meet API is reachable
        lines.append(_line(OK, "Google Meet API answered."))
    except CalendarError as exc:
        if exc.code in ("google_api_disabled", "google_scope_missing", "google_auth", "google_delegation"):
            lines.append(_line(PROBLEM, "Meet rooms cannot be opened for guests yet (meetings still work; guests may have to ask to join): " + exc.message, exc.hint))
        elif exc.code in ("google_not_found", "google_forbidden", "google_error"):
            lines.append(_line(OK, "Google Meet API answered: Horus can set the room so that guests enter without waiting."))
        else:
            lines.append(_line(NOTE, "The Google Meet API could not be tested just now: " + exc.message))
    lines.append(_line(NOTE, f"New Meet rooms are set to '{settings.meet_access_type}'. The switch 'Host must join before anyone else' cannot be set by any API: keep it off in admin.google.com > Apps > Google Workspace > Google Meet > Meet safety settings."))
    if settings.meet_bot_account:
        lines.append(_line(NOTE, f"Horus will try to add {settings.meet_bot_account} as a co-host of each room (permission {SCOPE_MEET_CREATED}); Google documents this only for rooms an app creates itself, so it may refuse."))
    return out


def check_zoom(settings: CalendarSettings, http: Http, *, live: bool, clock: Callable[[], float]) -> dict:
    lines: list[dict] = []
    out: dict[str, Any] = {"ready": False, "host": settings.zoom_user, "lines": lines}
    missing = settings.zoom_missing()
    if missing:
        lines.extend(_line(PROBLEM if settings.zoom_started() else NOTE, text) for text in missing)
        return out
    if not live:
        out["ready"] = True
        lines.append(_line(NOTE, "The four Zoom values are set; no call to Zoom was made (run without --offline to test them)."))
        return out
    auth = ZoomAuth(settings.zoom_account_id or "", settings.zoom_client_id or "", settings.zoom_client_secret or "", http, clock=clock)
    try:
        auth.token()
    except CalendarError as exc:
        lines.append(_from_error(exc))
        return out
    lines.append(_line(OK, "Zoom accepted the Server-to-Server app."))
    lacking = auth.missing_permissions()
    for operation, scope in lacking.items():
        lines.append(_line(PROBLEM, f"The Zoom app has no permission to {operation}.", f"Open {APP_PATH} > Scopes > Add Scopes and add {scope}."))
    if not auth.scopes:
        lines.append(_line(NOTE, f"Zoom did not list the app's permissions; they should include: {', '.join(RECOMMENDED_SCOPES)}."))
    out["ready"] = "create a meeting" not in lacking
    if auth.can_read_users():
        try:
            user = ZoomClient(auth, http).get_user(settings.zoom_user or "")
            if user.get("type") == 1:
                lines.append(_line(PROBLEM, f"The Zoom user {settings.zoom_user} has a Basic (free) licence: meetings with several people end after 40 minutes.", "Give that user a Zoom Pro licence (zoom.us > Admin > User Management > Users)."))
            else:
                lines.append(_line(OK, f"The Zoom host {settings.zoom_user} exists and is licensed."))
        except CalendarError as exc:
            lines.append(_from_error(exc))
            if exc.code == "zoom_user_unknown":
                out["ready"] = False
    else:
        lines.append(_line(NOTE, f"The host account {settings.zoom_user} was not looked up (the app has no permission to read users; add user:read:user:admin to let this check confirm it). It is confirmed when the first meeting is created."))
    return out


def check_mail(settings: CalendarSettings, zoom_ready: bool, google_ready: bool) -> dict:
    lines: list[dict] = []
    try:
        missing = ics.mail_missing(ics.load_mail_settings())
    except Exception as exc:  # the mail package could not be read: say so, do not stop the check
        missing = [f"mail settings could not be read ({type(exc).__name__})"]
    needed = zoom_ready and not google_ready
    if missing:
        lines.append(_line(PROBLEM if needed else NOTE, "The Horus mailbox is not set up for sending (" + ", ".join(missing) + "). It is used to send Zoom invitations when Google Calendar is not connected, and to tell the operator.", "Run ~/Horus/configure."))
    else:
        lines.append(_line(OK, "The Horus mailbox can send (used for Zoom invitations when Google Calendar is not connected, and to tell the operator)."))
    if not settings.operator_email:
        lines.append(_line(NOTE, "HORUS_OPERATOR_EMAIL is not set: at the autonomy level 'notify' the operator gets no email about scheduled meetings (the engagement log still records them)."))
    return {"ready": not missing, "lines": lines}


def run_check(settings: CalendarSettings, http: Optional[Http] = None, *, live: bool = True, clock: Callable[[], float] = time.time) -> dict:
    http = http or Http()
    google = check_google(settings, http, live=live, clock=clock)
    zoom = check_zoom(settings, http, live=live, clock=clock)
    mail = check_mail(settings, zoom["ready"], google["ready"])
    zone_problem = slots_mod.timezone_data_ok()
    clock_lines = [_line(PROBLEM, zone_problem)] if zone_problem else [_line(OK, "Time-zone data knows Egypt's summer time.")]
    return {
        "ok": bool(google["ready"] or zoom["ready"]),
        "ready": {"google_meet": bool(google["ready"]), "zoom": bool(zoom["ready"] and (google["ready"] or mail["ready"]))},
        "google": google,
        "zoom": zoom,
        "mail": mail,
        "time": {"lines": clock_lines},
        "settings_file": str(settings.env_file) if settings.env_file else None,
    }


def render(report: dict) -> str:
    marks = {OK: "✓", PROBLEM: "✗", NOTE: "·"}
    out: list[str] = []
    titles = (("google", "Google Calendar and Google Meet"), ("zoom", "Zoom"), ("mail", "Horus mailbox"), ("time", "Time"))
    for key, title in titles:
        out.append("")
        out.append(title)
        for line in report[key]["lines"]:
            out.append(f"  {marks[line['level']]} {line['text']}")
            if line.get("what_to_do"):
                out.append(f"      What to do: {line['what_to_do']}")
    out.append("")
    ready = report["ready"]
    if ready["google_meet"] and ready["zoom"]:
        out.append("Result: Horus can create Google Meet and Zoom meetings and send the invitations.")
    elif ready["google_meet"]:
        out.append("Result: Horus can create Google Meet meetings and send the invitations. Zoom is not ready (see above).")
    elif ready["zoom"]:
        out.append("Result: Horus can create Zoom meetings and send the invitations. Google Meet is not ready (see above).")
    else:
        out.append("Result: Horus cannot create meetings yet. Follow the 'What to do' lines above.")
    return "\n".join(out) + "\n"
