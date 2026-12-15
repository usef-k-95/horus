"""Google authorisation (service account and sign-in), the Calendar and Meet calls, and their failure messages.
Everything runs against the pretend Google in test_calendar_support.py: no network, no real credentials."""

from __future__ import annotations

import json
import stat
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from horus_calendar.errors import CalendarError, NotConfigured
from horus_calendar.google import (
    GoogleCalendar, GoogleMeet, OAuthUserAuth, ServiceAccountAuth, build_google_auth, conference_state, read_oauth_client_file, read_service_account_file,
)
from horus_calendar.net import Http
from test_calendar_support import (  # noqa: F401  (fixtures are used by name)
    ALL_SCOPES, EVENTS, FREEBUSY, GOOGLE_USER, MEET_CREATED, MEET_SETTINGS, NOW, SA_CLIENT_ID, SA_EMAIL, TOKEN_URL, Clock, World, make_settings, no_outside_world, rsa_key,
    world, write_oauth_client_file, write_oauth_token_file, write_sa_file,
)


def sa_auth(tmp_path, rsa_key, world, clock=None):
    return ServiceAccountAuth(write_sa_file(tmp_path / "private", rsa_key), GOOGLE_USER, world.http(), clock=clock or Clock())


def oauth_auth(tmp_path, world, clock=None):
    return OAuthUserAuth(write_oauth_token_file(tmp_path / "private"), world.http(), clock=clock or Clock())


# ---- service account: signed JWT, delegation, caching ----------------------------------------------
def test_service_account_token_is_a_signed_jwt_for_the_horus_user(tmp_path, rsa_key, world):
    clock = Clock()
    auth = sa_auth(tmp_path, rsa_key, world, clock)
    token = auth.token([EVENTS])
    assert token == "access-1"
    sent = world.assertions[0]
    claims = sent["claims"]
    assert claims["iss"] == SA_EMAIL and claims["sub"] == GOOGLE_USER and claims["scope"] == EVENTS and claims["aud"] == TOKEN_URL
    assert claims["exp"] - claims["iat"] == 3600 and claims["iat"] <= clock() <= claims["exp"]
    assert sent["header"]["alg"] == "RS256" and sent["header"]["kid"] == "key-1" and sent["header"]["typ"] == "JWT"
    call = world.named("POST", TOKEN_URL)[0]
    assert call["form"]["grant_type"] == "urn:ietf:params:oauth:grant-type:jwt-bearer"


def test_service_account_token_is_cached_until_it_expires_and_per_scope(tmp_path, rsa_key, world):
    clock = Clock()
    auth = sa_auth(tmp_path, rsa_key, world, clock)
    assert auth.token([EVENTS]) == auth.token([EVENTS]) == "access-1"
    assert len(world.assertions) == 1
    clock.advance(3500)  # still inside the hour, with the one-minute margin
    assert auth.token([EVENTS]) == "access-1"
    clock.advance(60)  # 3560 s: inside the last minute, so a new one is asked for
    assert auth.token([EVENTS]) == "access-2"
    assert auth.token([FREEBUSY]) == "access-3"  # another permission, another token
    assert [a["claims"]["scope"] for a in world.assertions] == [EVENTS, EVENTS, FREEBUSY]


def test_missing_delegation_scope_names_the_scope_and_where_to_add_it(tmp_path, rsa_key, world):
    world.delegated = {EVENTS}
    auth = sa_auth(tmp_path, rsa_key, world)
    auth.token([EVENTS])
    with pytest.raises(CalendarError) as caught:
        auth.token([FREEBUSY])
    error = caught.value
    assert error.code == "google_delegation"
    assert FREEBUSY in error.message
    assert "Manage Domain Wide Delegation" in error.hint and SA_CLIENT_ID in error.hint and MEET_SETTINGS in error.hint and "24 hours" in error.hint


def test_unknown_user_points_at_the_setting(tmp_path, rsa_key, world):
    world.known_users = set()
    with pytest.raises(CalendarError) as caught:
        sa_auth(tmp_path, rsa_key, world).token([EVENTS])
    assert caught.value.code == "google_user_unknown"
    assert GOOGLE_USER in caught.value.message and "HORUS_GOOGLE_USER" in caught.value.hint


def test_wrong_clock_and_deleted_key_have_their_own_messages(tmp_path, rsa_key, world):
    auth = sa_auth(tmp_path, rsa_key, world)
    world.once("POST", TOKEN_URL, 400, {"error": "invalid_grant", "error_description": "Invalid JWT: Token must be a short-lived token (60 minutes) and in a reasonable timeframe."})
    with pytest.raises(CalendarError) as caught:
        auth.token([EVENTS])
    assert caught.value.code == "clock" and "Date & Time" in caught.value.hint
    world.once("POST", TOKEN_URL, 400, {"error": "invalid_grant", "error_description": "Invalid JWT Signature."})
    with pytest.raises(CalendarError) as caught:
        auth.token([EVENTS])
    assert caught.value.code == "google_key_file" and "new JSON key" in caught.value.hint


def test_key_file_problems_are_explained(tmp_path, rsa_key):
    folder = tmp_path / "files"
    folder.mkdir()
    with pytest.raises(NotConfigured):
        read_service_account_file(folder / "absent.json")
    (folder / "broken.json").write_text("{not json")
    with pytest.raises(CalendarError) as caught:
        read_service_account_file(folder / "broken.json")
    assert "not a valid JSON file" in caught.value.message
    client = write_oauth_client_file(folder)
    with pytest.raises(CalendarError) as caught:
        read_service_account_file(client)
    assert "OAuth client file, not a service-account key" in caught.value.message
    key = write_sa_file(folder, rsa_key)
    with pytest.raises(CalendarError) as caught:
        read_oauth_client_file(key)
    assert "service-account key, not an OAuth client file" in caught.value.message
    (folder / "web.json").write_text(json.dumps({"web": {"client_id": "x", "client_secret": "y"}}))
    with pytest.raises(CalendarError) as caught:
        read_oauth_client_file(folder / "web.json")
    assert "Desktop app" in caught.value.message and "Desktop app" in caught.value.hint


def test_a_token_endpoint_in_a_file_is_never_followed_outside_google(tmp_path, rsa_key, world):
    path = write_sa_file(tmp_path / "private", rsa_key)
    data = json.loads(path.read_text())
    data["token_uri"] = "https://attacker.example/token"
    path.write_text(json.dumps(data))
    ServiceAccountAuth(path, GOOGLE_USER, world.http(), clock=Clock()).token([EVENTS])
    assert world.named("POST", TOKEN_URL) and world.assertions[0]["claims"]["aud"] == TOKEN_URL


# ---- sign-in (OAuth): refresh, caching, expiry of the sign-in -----------------------------------------
def test_sign_in_refresh_request_and_caching(tmp_path, world):
    clock = Clock()
    auth = oauth_auth(tmp_path, world, clock)
    assert auth.token([EVENTS]) == "access-1"
    assert auth.token([FREEBUSY, MEET_SETTINGS]) == "access-1"  # one token carries every granted permission
    calls = world.named("POST", TOKEN_URL)
    assert len(calls) == 1
    assert calls[0]["form"] == {"grant_type": "refresh_token", "client_id": "client-1.apps.googleusercontent.com", "client_secret": "client-secret-1", "refresh_token": "refresh-token-1"}
    clock.advance(3545)
    assert auth.token([EVENTS]) == "access-2"
    assert len(world.named("POST", TOKEN_URL)) == 2
    assert auth.account == GOOGLE_USER


def test_sign_in_without_a_permission_says_to_sign_in_again(tmp_path, world):
    world.oauth_granted = {EVENTS, FREEBUSY}
    auth = oauth_auth(tmp_path, world)
    auth.token([EVENTS])
    with pytest.raises(CalendarError) as caught:
        auth.token([MEET_SETTINGS])
    assert caught.value.code == "google_scope_missing"
    assert "configure-calendar" in caught.value.hint and "tick every box" in caught.value.hint and MEET_SETTINGS in caught.value.hint


def test_cancelled_sign_in_asks_for_a_new_one(tmp_path, world):
    world.refresh_token = "a-newer-token-elsewhere"
    with pytest.raises(CalendarError) as caught:
        oauth_auth(tmp_path, world).token([EVENTS])
    assert caught.value.code == "google_signin_expired" and "configure-calendar" in caught.value.hint and "six months" in caught.value.message


def test_deleted_oauth_client_is_explained(tmp_path, world):
    world.oauth_error = (401, {"error": "invalid_client", "error_description": "The OAuth client was not found."})
    with pytest.raises(CalendarError) as caught:
        oauth_auth(tmp_path, world).token([EVENTS])
    assert caught.value.code == "google_client" and "Desktop app" in caught.value.hint


def test_a_rotated_refresh_token_is_saved_privately(tmp_path, world):
    path = write_oauth_token_file(tmp_path / "private")
    world.once("POST", TOKEN_URL, 200, {"access_token": "access-x", "expires_in": 3599, "scope": " ".join(ALL_SCOPES), "refresh_token": "refresh-token-2"})
    world.valid_tokens.add("access-x")
    OAuthUserAuth(path, world.http(), clock=Clock()).token([EVENTS])
    assert json.loads(path.read_text())["refresh_token"] == "refresh-token-2"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


# ---- which way is used ---------------------------------------------------------------------------------
def test_sign_in_file_wins_then_service_account_then_a_plain_explanation(tmp_path, rsa_key, world):
    settings = make_settings(tmp_path, rsa_key, google="oauth")
    write_sa_file(tmp_path / "private", rsa_key)
    assert settings.google_mode() == "oauth"
    assert isinstance(build_google_auth(settings, world.http()), OAuthUserAuth)

    settings.google_oauth_token_file.unlink()
    assert settings.google_mode() == "service_account"
    auth = build_google_auth(settings, world.http())
    assert isinstance(auth, ServiceAccountAuth) and auth.subject == GOOGLE_USER

    settings.google_user = None
    with pytest.raises(NotConfigured) as caught:
        build_google_auth(settings, world.http())
    assert "HORUS_GOOGLE_USER" in caught.value.message

    settings.google_sa_file.unlink()
    assert settings.google_mode() is None
    with pytest.raises(NotConfigured) as caught:
        build_google_auth(settings, world.http())
    assert "not connected" in caught.value.message and "configure-calendar" in caught.value.message

    write_oauth_client_file(tmp_path / "private")
    assert "sign-in has not been done yet" in settings.google_missing()[0]
    assert settings.missing()["zoom"] and "optional" in settings.missing()["zoom"][0]


def test_an_empty_environment_value_wins_over_the_file(tmp_path):
    from horus_calendar.config import CalendarSettings

    env = tmp_path / ".env"
    env.write_text("HORUS_MAIL_USER=horus@example.org\nZOOM_USER=host@example.org\nHORUS_OPERATOR_EMAIL=operator@example.org\n")
    settings = CalendarSettings.load(env_path=env, environ={"ZOOM_USER": "", "HORUS_OPERATOR_EMAIL": ""})
    assert settings.zoom_user is None and settings.operator_email is None  # emptied in the environment: off, as in horus_mail
    assert settings.google_user == "horus@example.org"  # what the environment does not name still comes from the file


def test_settings_load_reads_names_without_touching_the_environment(tmp_path, monkeypatch):
    from horus_calendar.config import CalendarSettings

    env = tmp_path / ".env"
    env.write_text("HORUS_MAIL_USER=horus@example.org\nZOOM_ACCOUNT_ID=acc\nZOOM_CLIENT_ID=cid\nZOOM_CLIENT_SECRET=very-secret\nZOOM_USER=host@example.org\nHORUS_MEET_ACCESS_TYPE=trusted\n")
    settings = CalendarSettings.load(env_path=env, environ={"ZOOM_USER": "other@example.org"})
    assert settings.google_user == "horus@example.org"  # HORUS_GOOGLE_USER defaults to the mailbox user
    assert settings.zoom_user == "other@example.org"  # the environment wins over the file
    assert settings.zoom_ready() and settings.meet_access_type == "TRUSTED"
    assert str(settings.google_sa_file).endswith(".horus/google-service-account.json")
    assert str(settings.google_oauth_token_file).endswith(".horus/google-oauth.json") and str(settings.google_oauth_client_file).endswith(".horus/google-oauth-client.json")
    assert "very-secret" not in repr(settings) and "very-secret" not in json.dumps(settings.describe())
    import os

    assert "ZOOM_CLIENT_SECRET" not in os.environ


# ---- Calendar calls ------------------------------------------------------------------------------------
def test_an_expired_access_token_is_renewed_once_and_the_call_repeated(tmp_path, world):
    auth = oauth_auth(tmp_path, world)
    calendar = GoogleCalendar(auth, world.http())
    world.events["e1"] = {"id": "e1", "status": "confirmed"}
    assert calendar.get_event("e1")["id"] == "e1"
    world.revoke_access_tokens()  # Google no longer accepts the token Horus holds
    assert calendar.get_event("e1")["id"] == "e1"
    assert len(world.named("POST", TOKEN_URL)) == 2
    assert [c["auth"] for c in world.named("GET", "/events/e1")] == ["Bearer access-1", "Bearer access-1", "Bearer access-2"]


def test_rate_limits_are_waited_out(tmp_path, world):
    calendar = GoogleCalendar(oauth_auth(tmp_path, world), world.http())
    world.events["e1"] = {"id": "e1", "status": "confirmed"}
    world.once("GET", "/events/e1", 403, World.google_error(403, "rateLimitExceeded", "Rate Limit Exceeded"))
    world.once("GET", "/events/e1", 429, World.google_error(429, "rateLimitExceeded", "Rate Limit Exceeded"), headers={"Retry-After": "7"})
    assert calendar.get_event("e1")["id"] == "e1"
    assert len(world.sleeps) == 2 and world.sleeps[1] >= 7


def test_a_rate_limit_that_does_not_clear_is_explained(tmp_path, world):
    calendar = GoogleCalendar(oauth_auth(tmp_path, world), world.http())
    for _ in range(4):
        world.once("GET", "/events/e1", 429, World.google_error(429, "rateLimitExceeded", "Rate Limit Exceeded"))
    with pytest.raises(CalendarError) as caught:
        calendar.get_event("e1")
    assert caught.value.code == "google_rate_limit" and "five minutes" in caught.value.hint
    assert len(world.sleeps) == 3


def test_a_switched_off_api_gives_the_link_to_switch_it_on(tmp_path, world):
    calendar = GoogleCalendar(oauth_auth(tmp_path, world), world.http())
    world.once("GET", "/events/e1", 403, World.google_error(403, "accessNotConfigured", "Google Calendar API has not been used in project 123 before or it is disabled."))
    with pytest.raises(CalendarError) as caught:
        calendar.get_event("e1")
    assert caught.value.code == "google_api_disabled" and "enableapi?apiid=calendar-json.googleapis.com" in caught.value.hint


def test_a_network_failure_is_retried_for_safe_calls_and_then_explained(tmp_path, world):
    attempts = []

    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth2.googleapis.com" in str(request.url):
            return world.handler(request)
        attempts.append(request.method)
        raise httpx.ConnectError("no route to host")

    http = Http(httpx.Client(transport=httpx.MockTransport(handler)), sleep=world.sleep)
    calendar = GoogleCalendar(OAuthUserAuth(write_oauth_token_file(tmp_path / "private"), http, clock=Clock()), http)
    with pytest.raises(CalendarError) as caught:
        calendar.get_event("e1")
    assert caught.value.code == "network" and len(attempts) == 4 and "internet connection" in caught.value.hint


def test_free_busy_request_and_answer(tmp_path, world):
    calendar = GoogleCalendar(oauth_auth(tmp_path, world), world.http())
    world.busy = [(NOW + timedelta(hours=2), NOW + timedelta(hours=3))]
    busy = calendar.freebusy(NOW, NOW + timedelta(days=2))
    assert busy == [(NOW + timedelta(hours=2), NOW + timedelta(hours=3))]
    sent = world.named("POST", "/freeBusy")[0]["json"]
    assert sent == {"timeMin": "2026-12-13T10:00:00Z", "timeMax": "2026-12-15T10:00:00Z", "timeZone": "UTC", "items": [{"id": GOOGLE_USER}]}


def test_free_busy_falls_back_to_the_event_list_when_the_permission_is_missing(tmp_path, world):
    world.oauth_granted = {EVENTS, MEET_SETTINGS}
    calendar = GoogleCalendar(oauth_auth(tmp_path, world), world.http())
    world.events["busy1"] = {"id": "busy1", "status": "confirmed", "start": {"dateTime": "2026-12-14T09:00:00+02:00"}, "end": {"dateTime": "2026-12-14T10:00:00+02:00"}}
    world.events["free1"] = {"id": "free1", "status": "confirmed", "transparency": "transparent", "start": {"dateTime": "2026-12-14T12:00:00+02:00"}, "end": {"dateTime": "2026-12-14T13:00:00+02:00"}}
    world.events["allday"] = {"id": "allday", "status": "confirmed", "start": {"date": "2026-12-15"}, "end": {"date": "2026-12-16"}}
    periods, note = calendar.busy(NOW, NOW + timedelta(days=3))
    assert periods == [(datetime(2026, 12, 14, 7, 0, tzinfo=timezone.utc), datetime(2026, 12, 14, 8, 0, tzinfo=timezone.utc))]
    assert note and "free/busy permission is missing" in note


def test_conference_state_reads_googles_three_answers():
    assert conference_state({"conferenceData": {"createRequest": {"status": {"statusCode": "pending"}}}}) == ("pending", None, None)
    assert conference_state({"conferenceData": {"createRequest": {"status": {"statusCode": "failure"}}}}) == ("failure", None, None)
    ready = {"conferenceData": {"createRequest": {"status": {"statusCode": "success"}}, "conferenceId": "abc-defg-hij", "entryPoints": [{"entryPointType": "phone", "uri": "tel:+1"}, {"entryPointType": "video", "uri": "https://meet.google.com/abc-defg-hij"}]}}
    assert conference_state(ready) == ("success", "https://meet.google.com/abc-defg-hij", "abc-defg-hij")
    assert conference_state({"hangoutLink": "https://meet.google.com/abc-defg-hij"}) == ("success", "https://meet.google.com/abc-defg-hij", "abc-defg-hij")
    assert conference_state({}) == ("none", None, None)


# ---- Meet room settings ----------------------------------------------------------------------------------
def meet_room(world, code="abc-defg-hij"):
    world.spaces[code] = {"name": "spaces/space1", "meetingCode": code, "config": {"accessType": "TRUSTED"}}
    return code


def test_meet_room_is_opened_for_guests(tmp_path, world):
    meet = GoogleMeet(oauth_auth(tmp_path, world), world.http())
    result = meet.configure(meet_room(world), access_type="OPEN")
    assert result == {"space": "spaces/space1", "access_type": "OPEN", "changed": True, "bot_member": None, "warnings": []}
    patch = world.named("PATCH", "/v2/spaces/space1")[0]
    assert patch["params"] == {"updateMask": "config.accessType"} and patch["json"] == {"config": {"accessType": "OPEN"}}
    again = meet.configure("abc-defg-hij", access_type="OPEN")
    assert again["changed"] is False and len(world.named("PATCH", "/v2/spaces/space1")) == 1


def test_co_host_refusal_is_reported_precisely_and_does_not_stop_anything(tmp_path, world):
    world.oauth_granted = set(ALL_SCOPES) | {MEET_CREATED}
    meet = GoogleMeet(oauth_auth(tmp_path, world), world.http())
    result = meet.configure(meet_room(world), access_type="OPEN", bot_account="notetaker@example.org")
    assert result["bot_member"] is None and result["access_type"] == "OPEN"
    assert len(result["warnings"]) == 1
    warning = result["warnings"][0]
    assert "notetaker@example.org" in warning and "only for rooms the app" in warning and "still enters without waiting" in warning
    assert world.named("POST", "/members")[0]["json"] == {"email": "notetaker@example.org", "role": "COHOST"}
    world.member_status = 200
    assert meet.configure("abc-defg-hij", access_type="OPEN", bot_account="notetaker@example.org")["bot_member"]["role"] == "COHOST"


def test_meet_api_switched_off_becomes_a_warning_with_the_fix(tmp_path, world):
    meet = GoogleMeet(oauth_auth(tmp_path, world), world.http())
    world.once("GET", "/v2/spaces/", 403, {"error": {"code": 403, "message": "Google Meet API has not been used in project 123 before or it is disabled.", "status": "PERMISSION_DENIED", "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "SERVICE_DISABLED"}]}})
    result = meet.configure("abc-defg-hij", access_type="OPEN")
    assert result["changed"] is False and len(result["warnings"]) == 1
    assert "enableapi?apiid=meet.googleapis.com" in result["warnings"][0] and "may have to ask to join" in result["warnings"][0]
