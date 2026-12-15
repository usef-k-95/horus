"""How the rest of Horus talks to the voice service: a small HTTP client, and `ensure_service`, which
checks that the service is up and ready and, when it is meant to run on this machine, starts it.

Nothing here needs the realtime packages, so the meeting tools stay light.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional

import httpx

from .config import VoiceSettings


class VoiceServiceError(RuntimeError):
    """The service refused a request or could not be reached. `gate` marks a refusal on disclosure or
    consent grounds; `missing` lists settings to fix."""

    def __init__(self, message: str, status: Optional[int] = None, gate: bool = False, missing: Optional[list] = None) -> None:
        super().__init__(message)
        self.status = status
        self.gate = gate
        self.missing = missing or []


class VoiceClient:
    def __init__(self, base_url: str, token: str, *, transport: Optional[httpx.AsyncBaseTransport] = None, timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self._http = httpx.AsyncClient(base_url=self.base_url, headers={"Authorization": f"Bearer {token}"}, timeout=timeout, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _call(self, method: str, path: str, body: Optional[dict] = None, params: Optional[dict] = None, timeout: Optional[float] = None) -> dict:
        try:
            response = await self._http.request(method, path, json=body, params=params, timeout=timeout if timeout is not None else httpx.USE_CLIENT_DEFAULT)
        except httpx.HTTPError as exc:
            raise VoiceServiceError(f"the voice service at {self.base_url} could not be reached ({type(exc).__name__})") from exc
        try:
            data = response.json()
        except ValueError:
            data = {}
        if response.status_code >= 400:
            message = (data.get("message") if isinstance(data, dict) else None) or f"HTTP {response.status_code}"
            raise VoiceServiceError(message, response.status_code, gate=bool(isinstance(data, dict) and data.get("gate")), missing=(data.get("missing") if isinstance(data, dict) else None))
        return data if isinstance(data, dict) else {}

    async def health(self) -> bool:
        try:
            response = await self._http.get("/health", timeout=3.0)
            return response.status_code == 200 and response.json().get("service") == "horus-voice"
        except (httpx.HTTPError, ValueError):
            return False

    async def check(self) -> dict:
        return await self._call("GET", "/control/check", timeout=10.0)

    async def create_session(self, brief: dict, meeting_url: str, *, bot_name: Optional[str] = None, options: Optional[dict] = None, deck: Optional[dict] = None) -> dict:
        return await self._call("POST", "/control/sessions", {"brief": brief, "meeting_url": meeting_url, "bot_name": bot_name, "options": options or {}, "deck": deck}, timeout=90.0)

    async def status(self, session_id: str) -> dict:
        return await self._call("GET", f"/control/sessions/{session_id}")

    async def events(self, session_id: str, after: int = 0, wait_s: float = 0.0) -> dict:
        return await self._call("GET", f"/control/sessions/{session_id}/events", params={"after": after, "wait": wait_s}, timeout=wait_s + 15.0)

    async def transcript(self, session_id: str, since: int = 0) -> dict:
        return await self._call("GET", f"/control/sessions/{session_id}/transcript", params={"since": since})

    async def act(self, session_id: str, verb: str, /, timeout: float = 120.0, **body: Any) -> dict:
        """POST a control action. The first two are positional only, so that a body field may be called
        `action` (present: start, stop or goto)."""
        return await self._call("POST", f"/control/sessions/{session_id}/{verb}", {k: v for k, v in body.items() if v is not None}, timeout=timeout)

    async def shutdown(self, force: bool = False) -> dict:
        return await self._call("POST", "/control/shutdown", {"force": force}, timeout=10.0)


def child_environment() -> dict:
    """The environment for a process Horus starts: the backend's own virtual environment variables are
    removed so that the child resolves its own interpreter and packages."""
    env = dict(os.environ)
    env.pop("UV_PROJECT_ENVIRONMENT", None)
    env.pop("VIRTUAL_ENV", None)
    return env


def start_local_service(settings: VoiceSettings, idle_exit_s: int = 1800) -> subprocess.Popen:
    """Start `python -m horus_voice serve` on this machine, detached, logging to the voice home folder."""
    settings.home.mkdir(parents=True, exist_ok=True)
    log = open(settings.home / "service.log", "ab")
    cwd = str(settings.env_file.parent) if settings.env_file else str(Path.cwd())
    return subprocess.Popen(
        [sys.executable, "-m", "horus_voice", "serve", "--idle-exit", str(idle_exit_s)],
        cwd=cwd,
        env=child_environment(),
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=log,
        start_new_session=True,
    )


def fix_or_fallback(problem: str) -> str:
    return (
        f"{problem} To fix it, run ~/Horus/configure-voice (it checks every setting and says what is missing). "
        "To hold this meeting on the previous path instead, set HORUS_MEET_PROVIDER=meetstream in backend/.env and start the meeting tools again; "
        "Horus never switches path on its own during a meeting."
    )


async def ensure_service(settings: VoiceSettings, *, language: str = "ar", start: bool = True, wait_s: float = 40.0, transport: Optional[httpx.AsyncBaseTransport] = None) -> VoiceClient:
    """A client for a service that is up and fully configured, or a VoiceServiceError that says how to
    fix it or how to fall back. Called before any bot is sent, so a problem never surfaces mid-meeting."""
    missing: list = []
    if settings.service_is_local:  # a remote service holds its own keys and reports on them itself
        missing = settings.missing_for_meeting()
        voice = settings.missing_voice(language)
        if voice:
            missing.append(voice)
    if missing:
        raise VoiceServiceError(fix_or_fallback("The voice path is not configured: " + "; ".join(f"{name} ({fix})" for name, fix in missing) + "."), missing=[{"name": n, "fix": f} for n, f in missing])
    token = settings.resolve_control_token(create=settings.service_is_local)
    if not token:
        raise VoiceServiceError(fix_or_fallback("HORUS_VOICE_CONTROL_TOKEN is not set for the remote voice service."))
    client = VoiceClient(settings.service_url, token, transport=transport)
    if not await client.health():
        if not (settings.service_is_local and start and transport is None):
            await client.aclose()
            raise VoiceServiceError(fix_or_fallback(f"The voice service at {settings.service_url} is not answering."))
        start_local_service(settings)
        deadline = time.monotonic() + wait_s
        while not await client.health():
            if time.monotonic() > deadline:
                await client.aclose()
                raise VoiceServiceError(fix_or_fallback(f"The voice service did not start within {wait_s:.0f} seconds (see {settings.home / 'service.log'})."))
            await asyncio.sleep(0.5)
    try:
        ready = await client.check()
    except VoiceServiceError as exc:
        await client.aclose()
        hint = " The control token does not match the running service: stop the service and start it again." if exc.status == 401 else ""
        raise VoiceServiceError(fix_or_fallback(f"The voice service refused the readiness check: {exc}.{hint}")) from exc
    if not ready.get("ready"):
        await client.aclose()
        raise VoiceServiceError(fix_or_fallback("The voice service is running but not configured: " + "; ".join(f"{m['name']} ({m['fix']})" for m in ready.get("missing", [])) + "."), missing=ready.get("missing"))
    return client
