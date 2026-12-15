"""Shared fakes for the horus_calendar tests: a pretend Google and Zoom behind `httpx.MockTransport`, a pretend
mail server, a throwaway RSA key, and a guard that makes any real network, SMTP or browser use fail loudly.

No test in the test_calendar*.py files reaches the network or reads real credentials."""

from __future__ import annotations

import base64
import json
import smtplib
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from horus_calendar import config as cal_config
from horus_calendar import ics as cal_ics
from horus_calendar import net as cal_net
from horus_calendar.config import CalendarSettings
from horus_calendar.net import Http
from horus_state import send as horus_send
from horus_state.service import Service

TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USER = "horus@example.org"
SA_EMAIL = "horus-scheduler@example-project.iam.gserviceaccount.com"
SA_CLIENT_ID = "100000000000000000001"
EVENTS = "https://www.googleapis.com/auth/calendar.events"
FREEBUSY = "https://www.googleapis.com/auth/calendar.freebusy"
MEET_SETTINGS = "https://www.googleapis.com/auth/meetings.space.settings"
MEET_CREATED = "https://www.googleapis.com/auth/meetings.space.created"
ALL_SCOPES = {EVENTS, FREEBUSY, MEET_SETTINGS}
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)  # a Sunday


class Clock:
    def __init__(self, start: datetime = NOW) -> None:
        self.t = start.timestamp()

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


@pytest.fixture(scope="session")
def rsa_key():
    """A throwaway key made for this test run; it never touches disk outside pytest's temporary folder."""
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    public = private.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return {"private": pem, "public": public}


class FakeMail:
    """Stands in for horus_mail.client.MailSettings."""

    def __init__(self, user: str = "horus@example.org", app_password: str = "test-app-password", from_address=None, from_name: str = "Horus") -> None:
        self.user, self.app_password, self.from_address, self.from_name = user, app_password, from_address, from_name
        self.smtp_host, self.smtp_port = "smtp.test.invalid", 465

    def missing(self) -> list[str]:
        return [name for name, value in (("HORUS_MAIL_USER", self.user), ("HORUS_MAIL_APP_PASSWORD", self.app_password)) if not value]


class FakeSmtp:
    """Records what would have been sent. `outbox` holds (sender, recipients, message)."""

    def __init__(self) -> None:
        self.outbox: list[tuple[str, list[str], object]] = []
        self.logins: list[str] = []
        self.refuse: dict[str, tuple[int, bytes]] = {}
        self.fail_with: Exception | None = None

    def __call__(self, host, port, timeout=None):
        self.host, self.port = host, port
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def login(self, user, password):
        if self.fail_with:
            raise self.fail_with
        self.logins.append(user)

    def send_message(self, msg, from_addr=None, to_addrs=None):
        self.outbox.append((from_addr, list(to_addrs or []), msg))
        return {a: self.refuse[a] for a in (to_addrs or []) if a in self.refuse}


class World:
    """A pretend Google (token endpoint, Calendar v3, Meet v2) and Zoom. Every request is recorded in `calls`."""

    def __init__(self, public_key: str | None = None) -> None:
        self.public_key = public_key
        self.calls: list[dict] = []
        self.sleeps: list[float] = []
        # Google sign-in
        self.assertions: list[dict] = []
        self.delegated = set(ALL_SCOPES)
        self.known_users = {GOOGLE_USER}
        self.valid_tokens: set[str] = set()
        self.token_counter = 0
        self.refresh_token = "refresh-token-1"
        self.oauth_granted = set(ALL_SCOPES) | {"openid", "https://www.googleapis.com/auth/userinfo.email"}
        self.oauth_error: tuple[int, dict] | None = None
        self.exchange_account = GOOGLE_USER
        # Calendar
        self.events: dict[str, dict] = {}
        self.pending_reads = 0  # how many reads still show the Meet link as pending
        self.conference_fails = 0  # how many conference requests fail before one works
        self.busy: list[tuple[datetime, datetime]] = []
        self.responses: list[tuple[str, str, httpx.Response]] = []  # (method, url fragment, response) served once, first match first
        self.notifications: list[dict] = []
        self.meet_counter = 0
        # Meet
        self.spaces: dict[str, dict] = {}
        self.member_status = 403
        # Zoom
        self.zoom_scopes = "meeting:write:meeting:admin meeting:update:meeting:admin meeting:delete:meeting:admin meeting:read:meeting:admin user:read:user:admin"
        self.zoom_tokens: set[str] = set()
        self.zoom_meetings: dict[str, dict] = {}
        self.zoom_users = {"host@example.org": {"id": "u1", "email": "host@example.org", "type": 2}}
        self.zoom_locked_waiting_room = False
        self.zoom_reject_passcode = False
        self.zoom_counter = 81234567890

    # ---- plumbing --------------------------------------------------------------------------
    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)

    def http(self) -> Http:
        return Http(httpx.Client(transport=httpx.MockTransport(self.handler)), sleep=self.sleep)

    def once(self, method: str, fragment: str, status: int, body: dict | None = None, headers: dict | None = None) -> None:
        """Serve this answer once for the next request whose method and URL match."""
        self.responses.append((method, fragment, httpx.Response(status, json=body if body is not None else {}, headers=headers or {})))

    def named(self, method: str, fragment: str) -> list[dict]:
        return [c for c in self.calls if c["method"] == method and fragment in c["url"]]

    @staticmethod
    def google_error(status: int, reason: str, message: str) -> dict:
        return {"error": {"code": status, "message": message, "errors": [{"domain": "global", "reason": reason, "message": message}]}}

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        body: dict | None = None
        form: dict | None = None
        if request.content:
            if "json" in request.headers.get("content-type", ""):
                body = json.loads(request.content)
            else:
                form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        params = dict(request.url.params)
        self.calls.append({"method": request.method, "url": url, "path": request.url.path, "params": params, "json": body, "form": form, "auth": request.headers.get("authorization", "")})
        for index, (method, fragment, response) in enumerate(self.responses):
            if method == request.method and fragment in url:
                del self.responses[index]
                return response
        host, path = request.url.host, request.url.path
        if url.startswith(TOKEN_URL):
            return self._google_token(form or {})
        if host == "www.googleapis.com" and path.startswith("/calendar/v3"):
            return self._calendar(request, path[len("/calendar/v3"):], params, body)
        if host == "meet.googleapis.com":
            return self._meet(request, path, params, body)
        if host == "zoom.us" and path == "/oauth/token":
            return self._zoom_token(request, form or {})
        if host == "api.zoom.us":
            return self._zoom(request, path, params, body)
        raise AssertionError(f"unexpected request in a test: {request.method} {url}")

    # ---- Google token endpoint ---------------------------------------------------------------
    def _issue(self) -> str:
        self.token_counter += 1
        token = f"access-{self.token_counter}"
        self.valid_tokens.add(token)
        return token

    def revoke_access_tokens(self) -> None:
        self.valid_tokens.clear()

    def _google_token(self, form: dict) -> httpx.Response:
        grant = form.get("grant_type")
        if grant == "urn:ietf:params:oauth:grant-type:jwt-bearer":
            claims = jwt.decode(form["assertion"], self.public_key, algorithms=["RS256"], audience=TOKEN_URL, options={"verify_exp": False, "verify_iat": False})
            header = jwt.get_unverified_header(form["assertion"])
            self.assertions.append({"claims": claims, "header": header})
            if claims["sub"] not in self.known_users:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Invalid email or User ID"})
            if not set(claims["scope"].split()) <= self.delegated:
                return httpx.Response(401, json={"error": "unauthorized_client", "error_description": "Client is unauthorized to retrieve access tokens using this method, or client not authorized for any of the scopes requested."})
            return httpx.Response(200, json={"access_token": self._issue(), "expires_in": 3599, "token_type": "Bearer"})
        if grant == "refresh_token":
            if self.oauth_error:
                return httpx.Response(self.oauth_error[0], json=self.oauth_error[1])
            if form.get("refresh_token") != self.refresh_token:
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Token has been expired or revoked."})
            return httpx.Response(200, json={"access_token": self._issue(), "expires_in": 3599, "scope": " ".join(sorted(self.oauth_granted)), "token_type": "Bearer"})
        if grant == "authorization_code":
            if form.get("code") != "good-code" or not form.get("code_verifier"):
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Bad Request"})
            payload = base64.urlsafe_b64encode(json.dumps({"email": self.exchange_account, "hd": self.exchange_account.split("@")[1], "email_verified": True}).encode()).decode().rstrip("=")
            return httpx.Response(200, json={
                "access_token": self._issue(), "expires_in": 3599, "refresh_token": self.refresh_token, "scope": " ".join(sorted(self.oauth_granted)),
                "token_type": "Bearer", "id_token": f"eyJhbGciOiJub25lIn0.{payload}.sig",
            })
        return httpx.Response(400, json={"error": "unsupported_grant_type"})

    def _authorised(self, request: httpx.Request) -> bool:
        return request.headers.get("authorization", "").removeprefix("Bearer ") in self.valid_tokens

    # ---- Calendar ------------------------------------------------------------------------------
    def _with_conference(self, event: dict, request_id: str) -> None:
        if self.conference_fails > 0:
            self.conference_fails -= 1
            event["conferenceData"] = {"createRequest": {"requestId": request_id, "conferenceSolutionKey": {"type": "hangoutsMeet"}, "status": {"statusCode": "failure"}}}
        elif self.pending_reads > 0:
            event["conferenceData"] = {"createRequest": {"requestId": request_id, "conferenceSolutionKey": {"type": "hangoutsMeet"}, "status": {"statusCode": "pending"}}}
        else:
            self._conference_ready(event, request_id)

    def _conference_ready(self, event: dict, request_id: str) -> None:
        self.meet_counter += 1
        code = f"abc-defg-hi{'jklmnopqrs'[self.meet_counter % 10]}"
        link = f"https://meet.google.com/{code}"
        event["hangoutLink"] = link
        event["conferenceData"] = {
            "createRequest": {"requestId": request_id, "conferenceSolutionKey": {"type": "hangoutsMeet"}, "status": {"statusCode": "success"}},
            "entryPoints": [{"entryPointType": "video", "uri": link, "label": link.removeprefix("https://")}],
            "conferenceSolution": {"key": {"type": "hangoutsMeet"}, "name": "Google Meet"},
            "conferenceId": code,
        }
        self.spaces.setdefault(code, {"name": f"spaces/space{self.meet_counter}", "meetingUri": link, "meetingCode": code, "config": {"accessType": "TRUSTED", "entryPointAccess": "ALL"}})

    def _calendar(self, request: httpx.Request, path: str, params: dict, body: dict | None) -> httpx.Response:
        if not self._authorised(request):
            return httpx.Response(401, json=self.google_error(401, "authError", "Invalid Credentials"))
        if path == "/freeBusy" and request.method == "POST":
            target = body["items"][0]["id"]
            return httpx.Response(200, json={"kind": "calendar#freeBusy", "calendars": {target: {"busy": [{"start": s.strftime("%Y-%m-%dT%H:%M:%SZ"), "end": e.strftime("%Y-%m-%dT%H:%M:%SZ")} for s, e in self.busy]}}})
        prefix = "/calendars/primary/events"
        assert path.startswith(prefix), path
        event_id = path[len(prefix):].lstrip("/")
        if request.method == "POST" and not event_id:
            new_id = body.get("id") or f"auto{len(self.events) + 1}"
            if new_id in self.events:
                return httpx.Response(409, json=self.google_error(409, "duplicate", "The requested identifier already exists."))
            event = {k: v for k, v in body.items() if k != "conferenceData"}
            event.update({"id": new_id, "status": "confirmed", "htmlLink": f"https://www.google.com/calendar/event?eid={new_id}", "iCalUID": f"{new_id}@google.com", "sequence": 0})
            request_id = ((body.get("conferenceData") or {}).get("createRequest") or {}).get("requestId")
            if request_id and params.get("conferenceDataVersion") == "1":
                self._with_conference(event, request_id)
            self.events[new_id] = event
            self._notify("invite", event, params)
            return httpx.Response(200, json=event)
        if request.method == "GET" and not event_id:
            return httpx.Response(200, json={"items": [e for e in self.events.values() if e.get("status") != "cancelled"]})
        event = self.events.get(event_id)
        if event is None:
            return httpx.Response(404, json=self.google_error(404, "notFound", "Not Found"))
        if request.method == "GET":
            create = (event.get("conferenceData") or {}).get("createRequest") or {}
            if (create.get("status") or {}).get("statusCode") == "pending":
                self.pending_reads -= 1
                if self.pending_reads <= 0:
                    self._conference_ready(event, create.get("requestId"))
            return httpx.Response(200, json=event)
        if request.method == "PATCH":
            if event.get("status") == "cancelled":
                return httpx.Response(404, json=self.google_error(404, "notFound", "Not Found"))
            incoming = dict(body or {})
            conference = incoming.pop("conferenceData", None)
            if incoming.get("attendees") is not None or "start" in incoming:
                event["sequence"] = event.get("sequence", 0) + (1 if "start" in incoming else 0)
            event.update(incoming)
            if conference and conference.get("createRequest"):
                self._with_conference(event, conference["createRequest"]["requestId"])
            self._notify("update", event, params)
            return httpx.Response(200, json=event)
        if request.method == "DELETE":
            if event.get("status") == "cancelled":
                return httpx.Response(410, json=self.google_error(410, "deleted", "Resource has been deleted"))
            event["status"] = "cancelled"
            self._notify("cancel", event, params)
            return httpx.Response(204)
        raise AssertionError(f"unexpected calendar request {request.method} {path}")

    def _notify(self, kind: str, event: dict, params: dict) -> None:
        """What Google would email: with sendUpdates=all every guest of the event hears of it."""
        if params.get("sendUpdates") == "all" and event.get("attendees"):
            self.notifications.append({"kind": kind, "to": [a["email"] for a in event["attendees"]], "event": event["id"], "description": event.get("description"), "summary": event.get("summary")})

    def answer(self, event_id: str, email: str, response: str) -> None:
        for attendee in self.events[event_id]["attendees"]:
            if attendee["email"] == email:
                attendee["responseStatus"] = response

    # ---- Meet ----------------------------------------------------------------------------------
    def _meet(self, request: httpx.Request, path: str, params: dict, body: dict | None) -> httpx.Response:
        if not self._authorised(request):
            return httpx.Response(401, json={"error": {"code": 401, "message": "Request had invalid authentication credentials.", "status": "UNAUTHENTICATED"}})
        tail = path.removeprefix("/v2/")
        if request.method == "GET" and tail.startswith("spaces/"):
            space = self.spaces.get(tail.split("/", 1)[1]) or next((s for s in self.spaces.values() if s["name"] == tail), None)
            if not space:
                return httpx.Response(404, json={"error": {"code": 404, "message": "Requested entity was not found.", "status": "NOT_FOUND"}})
            return httpx.Response(200, json=space)
        if request.method == "PATCH":
            space = next((s for s in self.spaces.values() if s["name"] == tail), None)
            assert space is not None and params.get("updateMask") == "config.accessType", (tail, params)
            space["config"]["accessType"] = body["config"]["accessType"]
            return httpx.Response(200, json=space)
        if request.method == "POST" and tail.endswith("/members"):
            if self.member_status != 200:
                return httpx.Response(self.member_status, json={"error": {"code": self.member_status, "message": "The caller does not have permission", "status": "PERMISSION_DENIED"}})
            return httpx.Response(200, json={"name": tail + "/m1", "email": body["email"], "role": body["role"]})
        raise AssertionError(f"unexpected Meet request {request.method} {path}")

    # ---- Zoom ----------------------------------------------------------------------------------
    def _zoom_token(self, request: httpx.Request, form: dict) -> httpx.Response:
        expected = "Basic " + base64.b64encode(b"zoom-client-id:zoom-client-secret").decode()
        if request.headers.get("authorization") != expected or form.get("account_id") != "zoom-account":
            return httpx.Response(400, json={"reason": "Invalid client_id or client_secret", "error": "invalid_client"})
        assert form.get("grant_type") == "account_credentials"
        token = f"zoom-{len(self.zoom_tokens) + 1}"
        self.zoom_tokens.add(token)
        return httpx.Response(200, json={"access_token": token, "token_type": "bearer", "expires_in": 3599, "scope": self.zoom_scopes, "api_url": "https://api.zoom.us"})

    def _zoom(self, request: httpx.Request, path: str, params: dict, body: dict | None) -> httpx.Response:
        if request.headers.get("authorization", "").removeprefix("Bearer ") not in self.zoom_tokens:
            return httpx.Response(401, json={"code": 124, "message": "Invalid access token."})
        tail = path.removeprefix("/v2")
        if request.method == "POST" and tail.startswith("/users/") and tail.endswith("/meetings"):
            user = tail.split("/")[2]
            if user not in self.zoom_users:
                return httpx.Response(404, json={"code": 1001, "message": f"User does not exist: {user}."})
            if self.zoom_reject_passcode and body.get("password"):
                return httpx.Response(400, json={"code": 300, "message": "The passcode does not meet the minimum requirements set by your account admin."})
            self.zoom_counter += 1
            meeting_id = self.zoom_counter
            passcode = body.get("password") or "Zx9!kQ2p"
            settings = dict(body.get("settings") or {})
            if self.zoom_locked_waiting_room:
                settings["waiting_room"] = True
                settings["join_before_host"] = False
            meeting = {
                "id": meeting_id, "uuid": "uuid==", "host_id": "u1", "host_email": user, "topic": body.get("topic"), "type": 2, "start_time": body.get("start_time"), "duration": body.get("duration"),
                "timezone": body.get("timezone"), "password": passcode, "encrypted_password": "abcDEF123.1", "join_url": f"https://us06web.zoom.us/j/{meeting_id}?pwd=abcDEF123.1",
                "start_url": f"https://us06web.zoom.us/s/{meeting_id}?zak=HOST-ONLY-SECRET", "settings": settings,
            }
            self.zoom_meetings[str(meeting_id)] = meeting
            return httpx.Response(201, json=meeting)
        if tail.startswith("/meetings/"):
            meeting = self.zoom_meetings.get(tail.split("/")[2])
            if meeting is None:
                return httpx.Response(404, json={"code": 3001, "message": f"Meeting does not exist: {tail.split('/')[2]}."})
            if request.method == "GET":
                return httpx.Response(200, json=meeting)
            if request.method == "PATCH":
                meeting.update(body or {})
                return httpx.Response(204)
            if request.method == "DELETE":
                del self.zoom_meetings[tail.split("/")[2]]
                return httpx.Response(204)
        if request.method == "GET" and tail.startswith("/users/"):
            user = self.zoom_users.get(tail.split("/")[2])
            return httpx.Response(200, json=user) if user else httpx.Response(404, json={"code": 1001, "message": "User does not exist."})
        raise AssertionError(f"unexpected Zoom request {request.method} {path}")


@pytest.fixture
def world(rsa_key):
    return World(rsa_key["public"])


@pytest.fixture(autouse=True)
def no_outside_world(monkeypatch, tmp_path):
    """Nothing in these tests may touch the real network, a real mail server, the browser or real settings."""

    def forbidden(*args, **kwargs):
        raise AssertionError("a horus_calendar test tried to reach the outside world")

    monkeypatch.setattr(cal_net, "default_client", forbidden)
    monkeypatch.setattr(smtplib, "SMTP_SSL", forbidden)
    monkeypatch.setattr(smtplib, "SMTP", forbidden)  # ports other than 465 connect through smtplib.SMTP and STARTTLS
    monkeypatch.setattr(webbrowser, "open", forbidden)
    monkeypatch.setattr(cal_ics, "load_mail_settings", forbidden)
    monkeypatch.setattr(cal_config, "_find_env_file", lambda start=None: None)
    # The scheduler stamps what it sends with the test clock (NOW); the send safeguards count the last 24 hours, so they
    # must read the same clock, otherwise the daily caps miss today's invitations once the real date passes NOW.
    monkeypatch.setattr(horus_send, "utcnow", lambda: NOW)
    for name in cal_config.SETTING_NAMES + ("HORUS_WORKSPACE", "HORUS_MAIL_APP_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    private = tmp_path / "private"
    monkeypatch.setenv("HORUS_GOOGLE_SA_FILE", str(private / "google-service-account.json"))
    monkeypatch.setenv("HORUS_GOOGLE_OAUTH_CLIENT_FILE", str(private / "google-oauth-client.json"))
    monkeypatch.setenv("HORUS_GOOGLE_OAUTH_TOKEN_FILE", str(private / "google-oauth.json"))


def write_sa_file(folder: Path, rsa_key: dict) -> Path:
    path = folder / "google-service-account.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "type": "service_account", "project_id": "example-project", "private_key_id": "key-1", "private_key": rsa_key["private"], "client_email": SA_EMAIL, "client_id": SA_CLIENT_ID,
        "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": TOKEN_URL,
    }))
    path.chmod(0o600)
    return path


def write_oauth_token_file(folder: Path, refresh_token: str = "refresh-token-1", account: str = GOOGLE_USER) -> Path:
    path = folder / "google-oauth.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"type": "authorized_user", "client_id": "client-1.apps.googleusercontent.com", "client_secret": "client-secret-1", "refresh_token": refresh_token, "token_uri": TOKEN_URL, "scopes": sorted(ALL_SCOPES), "account": account}))
    path.chmod(0o600)
    return path


def write_oauth_client_file(folder: Path) -> Path:
    path = folder / "google-oauth-client.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"installed": {"client_id": "client-1.apps.googleusercontent.com", "project_id": "example-project", "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": TOKEN_URL, "client_secret": "client-secret-1", "redirect_uris": ["http://localhost"]}}))
    return path


def make_settings(tmp_path: Path, rsa_key: dict | None = None, *, google: str | None = "oauth", zoom: bool = False, operator: str | None = "operator@example.org", **overrides) -> CalendarSettings:
    """Settings that point only at files inside pytest's temporary folder."""
    private = tmp_path / "private"
    private.mkdir(exist_ok=True)
    if google == "oauth":
        write_oauth_token_file(private)
    elif google == "service_account":
        write_sa_file(private, rsa_key)
    values = dict(
        google_user=GOOGLE_USER,
        google_oauth_client_file=private / "google-oauth-client.json",
        google_oauth_token_file=private / "google-oauth.json",
        google_sa_file=private / "google-service-account.json",
        operator_email=operator,
        mail_user="horus@example.org",
    )
    if zoom:
        values.update(zoom_account_id="zoom-account", zoom_client_id="zoom-client-id", zoom_client_secret="zoom-client-secret", zoom_user="host@example.org")
    values.update(overrides)
    return CalendarSettings(**values)


def supervisor(svc: Service) -> Service:
    return Service(svc.store.workspace, actor="supervisor:sup", session_id="test")


@pytest.fixture
def svc(tmp_path):
    """An Arabic engagement with a client project manager and one stakeholder."""
    workspace = tmp_path / "engagement"
    workspace.mkdir()
    service = Service(workspace, actor="principal", session_id="test")
    service.init_engagement("TST-2026-001", "Test engagement", {"entity": "Ministry of Testing", "country": "EGY"}, supervisors=["sup"], language="ar")
    return service


def add_meeting(svc: Service, *, kind: str = "kickoff", title: str = "Kick-off with the ministry", emails=("pm@example.gov", "expert@example.gov"), extra_participants=(), **fields) -> dict:
    participants = []
    for index, email in enumerate(emails):
        person = svc.create("stakeholders", {"name": f"Guest {index + 1}", "category": "client_pm" if index == 0 else "regulator", "is_client": index == 0, "contact": {"email": email} if email else {}})
        participants.append({"stakeholder": person["id"], "role": "client" if index == 0 else "stakeholder"})
    participants.append({"name": "Horus", "role": "horus"})
    participants.extend(extra_participants)
    return svc.create("meetings", {"kind": kind, "title": title, "purpose": "Internal purpose that must never be sent to a guest", "participants": participants, **fields})


START = "2026-12-20 10:00"  # a Sunday, 10:00 in Cairo = 08:00 UTC
START_UTC = datetime(2026, 12, 20, 8, 0, tzinfo=timezone.utc)
