"""The one-time Google sign-in (the recommended way to connect Google Calendar).

A "Desktop app" OAuth client in a Google Cloud project whose audience is "Internal" lets the Horus mailbox user
allow access once in the browser. Google then sends the browser back to a tiny listener on this Mac
(http://127.0.0.1:<port>, the loopback address), which catches the one-time code; nobody copies or pastes a
code or a token. The code is exchanged for a refresh token, which is stored in ~/.horus/google-oauth.json
(readable by the owner only). PKCE (S256) and a `state` value protect the exchange.

Why this way: Google Cloud organisations created since 3 May 2024 block the download of service-account keys
by default (organisation policy iam.disableServiceAccountKeyCreation), and a new Google Workspace gets a new
Cloud organisation."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable, Iterable, Optional
from urllib.parse import parse_qs, urlencode, urlsplit

from .config import SETUP_COMMAND, CalendarSettings, write_private_text
from .errors import CalendarError
from .google import AUTH_URL, REQUIRED_SCOPES, SCOPE_EMAIL, SCOPE_EVENTS, SCOPE_MEET_CREATED, SCOPE_PURPOSE, TOKEN_URL, _safe_token_url, error_info, read_oauth_client_file
from .net import Http

DONE_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Horus</title></head>
<body style="font-family:-apple-system,'Segoe UI',Tahoma,sans-serif;max-width:34em;margin:4em auto;line-height:1.6;color:#1a1a1a">
<h2>{title}</h2><p>{text}</p>
<p dir="rtl" lang="ar" style="text-align:right">{arabic}</p></body></html>"""


def login_scopes(settings: CalendarSettings) -> tuple[str, ...]:
    """The smallest set that covers what Horus does; the co-host permission is asked only when a notetaker account is set."""
    scopes = ["openid", SCOPE_EMAIL, *REQUIRED_SCOPES]
    if settings.meet_bot_account:
        scopes.append(SCOPE_MEET_CREATED)
    return tuple(scopes)


def new_verifier() -> str:
    return secrets.token_urlsafe(64)[:96]


def challenge_for(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")


def build_auth_url(client: dict, *, redirect_uri: str, scopes: Iterable[str], state: str, verifier: str, login_hint: Optional[str] = None) -> str:
    params = {
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes),
        "code_challenge": challenge_for(verifier),
        "code_challenge_method": "S256",
        "state": state,
        "access_type": "offline",
        "prompt": "consent",
    }
    if login_hint:
        params["login_hint"] = login_hint
    return AUTH_URL + "?" + urlencode(params)


def read_redirect(query: str, expected_state: str) -> str:
    """The one-time code from the address Google sent the browser back to. Raises with a plain explanation otherwise."""
    values = {key: items[0] for key, items in parse_qs(query, keep_blank_values=True).items()}
    if values.get("error"):
        reason = values["error"]
        if reason == "access_denied":
            raise CalendarError("The sign-in was cancelled on Google's page, so nothing was saved.", hint=f"Run {SETUP_COMMAND} again and press 'Allow' (or 'Continue') on Google's page.", code="login_cancelled")
        raise CalendarError(f"Google ended the sign-in with the error '{reason}'.", hint=f"Run {SETUP_COMMAND} again. If it repeats, check the client and the audience ('Internal') in the Google Cloud console.", code="login_failed")
    if not values.get("code"):
        raise CalendarError("Google's answer carried no sign-in code.", hint=f"Run {SETUP_COMMAND} again.", code="login_failed")
    if not secrets.compare_digest(values.get("state", ""), expected_state):
        raise CalendarError("The answer that arrived does not belong to this sign-in (the security check 'state' did not match). Nothing was saved.", hint=f"Close the browser tab and run {SETUP_COMMAND} again.", code="login_failed")
    return values["code"]


def identity(id_token: Optional[str]) -> dict:
    """{"email", "hosted_domain"} from the ID token that came straight from Google's token endpoint over TLS."""
    if not id_token or id_token.count(".") != 2:
        return {}
    try:
        payload = id_token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (ValueError, UnicodeDecodeError):
        return {}
    return {"email": claims.get("email"), "hosted_domain": claims.get("hd")} if isinstance(claims, dict) else {}


def exchange_code(http: Http, client: dict, *, code: str, verifier: str, redirect_uri: str) -> dict:
    response = http.send(
        "POST", _safe_token_url(client.get("token_uri") or TOKEN_URL), service="Google", repeatable=False,
        data={"grant_type": "authorization_code", "code": code, "code_verifier": verifier, "client_id": client["client_id"], "client_secret": client.get("client_secret") or "", "redirect_uri": redirect_uri},
    )
    if response.status_code != 200:
        info = error_info(response)
        if info["reason"] in ("invalid_client", "unauthorized_client", "deleted_client"):
            raise CalendarError(
                "Google did not accept the OAuth client file (the client was deleted, or its secret was replaced).",
                hint=f"Create a new 'Desktop app' client in Google Auth platform > Clients, download its JSON file and run {SETUP_COMMAND} with it.",
                code="google_client",
                detail=info,
            )
        raise CalendarError(
            f"Google refused to complete the sign-in ({info['reason'] or response.status_code}): {info['message'] or 'no explanation given'}.",
            hint=f"Run {SETUP_COMMAND} again; the sign-in code is valid only once and for a few minutes.",
            code="login_failed",
            detail=info,
        )
    return response.json()


def finish_login(tokens: dict, client: dict, *, token_file: Path, expected_user: Optional[str], clock: Callable[[], float] = time.time) -> dict:
    """Check what Google granted and to whom, then save the sign-in file (mode 600). Returns a report without secrets."""
    who = identity(tokens.get("id_token"))
    account = who.get("email")
    granted = set(str(tokens.get("scope") or "").split())
    if expected_user and account and account.strip().lower() != expected_user.strip().lower():
        raise CalendarError(
            f"You signed in as {account}, but the Horus mailbox is {expected_user}. Nothing was saved.",
            hint=f"Run {SETUP_COMMAND} again and, on Google's 'Choose an account' page, pick {expected_user} (use 'Use another account' if it is not listed).",
            code="login_wrong_account",
        )
    if not tokens.get("refresh_token"):
        raise CalendarError(
            "Google completed the sign-in but did not give Horus a lasting permission (no refresh token). Nothing was saved.",
            hint=f"Check that the OAuth client is of the type 'Desktop app', then run {SETUP_COMMAND} again.",
            code="login_failed",
        )
    if SCOPE_EVENTS not in granted:
        raise CalendarError(
            "On Google's page the permission to manage calendar events was left unticked, so Horus could not create meetings. Nothing was saved.",
            hint=f"Run {SETUP_COMMAND} again and tick every box on Google's page (or 'Select all') before pressing Continue.",
            code="login_scope_missing",
        )
    missing = [scope for scope in REQUIRED_SCOPES if scope not in granted]
    data = {
        "type": "authorized_user",
        "client_id": client["client_id"],
        "client_secret": client.get("client_secret") or "",
        "refresh_token": tokens["refresh_token"],
        "token_uri": _safe_token_url(client.get("token_uri") or TOKEN_URL),
        "scopes": sorted(granted),
        "account": account,
        "hosted_domain": who.get("hosted_domain"),
        "created_at": datetime.fromtimestamp(clock(), timezone.utc).isoformat(),
    }
    write_private_text(token_file, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    warnings = [f"Not granted: {scope} (needed to {SCOPE_PURPOSE.get(scope, 'work fully')}). Run {SETUP_COMMAND} again, type again at the sign-in question and tick every box to add it." for scope in missing]
    if not account:
        warnings.append("Google did not say which account signed in; check on Google's page that it was the Horus mailbox.")
    return {"ok": True, "account": account, "hosted_domain": who.get("hosted_domain"), "token_file": str(token_file), "scopes_missing": missing, "warnings": warnings}


class LoopbackListener:
    """Listens on 127.0.0.1 (this Mac only) for the single request Google's redirect makes."""

    def __init__(self, port: int = 0) -> None:
        self.query: Optional[str] = None
        listener = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 (the name is fixed by http.server)
                parts = urlsplit(self.path)
                values = parse_qs(parts.query)
                if "code" not in values and "error" not in values:
                    self.send_response(404)
                    self.end_headers()
                    return
                listener.query = parts.query
                failed = "error" in values
                page = DONE_PAGE.format(
                    title="Sign-in was not completed" if failed else "Sign-in received",
                    text="Go back to the Terminal window: it explains what to do next." if failed else "You can close this tab and go back to the Terminal window, which shows the result.",
                    arabic="لم يكتمل تسجيل الدخول. يُرجى العودة إلى نافذة الأوامر." if failed else "تم استلام تسجيل الدخول. يمكن إغلاق هذه الصفحة والعودة إلى نافذة الأوامر.",
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(page)

            def log_message(self, *args: Any) -> None:  # the request line carries the one-time code: never log it
                return

        try:
            self.server = HTTPServer(("127.0.0.1", port), Handler)
        except OSError as exc:
            raise CalendarError(f"This Mac did not allow a local listener for the sign-in ({exc}).", hint="Close other programs that may be using the network port and run the command again.", code="login_failed") from exc
        self.server.timeout = 0.5
        self.port = int(self.server.server_address[1])
        self.redirect_uri = f"http://127.0.0.1:{self.port}"

    def wait(self, timeout: float, clock: Callable[[], float] = time.monotonic) -> Optional[str]:
        deadline = clock() + timeout
        while self.query is None and clock() < deadline:
            self.server.handle_request()
        return self.query

    def close(self) -> None:
        self.server.server_close()


def run_login(
    settings: CalendarSettings,
    http: Http,
    *,
    open_browser: Callable[[str], Any] = webbrowser.open,
    say: Callable[[str], None] = print,
    timeout: float = 300.0,
    use_browser: bool = True,
    listener: Optional[LoopbackListener] = None,
) -> dict:
    """Run the sign-in from start to finish. Returns a report without secrets."""
    client = read_oauth_client_file(settings.google_oauth_client_file)
    listener = listener or LoopbackListener()
    try:
        state, verifier = secrets.token_urlsafe(24), new_verifier()
        url = build_auth_url(client, redirect_uri=listener.redirect_uri, scopes=login_scopes(settings), state=state, verifier=verifier, login_hint=settings.google_user)
        who = settings.google_user or "the Horus mailbox user"
        say(f"Your browser now opens Google's sign-in page. Sign in as {who}, tick every box Google shows, and press Continue.")
        opened = False
        if use_browser:
            try:
                opened = bool(open_browser(url))
            except Exception:
                opened = False
        if not opened:
            say("The browser did not open by itself. Copy this address into your browser:")
            say(url)
        say(f"Waiting for you to finish on Google's page (up to {int(timeout // 60)} minutes) ...")
        query = listener.wait(timeout)
        if query is None:
            raise CalendarError(
                "No sign-in arrived in time, so nothing was saved.",
                hint=(
                    f"Run {SETUP_COMMAND} again. If Google's page showed 'Error 403: org_internal', the account you chose is outside your Google Workspace: choose the Horus mailbox. "
                    "If it showed 'Access blocked', check in the Google Cloud console that the client is of the type 'Desktop app'."
                ),
                code="login_timeout",
            )
        code = read_redirect(query, state)
        tokens = exchange_code(http, client, code=code, verifier=verifier, redirect_uri=listener.redirect_uri)
        return finish_login(tokens, client, token_file=settings.google_oauth_token_file, expected_user=settings.google_user)
    finally:
        listener.close()
