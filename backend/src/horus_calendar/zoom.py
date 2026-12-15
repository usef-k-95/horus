"""Zoom: Server-to-Server OAuth and the Meetings API, over plain HTTPS.

Zoom sends no invitation to anyone when a meeting is created through the API. This module only creates,
changes and deletes the meeting; `service.py` sends the invitation (a Google Calendar event that carries the
Zoom link, or an email invitation).

A meeting must let guests and the Horus notetaker in with nobody hosting, so it is created with a passcode
embedded in the link, the waiting room off and "join before host" on at any time. An account-level lock in
Zoom can override any of these; the answer Zoom gives is checked and each difference is reported in words."""

from __future__ import annotations

import re
import secrets
import time
from datetime import datetime
from typing import Any, Callable, Optional
from urllib.parse import quote, urlsplit

import httpx

from .config import SETUP_COMMAND, SETUP_GUIDE
from .errors import CalendarError
from .google import utc_stamp
from .net import Http

ZOOM_TOKEN_URL = "https://zoom.us/oauth/token"
ZOOM_API = "https://api.zoom.us/v2"
APP_PATH = "marketplace.zoom.us > Manage > Created Apps > your Server-to-Server OAuth app"

# Any one name in a row is enough for that operation (new "granular" names first, then the classic ones).
SCOPES_FOR = {
    "create a meeting": ("meeting:write:meeting:admin", "meeting:write:meeting", "meeting:write:admin", "meeting:write"),
    "change a meeting": ("meeting:update:meeting:admin", "meeting:update:meeting", "meeting:write:admin", "meeting:write"),
    "delete a meeting": ("meeting:delete:meeting:admin", "meeting:delete:meeting", "meeting:write:admin", "meeting:write"),
    "read a meeting": ("meeting:read:meeting:admin", "meeting:read:meeting", "meeting:read:admin", "meeting:read", "meeting:write:admin", "meeting:write"),
}
RECOMMENDED_SCOPES = ("meeting:write:meeting:admin", "meeting:update:meeting:admin", "meeting:delete:meeting:admin", "meeting:read:meeting:admin")
USER_READ_SCOPES = ("user:read:user:admin", "user:read:user", "user:read:admin", "user:read")


def _body(response: httpx.Response) -> dict:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def new_passcode() -> str:
    """Six digits, never a run or a repeat (Zoom accounts may refuse weak passcodes)."""
    while True:
        code = f"{secrets.randbelow(900000) + 100000}"
        steps = {int(b) - int(a) for a, b in zip(code, code[1:])}
        if len(set(code)) >= 4 and steps not in ({1}, {-1}, {0}):
            return code


class ZoomAuth:
    """Account-level access token (one hour), cached in memory."""

    def __init__(self, account_id: str, client_id: str, client_secret: str, http: Http, clock: Callable[[], float] = time.time) -> None:
        self.account_id = account_id
        self.client_id = client_id
        self._client_secret = client_secret
        self.http = http
        self.clock = clock
        self._access: Optional[tuple[str, float]] = None
        self.scopes: set[str] = set()
        self.api_base = ZOOM_API

    def invalidate(self) -> None:
        self._access = None

    def token(self) -> str:
        if self._access and self.clock() < self._access[1] - 60:
            return self._access[0]
        response = self.http.send(
            "POST", ZOOM_TOKEN_URL, service="Zoom", repeatable=True,
            data={"grant_type": "account_credentials", "account_id": self.account_id},
            auth=(self.client_id, self._client_secret),
        )
        body = _body(response)
        if response.status_code != 200 or not body.get("access_token"):
            reason = str(body.get("reason") or body.get("error_description") or body.get("error") or body.get("message") or f"error {response.status_code}")
            raise CalendarError(
                f"Zoom refused the sign-in of the Server-to-Server app: {reason}.",
                hint=(
                    f"Check three things in {APP_PATH}: the Account ID, Client ID and Client Secret on the 'App Credentials' page are the ones you entered "
                    f"(run {SETUP_COMMAND} to enter them again), the app is activated on its 'Activation' page, and it was not deleted."
                ),
                code="zoom_auth",
                detail={"status": response.status_code, "reason": reason},
            )
        self._access = (str(body["access_token"]), self.clock() + float(body.get("expires_in") or 3600))
        self.scopes = set(str(body.get("scope") or "").replace(",", " ").split())
        base = str(body.get("api_url") or "")
        parts = urlsplit(base) if base else None
        if parts and parts.scheme == "https" and parts.hostname and (parts.hostname == "zoom.us" or parts.hostname.endswith(".zoom.us")):
            self.api_base = base.rstrip("/") + "/v2"
        return self._access[0]

    def missing_permissions(self) -> dict[str, str]:
        """{operation: the scope to add} for every operation the app's token does not cover. Empty when unknown or complete."""
        if not self.scopes:
            return {}
        return {operation: names[0] for operation, names in SCOPES_FOR.items() if not self.scopes.intersection(names)}

    def can_read_users(self) -> bool:
        return bool(self.scopes.intersection(USER_READ_SCOPES))


def explain(response: httpx.Response, *, doing: str, host: Optional[str] = None) -> CalendarError:
    body = _body(response)
    code, message, status = body.get("code"), str(body.get("message") or "").strip(), response.status_code
    detail = {"status": status, "code": code, "message": message}
    lowered = message.lower()
    scopes = re.search(r"scopes?:?\s*\[([^\]]+)\]", message)
    if code == 4711 or "does not contain scopes" in lowered or scopes:
        wanted = scopes.group(1).strip() if scopes else "the meeting permissions listed in the set-up guide"
        return CalendarError(
            f"The Zoom app is missing a permission, so Zoom refused while {doing}.",
            hint=f"Open {APP_PATH} > Scopes > Add Scopes and add one of: {wanted}. Then run the same command again (no need to enter the keys again).",
            code="zoom_scope_missing",
            detail=detail,
        )
    if status == 401 or code == 124:
        return CalendarError(f"Zoom did not accept the access token while {doing}.", hint=f"Run {SETUP_COMMAND} and enter the three Zoom values again; check that the app is still activated.", code="zoom_auth", detail=detail)
    if code in (1001, 1010) or (status == 404 and "user" in lowered):
        return CalendarError(
            f"Zoom has no user {host or '(ZOOM_USER)'} in this account.",
            hint=f"ZOOM_USER must be the sign-in email address of the licensed Zoom user who hosts Horus meetings. Run {SETUP_COMMAND} and enter it again.",
            code="zoom_user_unknown",
            detail=detail,
        )
    if code == 3001 or (status == 404 and "meeting" in lowered):
        return CalendarError(f"Zoom no longer has this meeting (it was deleted or has expired), so it refused while {doing}.", hint="Cancel the meeting in Horus and create it again.", code="zoom_meeting_gone", detail=detail)
    if code == 3161:
        return CalendarError(
            f"The Zoom user {host or '(ZOOM_USER)'} is not allowed to host meetings.",
            hint="In zoom.us > Admin > User Management > Users, give that user a paid licence (Zoom Pro or higher) and check that scheduling is not restricted.",
            code="zoom_host_not_allowed",
            detail=detail,
        )
    if status == 429:
        if "daily" in lowered:
            return CalendarError(
                "Zoom's daily limit for this host has been reached (100 create or change requests a day).",
                hint="The limit clears at midnight UTC (02:00 in Cairo in winter, 03:00 in summer). Run the same command after that.",
                code="zoom_rate_limit",
                detail=detail,
            )
        return CalendarError(f"Zoom is limiting how fast Horus may work, and kept refusing while {doing}.", hint="Wait a minute and run the same command again.", code="zoom_rate_limit", detail=detail)
    if status >= 500:
        return CalendarError(f"Zoom had a temporary problem while {doing} (error {status}).", hint="Run the same command again in a few minutes.", code="zoom_unavailable", detail=detail)
    return CalendarError(f"Zoom rejected the request while {doing} (error {status}{', code ' + str(code) if code else ''}): {message or 'no explanation given'}.", code="zoom_error", detail=detail)


class ZoomClient:
    def __init__(self, auth: ZoomAuth, http: Http) -> None:
        self.auth = auth
        self.http = http

    def _call(self, method: str, path: str, *, doing: str, host: Optional[str] = None, params: Optional[dict] = None, body: Any = None, repeatable: Optional[bool] = None, accept: tuple[int, ...] = ()) -> httpx.Response:
        response: Optional[httpx.Response] = None
        for attempt in (1, 2):
            token = self.auth.token()
            response = self.http.send(method, self.auth.api_base + path, service="Zoom", headers={"Authorization": f"Bearer {token}"}, params=params, json=body, repeatable=repeatable)
            expired = response.status_code == 401 or _body(response).get("code") == 124
            if expired and attempt == 1:
                self.auth.invalidate()  # the hour is over: one fresh token, one more try
                continue
            break
        assert response is not None
        if response.status_code < 300 or response.status_code in accept:
            return response
        raise explain(response, doing=doing, host=host)

    @staticmethod
    def _payload(*, topic: Optional[str], start: Optional[datetime], duration_min: Optional[int], timezone_name: Optional[str], agenda: Optional[str]) -> dict:
        payload: dict[str, Any] = {}
        if topic is not None:
            payload["topic"] = topic[:200]
        if agenda is not None:
            payload["agenda"] = agenda[:2000]
        if start is not None:
            payload["start_time"] = utc_stamp(start)
        if timezone_name:
            payload["timezone"] = timezone_name
        if duration_min is not None:
            payload["duration"] = max(1, min(int(duration_min), 1440))
        return payload

    def create_meeting(self, host: str, *, topic: str, start: datetime, duration_min: int, timezone_name: str, agenda: Optional[str] = None) -> dict:
        """Create a scheduled meeting on the host user and return what Zoom actually applied, with warnings in words."""
        payload = self._payload(topic=topic, start=start, duration_min=duration_min, timezone_name=timezone_name, agenda=agenda)
        payload["type"] = 2
        payload["password"] = new_passcode()
        payload["settings"] = {
            "join_before_host": True,
            "jbh_time": 0,
            "waiting_room": False,
            "meeting_authentication": False,
            "mute_upon_entry": False,
            "auto_recording": "none",
            "approval_type": 2,
            "host_video": False,
            "participant_video": False,
        }
        path = f"/users/{quote(host, safe='@')}/meetings"
        # A create is never repeated blindly: after a network failure it is unknown whether Zoom made the meeting.
        response = self._call("POST", path, doing="creating the Zoom meeting", host=host, body=payload, repeatable=False, accept=(400,))
        if response.status_code == 400:
            message = str(_body(response).get("message") or "").lower()
            if "passcode" not in message and "password" not in message:
                raise explain(response, doing="creating the Zoom meeting", host=host)
            # The account has its own passcode rules: let Zoom generate one that satisfies them.
            payload.pop("password", None)
            payload["default_password"] = True
            response = self._call("POST", path, doing="creating the Zoom meeting", host=host, body=payload, repeatable=False)
        return self._normalise(response.json())

    @staticmethod
    def _normalise(data: dict) -> dict:
        settings = data.get("settings") or {}
        join_url = str(data.get("join_url") or "")
        warnings: list[str] = []
        where = "zoom.us > Settings > Meeting"
        if not join_url:
            raise CalendarError("Zoom created a meeting but returned no join link.", hint="Look at the meeting list in zoom.us and delete the meeting there, then run the command again.", code="zoom_error")
        if settings.get("waiting_room"):
            warnings.append(
                "Zoom kept the waiting room switched on (an account setting is locked), so guests will wait until a host lets them in, and nobody is hosting. "
                f"What to do: in {where} > Security, switch 'Waiting Room' off (an administrator may have to unlock it), then cancel this meeting in Horus and create it again."
            )
        if settings.get("join_before_host") is False:
            warnings.append(
                "Zoom did not allow guests to join before the host, so the meeting will not start until the host account signs in. "
                f"What to do: in {where} > Schedule Meeting, switch on 'Allow participants to join before host', then cancel this meeting in Horus and create it again."
            )
        if settings.get("meeting_authentication"):
            warnings.append(
                "Zoom requires guests to be signed in to a Zoom account for this meeting. "
                f"What to do: in {where} > Security, switch off 'Only authenticated users can join meetings', then cancel this meeting in Horus and create it again."
            )
        passcode = data.get("password") or None
        if passcode and "pwd=" not in join_url:
            warnings.append(
                "The Zoom link does not carry the passcode, so guests must type it (it is written in the invitation). "
                f"To make the link work with one click: in {where} > Security, switch on 'Embed passcode in invite link for one-click join'."
            )
        return {
            "id": str(data.get("id") or ""),
            "join_url": join_url,
            "passcode": passcode,
            "host_email": data.get("host_email"),
            "start_time": data.get("start_time"),
            "duration": data.get("duration"),
            "timezone": data.get("timezone"),
            "settings": {key: settings.get(key) for key in ("waiting_room", "join_before_host", "jbh_time", "meeting_authentication")},
            "warnings": warnings,
        }

    def get_meeting(self, meeting_id: str) -> Optional[dict]:
        response = self._call("GET", f"/meetings/{quote(str(meeting_id), safe='')}", doing="reading the Zoom meeting", accept=(404,))
        return None if response.status_code == 404 else response.json()

    def update_meeting(self, meeting_id: str, *, topic: Optional[str] = None, start: Optional[datetime] = None, duration_min: Optional[int] = None, timezone_name: Optional[str] = None, agenda: Optional[str] = None) -> None:
        payload = self._payload(topic=topic, start=start, duration_min=duration_min, timezone_name=timezone_name, agenda=agenda)
        if payload:
            self._call("PATCH", f"/meetings/{quote(str(meeting_id), safe='')}", doing="changing the Zoom meeting", body=payload)

    def delete_meeting(self, meeting_id: str) -> bool:
        """True when the meeting was deleted now; False when Zoom no longer had it."""
        response = self._call("DELETE", f"/meetings/{quote(str(meeting_id), safe='')}", doing="deleting the Zoom meeting", params={"schedule_for_reminder": "false", "cancel_meeting_reminder": "false"}, accept=(404,))
        return response.status_code < 300

    def get_user(self, user: str) -> dict:
        return self._call("GET", f"/users/{quote(user, safe='@')}", doing="reading the Zoom host account", host=user).json()


def zoom_setup_note() -> str:
    return f"The Zoom steps (Zoom Pro, the Server-to-Server OAuth app and its scopes) are in {SETUP_GUIDE}."
