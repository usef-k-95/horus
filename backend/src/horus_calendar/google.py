"""Google: authorisation, the Calendar API (v3) and the Meet REST API (v2), over plain HTTPS.

Two ways to be authorised, chosen by `build_google_auth`:

* `OAuthUserAuth` (recommended): the Horus mailbox user signed in once in the browser; a refresh token is
  kept in ~/.horus/google-oauth.json and exchanged for one-hour access tokens.
* `ServiceAccountAuth` (alternative): a service-account key signs a JWT whose `sub` is the Horus mailbox
  user (domain-wide delegation).

Access tokens are cached in memory until a minute before they expire. No Google client library is used."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional
from urllib.parse import quote, urlsplit

import httpx
import jwt

from .config import SETUP_COMMAND, SETUP_GUIDE, CalendarSettings, write_private_text
from .errors import CalendarError, NotConfigured
from .net import Http

TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
CALENDAR_API = "https://www.googleapis.com/calendar/v3"
MEET_API = "https://meet.googleapis.com/v2"

SCOPE_EVENTS = "https://www.googleapis.com/auth/calendar.events"
SCOPE_FREEBUSY = "https://www.googleapis.com/auth/calendar.freebusy"
SCOPE_MEET_SETTINGS = "https://www.googleapis.com/auth/meetings.space.settings"
SCOPE_MEET_CREATED = "https://www.googleapis.com/auth/meetings.space.created"  # only for the optional co-host attempt
SCOPE_EMAIL = "https://www.googleapis.com/auth/userinfo.email"

# What Horus needs, and why, in the words Google shows on its consent page.
REQUIRED_SCOPES = (SCOPE_EVENTS, SCOPE_FREEBUSY, SCOPE_MEET_SETTINGS)
SCOPE_PURPOSE = {
    SCOPE_EVENTS: "create, change and cancel calendar events and send the invitations",
    SCOPE_FREEBUSY: "see when the Horus calendar is busy, to propose free times",
    SCOPE_MEET_SETTINGS: "set the Meet room so that guests enter without waiting",
    SCOPE_MEET_CREATED: "try to add the notetaker account as a co-host (optional)",
}

ENABLE_CALENDAR_API_URL = "https://console.cloud.google.com/flows/enableapi?apiid=calendar-json.googleapis.com"
ENABLE_MEET_API_URL = "https://console.cloud.google.com/flows/enableapi?apiid=meet.googleapis.com"
DELEGATION_PATH = "admin.google.com > Security > Access and data control > API controls > Manage Domain Wide Delegation"

RATE_LIMIT_REASONS = {"rateLimitExceeded", "userRateLimitExceeded", "RATE_LIMIT_EXCEEDED"}


def utc_stamp(value: datetime) -> str:
    """RFC 3339 in UTC, the form every Google endpoint accepts."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_stamp(value: str) -> datetime:
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def error_info(response: httpx.Response) -> dict:
    """{"reason", "message"} from a Google error body, whichever of Google's three shapes it has."""
    reason, message = "", ""
    try:
        body = response.json()
    except (ValueError, json.JSONDecodeError):
        body = None
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            message = str(err.get("message") or "")
            errors = err.get("errors") or []
            if errors and isinstance(errors[0], dict):
                reason = str(errors[0].get("reason") or "")
            for detail in err.get("details") or []:
                if isinstance(detail, dict) and detail.get("reason"):
                    reason = reason or str(detail["reason"])
                    if detail["reason"] in ("ACCESS_TOKEN_SCOPE_INSUFFICIENT", "SERVICE_DISABLED", "RATE_LIMIT_EXCEEDED"):
                        reason = str(detail["reason"])
            reason = reason or str(err.get("status") or "")
        elif isinstance(err, str):
            reason = err
            message = str(body.get("error_description") or "")
    if not message:
        message = (response.text or "").strip()[:300]
    return {"reason": reason, "message": message}


def is_rate_limited(response: httpx.Response) -> bool:
    """Google reports some rate limits as 403; those are worth waiting for and trying again."""
    return response.status_code == 403 and error_info(response)["reason"] in RATE_LIMIT_REASONS


# =============================================================================================
# authorisation
# =============================================================================================
class GoogleAuth:
    """How Horus proves to Google that it may act as the Horus mailbox user."""

    mode = ""
    account: Optional[str] = None

    def token(self, scopes: Iterable[str]) -> str:  # pragma: no cover - interface
        raise NotImplementedError

    def invalidate(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def scope_hint(self, scope: str) -> str:  # pragma: no cover - interface
        raise NotImplementedError

    def resign_hint(self) -> str:  # pragma: no cover - interface
        raise NotImplementedError


def _safe_token_url(candidate: Any) -> str:
    """Only Google's own token endpoint is ever used, whatever a file says."""
    try:
        parts = urlsplit(str(candidate or ""))
    except ValueError:
        return TOKEN_URL
    return str(candidate) if parts.scheme == "https" and parts.hostname == "oauth2.googleapis.com" else TOKEN_URL


class ServiceAccountAuth(GoogleAuth):
    """Service-account key plus domain-wide delegation: a signed JWT with `sub` = the Horus mailbox user."""

    mode = "service_account"

    def __init__(self, key_file: Path, subject: str, http: Http, clock: Callable[[], float] = time.time) -> None:
        self.key_file = Path(key_file).expanduser()
        self.subject = subject
        self.account = subject
        self.http = http
        self.clock = clock
        self._key: Optional[dict] = None
        self._cache: dict[tuple[str, ...], tuple[str, float]] = {}

    def key(self) -> dict:
        if self._key is None:
            self._key = read_service_account_file(self.key_file)
        return self._key

    def client_id(self) -> Optional[str]:
        return self.key().get("client_id")

    def invalidate(self) -> None:
        self._cache.clear()

    def scope_hint(self, scope: str) -> str:
        return (
            f"In {DELEGATION_PATH}, open the entry for client ID {self.client_id() or '(see the key file)'} and add this scope to the list: {scope}. "
            "Changes usually work within minutes and can take up to 24 hours."
        )

    def resign_hint(self) -> str:
        return f"Check that the service account and its key still exist in Google Cloud; if the key was deleted, create a new one and run {SETUP_COMMAND} again."

    def _assertion(self, scopes: tuple[str, ...]) -> tuple[str, str]:
        key = self.key()
        token_url = _safe_token_url(key.get("token_uri"))
        now = int(self.clock())
        claims = {"iss": key["client_email"], "sub": self.subject, "scope": " ".join(scopes), "aud": token_url, "iat": now - 30, "exp": now + 3570}
        headers = {"kid": key["private_key_id"]} if key.get("private_key_id") else None
        try:
            return jwt.encode(claims, key["private_key"], algorithm="RS256", headers=headers), token_url
        except Exception as exc:  # a damaged key file: PyJWT and cryptography raise several types
            raise CalendarError(
                f"The private key in {self.key_file} cannot be used ({type(exc).__name__}).",
                hint=f"The file is damaged or incomplete. Create a new key for the service account, download it and run {SETUP_COMMAND} again.",
                code="google_key_file",
            ) from exc

    def token(self, scopes: Iterable[str]) -> str:
        wanted = tuple(sorted(set(scopes)))
        cached = self._cache.get(wanted)
        if cached and self.clock() < cached[1] - 60:
            return cached[0]
        assertion, token_url = self._assertion(wanted)
        response = self.http.send(
            "POST", token_url, service="Google", repeatable=True,
            data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion},
        )
        if response.status_code != 200:
            raise self._token_error(response, wanted)
        body = response.json()
        token = body.get("access_token")
        if not token:
            raise CalendarError("Google answered the sign-in request without an access token.", hint="Run the same command again in a minute.", code="google_auth")
        self._cache[wanted] = (token, self.clock() + float(body.get("expires_in") or 3600))
        return token

    def _token_error(self, response: httpx.Response, scopes: tuple[str, ...]) -> CalendarError:
        info = error_info(response)
        reason, message = info["reason"], info["message"]
        lowered = message.lower()
        scope_list = ", ".join(scopes)
        if reason in ("unauthorized_client", "access_denied"):
            return CalendarError(
                f"Google refused to let the service account act as {self.subject} for: {scope_list}.",
                hint=(
                    f"The domain-wide delegation entry is missing, lists other scopes, or was added too recently. In {DELEGATION_PATH}, check that "
                    f"client ID {self.client_id() or '(see the key file)'} is listed (the number, not the email address) with exactly these scopes, separated by commas: "
                    f"{', '.join(REQUIRED_SCOPES)}. A new or changed entry usually works within minutes and can take up to 24 hours."
                ),
                code="google_delegation",
                detail=info,
            )
        if reason == "invalid_grant" and ("invalid email" in lowered or "not a valid email" in lowered or "user id" in lowered):
            return CalendarError(
                f"Google does not know a user called {self.subject}.",
                hint=f"HORUS_GOOGLE_USER must be the full address of the Horus mailbox in your Google Workspace (not an alias or a group, and not a gmail.com address). Run {SETUP_COMMAND} and enter it again.",
                code="google_user_unknown",
                detail=info,
            )
        if reason == "invalid_grant" and "signature" in lowered:
            return CalendarError(
                "Google rejected the service-account key: it no longer matches a key on the service account.",
                hint=f"The key was deleted or replaced in Google Cloud. Create a new JSON key for the service account and run {SETUP_COMMAND} again.",
                code="google_key_file",
                detail=info,
            )
        if reason == "invalid_grant" and ("short-lived" in lowered or "iat" in lowered or "exp" in lowered or "expired" in lowered):
            return CalendarError(
                "Google rejected the sign-in because the clock of this Mac is wrong.",
                hint="Open System Settings > General > Date & Time, switch on 'Set time and date automatically', then run the command again.",
                code="clock",
                detail=info,
            )
        if reason in ("invalid_client", "deleted_client", "disabled_client") or (reason == "invalid_grant" and "account not found" in lowered):
            return CalendarError(
                "Google does not recognise the service account (it was deleted or disabled).",
                hint=f"Create the service account and its key again as described in {SETUP_GUIDE}, then run {SETUP_COMMAND}.",
                code="google_key_file",
                detail=info,
            )
        if reason == "admin_policy_enforced":
            return CalendarError(
                "A Google Workspace administrator setting blocks this access.",
                hint="In admin.google.com > Security > Access and data control > API controls, allow access for this app (Manage App Access), then run the command again.",
                code="google_admin_policy",
                detail=info,
            )
        return CalendarError(
            f"Google refused the service-account sign-in ({reason or response.status_code}): {message or 'no explanation given'}.",
            hint=f"Run {SETUP_COMMAND} again; if the message stays, send it to whoever set up the Google Cloud project.",
            code="google_auth",
            detail=info,
        )


class OAuthUserAuth(GoogleAuth):
    """A one-time browser sign-in as the Horus mailbox user; the refresh token is in the sign-in file."""

    mode = "oauth"

    def __init__(self, token_file: Path, http: Http, clock: Callable[[], float] = time.time) -> None:
        self.token_file = Path(token_file).expanduser()
        self.http = http
        self.clock = clock
        self._data: Optional[dict] = None
        self._access: Optional[tuple[str, float]] = None
        self._granted: Optional[set[str]] = None

    def data(self) -> dict:
        if self._data is None:
            self._data = read_oauth_token_file(self.token_file)
        return self._data

    @property
    def account(self) -> Optional[str]:  # type: ignore[override]
        """The Google account that signed in (recorded at sign-in)."""
        return self.data().get("account")

    @property
    def granted(self) -> set[str]:
        """The permissions Google says this sign-in carries (known for certain after the first refresh)."""
        if self._granted is not None:
            return self._granted
        return set(self.data().get("scopes") or [])

    def invalidate(self) -> None:
        self._access = None

    def scope_hint(self, scope: str) -> str:
        return (
            f"The Google sign-in does not include this permission: {scope} ({SCOPE_PURPOSE.get(scope, 'needed by Horus')}). "
            f"Run {SETUP_COMMAND}, type again at the sign-in question, sign in as the Horus mailbox user and tick every box on Google's page (or 'Select all')."
        )

    def resign_hint(self) -> str:
        return f"Run {SETUP_COMMAND}, type again at the sign-in question and sign in as the Horus mailbox user."

    def _refresh(self) -> None:
        data = self.data()
        response = self.http.send(
            "POST", _safe_token_url(data.get("token_uri")), service="Google", repeatable=True,
            data={"grant_type": "refresh_token", "client_id": data["client_id"], "client_secret": data.get("client_secret") or "", "refresh_token": data["refresh_token"]},
        )
        if response.status_code != 200:
            raise self._refresh_error(response)
        body = response.json()
        token = body.get("access_token")
        if not token:
            raise CalendarError("Google answered the sign-in refresh without an access token.", hint="Run the same command again in a minute.", code="google_auth")
        self._access = (token, self.clock() + float(body.get("expires_in") or 3600))
        if body.get("scope"):
            self._granted = set(str(body["scope"]).split())
        rotated = body.get("refresh_token")
        if rotated and rotated != data["refresh_token"]:
            data["refresh_token"] = rotated
            try:
                write_private_text(self.token_file, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
            except OSError:
                pass  # the new token still works for this run; the next run reports the problem if the old one is refused

    def _refresh_error(self, response: httpx.Response) -> CalendarError:
        info = error_info(response)
        reason, message = info["reason"], info["message"]
        if reason == "invalid_grant":
            return CalendarError(
                "The saved Google sign-in is no longer valid. Google cancels a sign-in when access is removed from the account, "
                "when it has not been used for six months, or when the account's security settings change.",
                hint=self.resign_hint(),
                code="google_signin_expired",
                detail=info,
            )
        if reason in ("invalid_client", "deleted_client", "unauthorized_client", "disabled_client"):
            return CalendarError(
                "Google no longer recognises the OAuth client that was used for the sign-in (it was deleted, or its secret was replaced; "
                "Google also deletes clients that were not used for six months).",
                hint=f"In the Google Cloud console open Google Auth platform > Clients, create a Desktop app client again (or restore the deleted one), download its file and run {SETUP_COMMAND}.",
                code="google_client",
                detail=info,
            )
        if reason in ("admin_policy_enforced", "org_internal"):
            return CalendarError(
                "A Google Workspace administrator setting blocks this access.",
                hint="In admin.google.com > Security > Access and data control > API controls, allow access for this app (Manage App Access), then run the command again.",
                code="google_admin_policy",
                detail=info,
            )
        return CalendarError(
            f"Google refused to renew the sign-in ({reason or response.status_code}): {message or 'no explanation given'}.",
            hint=self.resign_hint(),
            code="google_auth",
            detail=info,
        )

    def token(self, scopes: Iterable[str]) -> str:
        wanted = set(scopes)
        if self._access is None or self.clock() >= self._access[1] - 60:
            self._refresh()
        missing = sorted(wanted - self.granted) if self.granted else []
        if missing:
            raise CalendarError(
                "The Google sign-in is missing a permission Horus needs for this step.",
                hint=self.scope_hint(missing[0]),
                code="google_scope_missing",
                detail={"missing_scopes": missing},
            )
        assert self._access is not None
        return self._access[0]


def read_json_file(path: Path, what: str) -> dict:
    path = Path(path).expanduser()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise NotConfigured(f"The {what} was not found at {path}.", hint=f"Run {SETUP_COMMAND}.") from exc
    except PermissionError as exc:
        raise CalendarError(f"The {what} at {path} cannot be read (permission denied).", hint=f"Run {SETUP_COMMAND} again; it puts the file in place with the right permissions.", code="file") from exc
    except (ValueError, UnicodeDecodeError) as exc:
        raise CalendarError(f"The {what} at {path} is not a valid JSON file.", hint=f"Download the file again from Google and run {SETUP_COMMAND}.", code="file") from exc
    if not isinstance(data, dict):
        raise CalendarError(f"The {what} at {path} does not have the expected content.", hint=f"Download the file again from Google and run {SETUP_COMMAND}.", code="file")
    return data


def read_service_account_file(path: Path) -> dict:
    data = read_json_file(path, "service-account key file")
    if "installed" in data or "web" in data:
        raise CalendarError(
            f"The file at {path} is an OAuth client file, not a service-account key.",
            hint=f"Run {SETUP_COMMAND} and choose 'Sign in with Google' for this file, or download a JSON key from the service account's Keys tab.",
            code="google_key_file",
        )
    lacking = [name for name in ("client_email", "private_key") if not data.get(name)]
    if data.get("type") != "service_account" or lacking:
        raise CalendarError(
            f"The file at {path} is not a service-account key" + (f" (it has no {' or '.join(lacking)})." if lacking else "."),
            hint=f"In the Google Cloud console open IAM & Admin > Service Accounts > the account > Keys > Add key > Create new key > JSON, then run {SETUP_COMMAND} with the downloaded file.",
            code="google_key_file",
        )
    return data


def read_oauth_client_file(path: Path) -> dict:
    """The file Google offers when a 'Desktop app' OAuth client is created: {"installed": {...}}."""
    data = read_json_file(path, "Google OAuth client file")
    if data.get("type") == "service_account":
        raise CalendarError(
            f"The file at {path} is a service-account key, not an OAuth client file.",
            hint=f"Run {SETUP_COMMAND} and choose the service-account way for this file, or download the client file from Google Auth platform > Clients.",
            code="google_client",
        )
    if "web" in data and "installed" not in data:
        raise CalendarError(
            f"The OAuth client in {path} is of the type 'Web application'. Horus needs the type 'Desktop app'.",
            hint=f"In the Google Cloud console open Google Auth platform > Clients > Create client, choose Application type 'Desktop app', download its JSON file and run {SETUP_COMMAND} with it.",
            code="google_client",
        )
    client = data.get("installed")
    if not isinstance(client, dict) or not client.get("client_id") or not client.get("client_secret"):
        raise CalendarError(
            f"The file at {path} is not the client file of a 'Desktop app' OAuth client (the client ID or the client secret is missing).",
            hint=f"Google shows the secret only when the client is created. Create a new 'Desktop app' client in Google Auth platform > Clients, press 'Download JSON' in the window that appears, and run {SETUP_COMMAND} with that file.",
            code="google_client",
        )
    return client


def read_oauth_token_file(path: Path) -> dict:
    data = read_json_file(path, "Google sign-in file")
    lacking = [name for name in ("client_id", "refresh_token") if not data.get(name)]
    if lacking:
        raise CalendarError(
            f"The Google sign-in file at {path} is incomplete (no {' or '.join(lacking)}).",
            hint=f"Run {SETUP_COMMAND}, type again at the sign-in question and sign in as the Horus mailbox user.",
            code="google_signin_expired",
        )
    return data


def build_google_auth(settings: CalendarSettings, http: Http, clock: Callable[[], float] = time.time) -> GoogleAuth:
    """The sign-in file wins; else the service-account key; else a plain-language `NotConfigured`."""
    mode = settings.google_mode()
    if mode == "oauth":
        return OAuthUserAuth(settings.google_oauth_token_file, http, clock=clock)
    missing = settings.google_missing()
    if missing:
        raise NotConfigured(missing[0])
    assert settings.google_user is not None
    return ServiceAccountAuth(settings.google_sa_file, settings.google_user, http, clock=clock)


# =============================================================================================
# turning Google's answers into words
# =============================================================================================
def explain(response: httpx.Response, *, doing: str, api: str, scope: str, auth: GoogleAuth) -> CalendarError:
    """A plain-language error for a failed Calendar or Meet call. `doing` completes "… while <doing>"."""
    info = error_info(response)
    reason, message, status = info["reason"], info["message"], response.status_code
    lowered = message.lower()
    enable_url = ENABLE_MEET_API_URL if api.startswith("Google Meet") else ENABLE_CALENDAR_API_URL
    if status == 401:
        return CalendarError(f"Google did not accept the sign-in while {doing}.", hint=auth.resign_hint(), code="google_auth", detail=info)
    if status == 403 and (reason in ("accessNotConfigured", "SERVICE_DISABLED") or "has not been used in project" in lowered or "it is disabled" in lowered):
        return CalendarError(
            f"The {api} is switched off in the Google Cloud project, so Google refused while {doing}.",
            hint=f"Open {enable_url} signed in as the owner of the Google Cloud project, choose the project, press Enable, wait a minute and run the command again.",
            code="google_api_disabled",
            detail=info,
        )
    if status == 403 and (reason in ("insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT") or "insufficient authentication scopes" in lowered or "insufficient permission" in lowered):
        return CalendarError(f"Google refused while {doing}: a permission is missing.", hint=auth.scope_hint(scope), code="google_scope_missing", detail=info)
    if status == 403 and reason == "forbiddenForServiceAccounts":
        return CalendarError(
            f"Google refused while {doing}: a service account may invite guests only when it acts as a real user.",
            hint=f"Set up domain-wide delegation for the service account ({DELEGATION_PATH}) and set HORUS_GOOGLE_USER to the Horus mailbox, or use the Google sign-in instead: run {SETUP_COMMAND}.",
            code="google_delegation",
            detail=info,
        )
    if status == 429 or (status == 403 and reason in RATE_LIMIT_REASONS):
        return CalendarError(f"Google is limiting how fast Horus may work, and kept refusing while {doing}.", hint="Wait five minutes and run the same command again.", code="google_rate_limit", detail=info)
    if status == 403 and (reason == "quotaExceeded" or "usage limits exceeded" in lowered):
        return CalendarError(
            f"Google's limit for this account has been reached (too many events or invitations to outside guests in a short time), so it refused while {doing}.",
            hint="Wait a few hours (the limit clears within a day) and run the same command again.",
            code="google_quota",
            detail=info,
        )
    if status == 403:
        return CalendarError(f"Google refused while {doing}: {message or 'permission denied'}.", hint=f"Run {SETUP_COMMAND.replace('configure-calendar', 'check')} to see what is missing.", code="google_forbidden", detail=info)
    if status == 404:
        return CalendarError(f"Google could not find what was asked for while {doing}.", hint="It may have been deleted by hand in Google Calendar. Run the status command to see what Horus knows.", code="google_not_found", detail=info)
    if status >= 500:
        return CalendarError(f"Google had a temporary problem while {doing} (error {status}).", hint="Run the same command again in a few minutes.", code="google_unavailable", detail=info)
    return CalendarError(f"Google rejected the request while {doing} (error {status}): {message or 'no explanation given'}.", code="google_error", detail=info)


class EventExists(CalendarError):
    """An event with this identifier is already on the calendar (a repeated create)."""

    def __init__(self, event_id: str) -> None:
        super().__init__(f"The calendar already has an event with the identifier {event_id}.", code="google_duplicate")
        self.event_id = event_id


# =============================================================================================
# Calendar API v3
# =============================================================================================
class GoogleCalendar:
    def __init__(self, auth: GoogleAuth, http: Http, calendar_id: str = "primary") -> None:
        self.auth = auth
        self.http = http
        self.calendar_id = calendar_id

    def _call(self, method: str, path: str, *, scope: str, doing: str, params: Optional[dict] = None, body: Any = None, repeatable: Optional[bool] = None, accept: tuple[int, ...] = ()) -> httpx.Response:
        url = CALENDAR_API + path
        response: Optional[httpx.Response] = None
        for attempt in (1, 2):
            token = self.auth.token([scope])
            response = self.http.send(method, url, service="Google Calendar", headers={"Authorization": f"Bearer {token}"}, params=params, json=body, repeatable=repeatable, retry_if=is_rate_limited)
            if response.status_code == 401 and attempt == 1:
                self.auth.invalidate()  # an expired or withdrawn token: ask for a fresh one, once
                continue
            break
        assert response is not None
        if response.status_code < 300 or response.status_code in accept:
            return response
        raise explain(response, doing=doing, api="Google Calendar API", scope=scope, auth=self.auth)

    def _events_path(self, event_id: Optional[str] = None) -> str:
        base = f"/calendars/{quote(self.calendar_id, safe='')}/events"
        return f"{base}/{quote(event_id, safe='')}" if event_id else base

    def insert_event(self, body: dict, *, conference: bool = False, send_updates: str = "none") -> dict:
        """Create an event. With a client-chosen `id` in the body a repeat is harmless: Google answers 409."""
        params = {"sendUpdates": send_updates, "conferenceDataVersion": 1 if conference else 0}
        response = self._call("POST", self._events_path(), scope=SCOPE_EVENTS, doing="creating the calendar event", params=params, body=body, repeatable=bool(body.get("id")), accept=(409,))
        if response.status_code == 409:
            raise EventExists(str(body.get("id") or ""))
        return response.json()

    def get_event(self, event_id: str) -> Optional[dict]:
        response = self._call("GET", self._events_path(event_id), scope=SCOPE_EVENTS, doing="reading the calendar event", accept=(404,))
        return None if response.status_code == 404 else response.json()

    def patch_event(self, event_id: str, body: dict, *, send_updates: str = "all") -> dict:
        params = {"sendUpdates": send_updates, "conferenceDataVersion": 1}
        return self._call("PATCH", self._events_path(event_id), scope=SCOPE_EVENTS, doing="updating the calendar event", params=params, body=body).json()

    def delete_event(self, event_id: str, *, send_updates: str = "all") -> bool:
        """True when the event was deleted now; False when it was already gone."""
        response = self._call("DELETE", self._events_path(event_id), scope=SCOPE_EVENTS, doing="cancelling the calendar event", params={"sendUpdates": send_updates}, accept=(404, 410))
        return response.status_code < 300

    def list_events(self, time_min: datetime, time_max: datetime, *, max_results: int = 250) -> list[dict]:
        params: dict[str, Any] = {"timeMin": utc_stamp(time_min), "timeMax": utc_stamp(time_max), "singleEvents": "true", "orderBy": "startTime", "maxResults": max_results}
        events: list[dict] = []
        for _ in range(10):
            body = self._call("GET", self._events_path(), scope=SCOPE_EVENTS, doing="reading the Horus calendar", params=params).json()
            events.extend(body.get("items") or [])
            if not body.get("nextPageToken"):
                break
            params = {**params, "pageToken": body["nextPageToken"]}
        return events

    def freebusy(self, time_min: datetime, time_max: datetime, *, calendar: Optional[str] = None) -> list[tuple[datetime, datetime]]:
        """Busy periods of the Horus calendar between two moments."""
        target = calendar or self.auth.account or "primary"
        payload = {"timeMin": utc_stamp(time_min), "timeMax": utc_stamp(time_max), "timeZone": "UTC", "items": [{"id": target}]}
        body = self._call("POST", "/freeBusy", scope=SCOPE_FREEBUSY, doing="reading when the Horus calendar is busy", body=payload, repeatable=True).json()
        calendars = body.get("calendars") or {}
        entry = calendars.get(target) or (next(iter(calendars.values())) if len(calendars) == 1 else {})
        problems = entry.get("errors") or []
        if problems:
            reason = str(problems[0].get("reason") or "unknown")
            raise CalendarError(
                f"Google could not read the calendar of {target} ({reason}).",
                hint="Check that HORUS_GOOGLE_USER is the address of the Horus mailbox and that Google Calendar is switched on for that user.",
                code="google_calendar_unreadable",
                detail={"reason": reason},
            )
        return [(parse_stamp(item["start"]), parse_stamp(item["end"])) for item in entry.get("busy") or []]

    def busy(self, time_min: datetime, time_max: datetime) -> tuple[list[tuple[datetime, datetime]], Optional[str]]:
        """Busy periods, with a note when the free/busy permission was missing and the event list was used instead."""
        try:
            return self.freebusy(time_min, time_max), None
        except CalendarError as exc:
            if exc.code not in ("google_scope_missing", "google_delegation"):
                raise
        periods = []
        for event in self.list_events(time_min, time_max):
            if event.get("status") == "cancelled" or event.get("transparency") == "transparent":
                continue
            start, end = (event.get("start") or {}).get("dateTime"), (event.get("end") or {}).get("dateTime")
            if start and end:
                periods.append((parse_stamp(start), parse_stamp(end)))
        return periods, "The free/busy permission is missing, so the list of events was read instead (same result, one more permission to add when convenient)."


def conference_state(event: dict) -> tuple[str, Optional[str], Optional[str]]:
    """("success" | "pending" | "failure" | "none", join link, meeting code) for a calendar event."""
    data = event.get("conferenceData") or {}
    link = next((p.get("uri") for p in data.get("entryPoints") or [] if p.get("entryPointType") == "video" and p.get("uri")), None) or event.get("hangoutLink")
    if link:
        return "success", link, data.get("conferenceId") or link.rstrip("/").rsplit("/", 1)[-1]
    status = (((data.get("createRequest") or {}).get("status")) or {}).get("statusCode")
    if status in ("pending", "failure"):
        return status, None, None
    return ("pending" if data.get("createRequest") else "none"), None, None


# =============================================================================================
# Meet REST API v2
# =============================================================================================
class GoogleMeet:
    """What the Meet API really offers for a room that Google Calendar created:

    * `spaces.get` by meeting code and `spaces.patch` of `config.accessType` work with the permission
      `meetings.space.settings`. OPEN lets anyone with the link in without knocking; TRUSTED lets in the
      organisation's users and the invited guests; RESTRICTED lets in only the invited guests.
    * `spaces.members.create` (co-host) is documented only with the permission `meetings.space.created`, which
      covers rooms created by the app itself. For a Calendar-created room Google may refuse; Horus tries only
      when a notetaker account is configured, and reports the answer.
    * There is no API field for "Host must join before anyone else". That switch lives in the Workspace
      admin console (Meet safety settings) and is off by default."""

    def __init__(self, auth: GoogleAuth, http: Http) -> None:
        self.auth = auth
        self.http = http

    def _call(self, method: str, path: str, *, scope: str, doing: str, params: Optional[dict] = None, body: Any = None, repeatable: Optional[bool] = None) -> httpx.Response:
        url = MEET_API + path
        response: Optional[httpx.Response] = None
        for attempt in (1, 2):
            token = self.auth.token([scope])
            response = self.http.send(method, url, service="Google Meet", headers={"Authorization": f"Bearer {token}"}, params=params, json=body, repeatable=repeatable, retry_if=is_rate_limited)
            if response.status_code == 401 and attempt == 1:
                self.auth.invalidate()
                continue
            break
        assert response is not None
        if response.status_code < 300:
            return response
        raise explain(response, doing=doing, api="Google Meet REST API", scope=scope, auth=self.auth)

    def get_space(self, meeting_code: str) -> dict:
        return self._call("GET", f"/spaces/{quote(meeting_code, safe='')}", scope=SCOPE_MEET_SETTINGS, doing="reading the Meet room").json()

    def set_access_type(self, space_name: str, access_type: str) -> dict:
        return self._call("PATCH", f"/{space_name}", scope=SCOPE_MEET_SETTINGS, doing="opening the Meet room for guests", params={"updateMask": "config.accessType"}, body={"config": {"accessType": access_type}}).json()

    def add_cohost(self, space_name: str, email: str) -> dict:
        return self._call("POST", f"/{space_name}/members", scope=SCOPE_MEET_CREATED, doing="adding the notetaker as a co-host", body={"email": email, "role": "COHOST"}, repeatable=False).json()

    def configure(self, meeting_code: str, *, access_type: str = "OPEN", bot_account: Optional[str] = None) -> dict:
        """Best effort: the meeting link works even if this fails, so problems come back as warnings, never as errors."""
        result: dict[str, Any] = {"space": None, "access_type": None, "changed": False, "bot_member": None, "warnings": []}
        waiting = "Guests may have to ask to join and wait until someone lets them in."
        try:
            space = self.get_space(meeting_code)
            result["space"] = space.get("name")
            current = (space.get("config") or {}).get("accessType")
            result["access_type"] = current
            if current != access_type and space.get("name"):
                updated = self.set_access_type(space["name"], access_type)
                result["access_type"] = (updated.get("config") or {}).get("accessType") or access_type
                result["changed"] = True
        except CalendarError as exc:
            result["warnings"].append(f"The meeting link works, but Horus could not set the room to '{access_type}': {exc.message} {waiting}" + (f" What to do: {exc.hint}" if exc.hint else ""))
            return result
        if bot_account and result["space"]:
            try:
                member = self.add_cohost(result["space"], bot_account)
                result["bot_member"] = {"email": bot_account, "role": member.get("role") or "COHOST", "name": member.get("name")}
            except CalendarError as exc:
                note = (
                    f"Google did not let Horus add {bot_account} as a co-host of this room ({exc.code}). The Meet API documents co-hosts only for rooms the app "
                    "creates itself, not for rooms created through Google Calendar."
                )
                if result["access_type"] == "OPEN":
                    note += " The room is open, so the notetaker still enters without waiting."
                result["warnings"].append(note)
        return result
