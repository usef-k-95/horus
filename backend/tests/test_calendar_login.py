"""The one-time Google sign-in (loopback redirect, PKCE, saved sign-in file). No network beyond 127.0.0.1 on this Mac."""

from __future__ import annotations

import base64
import json
import stat
import threading
import urllib.request
from urllib.parse import parse_qs, urlsplit

import pytest

from horus_calendar import oauth_login
from horus_calendar.errors import CalendarError
from horus_calendar.google import REQUIRED_SCOPES, SCOPE_EMAIL, SCOPE_EVENTS, SCOPE_MEET_CREATED, TOKEN_URL
from test_calendar_support import GOOGLE_USER, make_settings, no_outside_world, rsa_key, world, write_oauth_client_file  # noqa: F401

CLIENT = {"client_id": "client-1.apps.googleusercontent.com", "client_secret": "client-secret-1"}


def id_token(email=GOOGLE_USER, hd="example.org"):
    body = base64.urlsafe_b64encode(json.dumps({"email": email, "hd": hd}).encode()).decode().rstrip("=")
    return f"header.{body}.signature"


def tokens(**changes):
    base = {"access_token": "a", "refresh_token": "refresh-new", "scope": " ".join(["openid", SCOPE_EMAIL, *REQUIRED_SCOPES]), "id_token": id_token()}
    base.update(changes)
    return base


def test_the_sign_in_address_uses_pkce_state_and_offline_access():
    verifier = oauth_login.new_verifier()
    url = oauth_login.build_auth_url(CLIENT, redirect_uri="http://127.0.0.1:5555", scopes=["openid", SCOPE_EVENTS], state="s1", verifier=verifier, login_hint=GOOGLE_USER)
    query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    assert urlsplit(url).netloc == "accounts.google.com"
    assert query["redirect_uri"] == "http://127.0.0.1:5555" and query["response_type"] == "code" and query["state"] == "s1"
    assert query["code_challenge_method"] == "S256" and query["code_challenge"] == oauth_login.challenge_for(verifier) and verifier not in url
    assert query["access_type"] == "offline" and query["prompt"] == "consent" and query["login_hint"] == GOOGLE_USER
    assert 43 <= len(verifier) <= 128
    assert oauth_login.challenge_for("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"  # RFC 7636 example


def test_the_least_permissions_are_asked_and_the_cohost_one_only_when_needed(tmp_path, rsa_key):
    plain = oauth_login.login_scopes(make_settings(tmp_path, rsa_key))
    assert set(REQUIRED_SCOPES) <= set(plain) and SCOPE_MEET_CREATED not in plain
    with_bot = oauth_login.login_scopes(make_settings(tmp_path, rsa_key, meet_bot_account="notetaker@example.org"))
    assert SCOPE_MEET_CREATED in with_bot


def test_the_answer_from_google_is_checked():
    assert oauth_login.read_redirect("code=abc&state=s1", "s1") == "abc"
    for query, code in (("code=abc&state=other", "login_failed"), ("state=s1", "login_failed"), ("error=access_denied&state=s1", "login_cancelled"), ("error=server_error", "login_failed")):
        with pytest.raises(CalendarError) as caught:
            oauth_login.read_redirect(query, "s1")
        assert caught.value.code == code and caught.value.hint


def test_the_code_is_exchanged_with_the_verifier_and_nothing_is_saved_for_the_wrong_account(tmp_path, world):
    world.once("POST", TOKEN_URL, 200, tokens())
    got = oauth_login.exchange_code(world.http(), CLIENT, code="code-1", verifier="v" * 50, redirect_uri="http://127.0.0.1:5555")
    form = world.named("POST", TOKEN_URL)[0]["form"]
    assert got["refresh_token"] == "refresh-new"
    assert form["grant_type"] == "authorization_code" and form["code"] == "code-1" and form["code_verifier"] == "v" * 50 and form["redirect_uri"] == "http://127.0.0.1:5555"
    target = tmp_path / "private" / "google-oauth.json"
    with pytest.raises(CalendarError) as caught:
        oauth_login.finish_login(tokens(id_token=id_token("someone.else@example.org")), CLIENT, token_file=target, expected_user=GOOGLE_USER)
    assert caught.value.code == "login_wrong_account" and GOOGLE_USER in caught.value.hint and not target.exists()


def test_a_sign_in_without_the_calendar_permission_or_a_lasting_permission_is_refused(tmp_path):
    target = tmp_path / "google-oauth.json"
    with pytest.raises(CalendarError) as caught:
        oauth_login.finish_login(tokens(scope="openid " + SCOPE_EMAIL), CLIENT, token_file=target, expected_user=GOOGLE_USER)
    assert caught.value.code == "login_scope_missing" and "tick every box" in caught.value.hint
    with pytest.raises(CalendarError) as caught:
        oauth_login.finish_login(tokens(refresh_token=None), CLIENT, token_file=target, expected_user=GOOGLE_USER)
    assert caught.value.code == "login_failed" and not target.exists()


def test_the_sign_in_file_is_private_and_works_for_the_refresh(tmp_path):
    target = tmp_path / "private" / "google-oauth.json"
    report = oauth_login.finish_login(tokens(), CLIENT, token_file=target, expected_user=GOOGLE_USER)
    assert report["ok"] and report["account"] == GOOGLE_USER and report["scopes_missing"] == [] and "refresh" not in json.dumps(report)
    data = json.loads(target.read_text())
    assert data["refresh_token"] == "refresh-new" and data["client_id"] == CLIENT["client_id"] and data["account"] == GOOGLE_USER
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    partial = oauth_login.finish_login(tokens(scope=f"openid {SCOPE_EMAIL} {SCOPE_EVENTS}"), CLIENT, token_file=target, expected_user=GOOGLE_USER)
    assert len(partial["scopes_missing"]) == 2 and partial["warnings"]


def test_the_listener_catches_the_code_on_this_mac_only_and_ignores_other_requests():
    listener = oauth_login.LoopbackListener()
    try:
        assert listener.server.server_address[0] == "127.0.0.1" and listener.redirect_uri == f"http://127.0.0.1:{listener.port}"

        def visit():
            for path in ("/favicon.ico", "/?code=one-time&state=s1"):
                try:
                    urllib.request.urlopen(listener.redirect_uri + path, timeout=5).read()
                except Exception:
                    pass

        thread = threading.Thread(target=visit)
        thread.start()
        query = listener.wait(10)
        thread.join()
        assert query == "code=one-time&state=s1"
    finally:
        listener.close()


def test_a_whole_sign_in_from_browser_to_saved_file(tmp_path, rsa_key, world):
    settings = make_settings(tmp_path, rsa_key, google=None)
    write_oauth_client_file(settings.google_oauth_client_file.parent)
    assert settings.google_oauth_client_file.exists() and settings.google_mode() is None
    world.once("POST", TOKEN_URL, 200, tokens())
    opened = []

    def browser(url):  # plays the part of Google and the browser: goes straight back to the listener
        opened.append(url)
        query = parse_qs(urlsplit(url).query)
        redirect, state = query["redirect_uri"][0], query["state"][0]

        def go():
            urllib.request.urlopen(f"{redirect}/?code=the-code&state={state}", timeout=5).read()

        threading.Thread(target=go).start()
        return True

    report = oauth_login.run_login(settings, world.http(), open_browser=browser, say=lambda text: None, timeout=10)
    assert report["ok"] and settings.google_mode() == "oauth" and len(opened) == 1
    assert world.named("POST", TOKEN_URL)[0]["form"]["code"] == "the-code"
