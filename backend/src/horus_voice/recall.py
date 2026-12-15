"""The meeting bot (Recall.ai Meeting Agent API), checked against the provider's documentation on
13 and 15 December 2026.

- The bot's ears and voice are Horus's own web page, which the bot shows as its camera tile
  (`output_media.camera.kind = "webpage"`, voice "page", the default since 15 Dec 2026). Recall gives a
  webpage source the meeting's sound through getUserMedia and sends what it plays into the meeting
  (converted to 16 kHz mono); the page carries both over its own WebRTC link to the voice service. No
  `output_media.audio` is set: with one, the meeting's sound would go only to that source.
- The fallback (voice "recall") is Recall's own voice client: a WebRTC connection that Recall opens to our
  offer endpoint (`output_media.audio.kind = "pipecat"`, self-hosted `url`), forwarding `config.body` as
  `requestData`, which is how its offer is matched to a meeting. In the live tests of 15 Dec 2026 that client
  hung up by itself again and again, with no reason given, and whenever the screen share was stopped.
- The bot's shared screen is a web page we serve too (`kind = "webpage"`).
- Recall stores nothing (`recording_config.retention = null`, zero data retention): participant events
  arrive on a websocket, the audio only over WebRTC, and the transcript is ours.
- Bot status arrives by webhook (configured once in the Recall dashboard). Recall asks integrators not
  to poll for status; `get_bot` exists for a slow fallback before a webhook is configured.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional
from urllib.parse import urlencode

import httpx

REGIONS = ("us-west-2", "us-east-1", "eu-central-1", "ap-northeast-1")
VARIANT = {"zoom": "web_4_core", "google_meet": "web_4_core", "microsoft_teams": "web_4_core", "webex": "web_4_core"}
REALTIME_EVENTS = ("participant_events.join", "participant_events.leave", "participant_events.speech_on", "participant_events.speech_off", "participant_events.chat_message")
CHAT_LIMIT = 480  # Google Meet accepts 500 characters

# Recall status code -> our lifecycle state
STATUS_STATES = {
    "joining_call": "joining",
    "in_waiting_room": "waiting_room",
    "in_call_not_recording": "in_call",
    "recording_permission_allowed": "in_call",
    "recording_permission_denied": "in_call",
    "in_call_recording": "in_call",
    "call_ended": "ended",
    "done": "ended",
    "fatal": "failed",
}
SUB_CODE_MEANING = {
    "timeout_exceeded_waiting_room": "nobody admitted Horus from the waiting room in time",
    "call_ended_by_platform_waiting_room_timeout": "the platform closed the waiting room before anyone admitted Horus",
    "bot_kicked_from_waiting_room": "Horus was refused entry from the waiting room",
    "bot_kicked_from_call": "a participant removed Horus from the meeting",
    "bot_received_leave_call": "Horus left when asked to",
    "meeting_not_started": "the meeting had not started",
    "meeting_not_found": "the meeting link was not found; check the link",
    "google_meet_bot_blocked": "Google Meet blocked the bot from this meeting",
    "timeout_exceeded_everyone_left": "everyone else had left",
    "timeout_exceeded_noone_joined": "nobody joined the call",
    "call_ended_by_host": "the host ended the meeting",
}

# End codes that mean the meeting did not take place, as the exit reasons the engagement state uses.
EXIT_REASON = {
    "timeout_exceeded_noone_joined": "no_show",
    "timeout_exceeded_waiting_room": "not_admitted",
    "call_ended_by_platform_waiting_room_timeout": "not_admitted",
    "bot_kicked_from_waiting_room": "not_admitted",
}


class RecallError(RuntimeError):
    def __init__(self, message: str, status: Optional[int] = None, detail: Optional[str] = None) -> None:
        super().__init__(message)
        self.status = status
        self.detail = detail


# ---------------------------------------------------------------------- payloads
def realtime_ws_url(public_url: str, session_token: str) -> str:
    base = public_url.rstrip("/")
    scheme = "wss://" if base.startswith("https://") else "ws://"
    return scheme + base.split("://", 1)[-1] + "/recall/realtime?" + urlencode({"token": session_token})


def create_bot_body(
    *,
    meeting_url: str,
    bot_name: str,
    public_url: str,
    session_token: str,
    session_id: str,
    camera_jpeg: Optional[bytes] = None,
    chat_text: Optional[str] = None,
    waiting_room_timeout_s: int = 600,
    noone_joined_timeout_s: int = 900,
    participant_events: bool = True,
    voice: str = "page",
    camera_url: Optional[str] = None,
) -> dict:
    """The Create Bot request for a Horus voice session. With voice "page" the bot's only output is Horus's page
    as its camera, which carries the voice. With voice "recall" it is Recall.ai's own voice client; `camera_jpeg`
    then adds a still picture as the bot's video (a picture in the camera seemed to make that client drop the voice
    in the live tests of 15 Dec 2026, until the seventh test dropped it without one)."""
    if voice == "page":
        if not camera_url:
            raise RecallError("the bot's page needs its address")
        output_media: dict[str, Any] = {"camera": camera_output(camera_url)}
        camera_jpeg = None  # the page is the bot's video
    else:
        output_media = {"audio": audio_output(public_url, session_token)}
    recording: dict[str, Any] = {"retention": None, "video_mixed_mp4": None}
    if participant_events:
        recording["realtime_endpoints"] = [{"type": "websocket", "url": realtime_ws_url(public_url, session_token), "events": list(REALTIME_EVENTS)}]
    body: dict[str, Any] = {
        "meeting_url": meeting_url,
        "bot_name": bot_name,
        "variant": dict(VARIANT),
        "output_media": output_media,
        "recording_config": recording,
        "automatic_leave": {"waiting_room_timeout": max(30, int(waiting_room_timeout_s)), "noone_joined_timeout": max(60, int(noone_joined_timeout_s))},
        "metadata": {"horus_session": session_id},
    }
    if camera_jpeg:
        body["automatic_video_output"] = {"in_call_recording": {"kind": "jpeg", "b64_data": base64.b64encode(camera_jpeg).decode("ascii")}}
    if chat_text:
        body["chat"] = {"on_bot_join": {"send_to": "everyone", "message": chat_text[:4000], "pin": False}}
    return body


def audio_output(public_url: str, session_token: str) -> dict:
    """The voice agent source: Recall.ai opens a WebRTC connection to Horus's offer endpoint and forwards the
    session token as requestData."""
    return {"kind": "pipecat", "config": {"url": f"{public_url.rstrip('/')}/api/offer", "body": {"session_token": session_token}}}


def camera_output(url: str) -> dict:
    """Horus's page as the bot's camera: its tile, and the voice."""
    return {"kind": "webpage", "config": {"url": url}}


def stop_camera_body() -> dict:
    return {"camera": True}


def screenshare_body(url: str) -> dict:
    return {"screenshare": {"kind": "webpage", "config": {"url": url}}}


def stop_screenshare_body() -> dict:
    return {"screenshare": True}


def stop_audio_body() -> dict:
    return {"audio": True}


def chat_body(text: str, pin: bool = False) -> dict:
    return {"to": "everyone", "message": text[:CHAT_LIMIT], "pin": pin}


# ---------------------------------------------------------------------- client
class RecallClient:
    def __init__(self, api_key: str, region: str = "us-west-2", *, base_url: Optional[str] = None, transport: Optional[httpx.AsyncBaseTransport] = None, timeout: float = 25.0) -> None:
        if not api_key:
            raise RecallError("RECALL_API_KEY is not set")
        if base_url is None and region not in REGIONS:
            raise RecallError(f"RECALL_REGION must be one of {', '.join(REGIONS)} (got {region!r})")
        self._key = api_key
        self.base_url = (base_url or f"https://{region}.recall.ai").rstrip("/")
        self._http = httpx.AsyncClient(base_url=self.base_url, headers={"Authorization": api_key, "Accept": "application/json"}, timeout=timeout, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    def _fail(self, what: str, response: httpx.Response) -> RecallError:
        detail = (response.text or "")[:400].replace(self._key, "***")
        hints = {401: "the Recall key was rejected; check RECALL_API_KEY and RECALL_REGION (a key works only in the region it was created in)", 402: "the Recall account has no credit", 403: "the Recall key is not allowed to do this", 429: "Recall is rate limiting requests; wait a moment", 507: "Recall has no free bot right now; try again in a few seconds"}
        hint = hints.get(response.status_code, "")
        return RecallError(f"Recall could not {what} (HTTP {response.status_code}){': ' + hint if hint else ''}", response.status_code, detail)

    async def _request(self, method: str, path: str, what: str, body: Optional[dict] = None, ok: tuple[int, ...] = (200, 201, 202, 204)) -> dict:
        try:
            response = await self._http.request(method, path, json=body)
        except httpx.HTTPError as exc:
            raise RecallError(f"Recall could not be reached to {what}: {type(exc).__name__}") from exc
        if response.status_code not in ok:
            raise self._fail(what, response)
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError:
            return {}

    async def create_bot(self, body: dict, *, retries: int = 4, backoff_s: float = 2.0) -> dict:
        """Create the bot. HTTP 507 means the ad-hoc pool is empty; the documented remedy is to retry."""
        for attempt in range(retries + 1):
            try:
                return await self._request("POST", "/api/v1/bot/", "send the meeting bot", body, ok=(200, 201))
            except RecallError as exc:
                if exc.status != 507 or attempt == retries:
                    raise
                await asyncio.sleep(backoff_s * (attempt + 1))
        raise RecallError("Recall could not send the meeting bot")  # pragma: no cover

    async def get_bot(self, bot_id: str) -> dict:
        return await self._request("GET", f"/api/v1/bot/{bot_id}/", "read the bot status")

    async def restart_audio(self, bot_id: str, public_url: str, session_token: str) -> dict:
        """Replace the bot's voice agent source with a fresh one, which makes it open a new audio connection:
        Recall.ai's own advice when its side of the voice fails mid-meeting ("replace the audio source to retry").
        The failed source is stopped first; a stop that fails (nothing left to stop) does not matter."""
        try:
            await self._request("DELETE", f"/api/v1/bot/{bot_id}/output_media/", "stop the failed voice", stop_audio_body())
        except RecallError:
            pass
        return await self._request("POST", f"/api/v1/bot/{bot_id}/output_media/", "reconnect the voice", {"audio": audio_output(public_url, session_token)})

    async def restart_camera(self, bot_id: str, url: str) -> dict:
        """Load the bot's page again, by replacing its camera output: for a page that stopped answering, which its
        own reconnects cannot fix. A stop that fails (nothing left to stop) does not matter."""
        try:
            await self._request("DELETE", f"/api/v1/bot/{bot_id}/output_media/", "stop the bot's page", stop_camera_body())
        except RecallError:
            pass
        return await self._request("POST", f"/api/v1/bot/{bot_id}/output_media/", "load the bot's page again", {"camera": camera_output(url)})

    async def start_screenshare(self, bot_id: str, url: str) -> dict:
        return await self._request("POST", f"/api/v1/bot/{bot_id}/output_media/", "start sharing the screen", screenshare_body(url))

    async def stop_screenshare(self, bot_id: str) -> dict:
        return await self._request("DELETE", f"/api/v1/bot/{bot_id}/output_media/", "stop sharing the screen", stop_screenshare_body())

    async def send_chat(self, bot_id: str, text: str, pin: bool = False) -> dict:
        return await self._request("POST", f"/api/v1/bot/{bot_id}/send_chat_message/", "post in the meeting chat", chat_body(text, pin))

    async def leave(self, bot_id: str) -> dict:
        return await self._request("POST", f"/api/v1/bot/{bot_id}/leave_call/", "leave the meeting")


# ---------------------------------------------------------------------- inbound: verification
def verify_signature(secret: str, headers: Mapping[str, str], payload: bytes | str | None, *, tolerance_s: int = 300, now: Optional[float] = None) -> bool:
    """HMAC check of a request from Recall (status webhook, or the upgrade request of a realtime
    websocket, whose payload is empty). Accepts the `webhook-*` headers and the older `svix-*` ones."""
    if not secret:
        return False
    lower = {str(k).lower(): str(v) for k, v in headers.items()}
    msg_id = lower.get("webhook-id") or lower.get("svix-id")
    stamp = lower.get("webhook-timestamp") or lower.get("svix-timestamp")
    signatures = lower.get("webhook-signature") or lower.get("svix-signature")
    if not (msg_id and stamp and signatures):
        return False
    try:
        if abs((now if now is not None else time.time()) - float(stamp)) > tolerance_s:
            return False
        raw = secret[len("whsec_") :] if secret.startswith("whsec_") else secret
        key = base64.b64decode(raw + "=" * (-len(raw) % 4))
    except (ValueError, TypeError):
        return False
    body = payload.decode("utf-8") if isinstance(payload, (bytes, bytearray)) else (payload or "")
    expected = hmac.new(key, f"{msg_id}.{stamp}.{body}".encode("utf-8"), hashlib.sha256).digest()
    for versioned in signatures.split():
        version, _, signature = versioned.partition(",")
        if version != "v1" or not signature:
            continue
        try:
            given = base64.b64decode(signature + "=" * (-len(signature) % 4))
        except (ValueError, TypeError):
            continue
        if hmac.compare_digest(given, expected):
            return True
    return False


def sign(secret: str, msg_id: str, timestamp: int, payload: str) -> str:
    """The signature Recall would send. Used by the tests and the self-test."""
    raw = secret[len("whsec_") :] if secret.startswith("whsec_") else secret
    key = base64.b64decode(raw + "=" * (-len(raw) % 4))
    digest = hmac.new(key, f"{msg_id}.{timestamp}.{payload}".encode("utf-8"), hashlib.sha256).digest()
    return "v1," + base64.b64encode(digest).decode("ascii")


# ---------------------------------------------------------------------- inbound: parsing
@dataclass
class StatusEvent:
    event: str
    code: str
    state: Optional[str]
    bot_id: Optional[str]
    sub_code: Optional[str] = None
    meaning: Optional[str] = None
    metadata: dict = field(default_factory=dict)
    updated_at: Optional[str] = None


def parse_status_webhook(payload: Any) -> Optional[StatusEvent]:
    """A bot status webhook ({"event": "bot.in_waiting_room", "data": {"data": {...}, "bot": {...}}}).
    Returns None for anything that is not a bot status event."""
    if isinstance(payload, (bytes, bytearray, str)):
        try:
            payload = json.loads(payload)
        except ValueError:
            return None
    if not isinstance(payload, dict):
        return None
    event = str(payload.get("event") or "")
    if not event.startswith("bot."):
        return None
    data = payload.get("data") or {}
    inner = data.get("data") or {}
    bot = data.get("bot") or {}
    code = str(inner.get("code") or event.split(".", 1)[1])
    sub_code = inner.get("sub_code")
    return StatusEvent(event=event, code=code, state=STATUS_STATES.get(code), bot_id=bot.get("id"), sub_code=sub_code, meaning=SUB_CODE_MEANING.get(sub_code or ""), metadata=bot.get("metadata") or {}, updated_at=inner.get("updated_at"))


def status_from_bot(bot: dict) -> Optional[StatusEvent]:
    """The latest status in a Retrieve Bot response (the slow fallback when no webhook is configured)."""
    changes = bot.get("status_changes") or []
    if not changes:
        return None
    last = changes[-1]
    code = str(last.get("code") or "")
    sub_code = last.get("sub_code")
    return StatusEvent(event=f"bot.{code}", code=code, state=STATUS_STATES.get(code), bot_id=bot.get("id"), sub_code=sub_code, meaning=SUB_CODE_MEANING.get(sub_code or ""), metadata=bot.get("metadata") or {}, updated_at=last.get("created_at"))


@dataclass
class RealtimeEvent:
    kind: str  # join | leave | speech_on | speech_off | chat_message | update | other
    participant_id: Optional[str]
    name: Optional[str]
    is_host: bool = False
    text: Optional[str] = None
    at: Optional[str] = None
    bot_id: Optional[str] = None


def parse_realtime_event(payload: Any) -> Optional[RealtimeEvent]:
    """A realtime participant event ({"event": "participant_events.speech_on", "data": {"data":
    {"participant": {...}, "timestamp": {...}, "data": {...}}, "bot": {...}}})."""
    if isinstance(payload, (bytes, bytearray, str)):
        try:
            payload = json.loads(payload)
        except ValueError:
            return None
    if not isinstance(payload, dict):
        return None
    event = str(payload.get("event") or "")
    if not event.startswith("participant_events."):
        return None
    data = payload.get("data") or {}
    inner = data.get("data") or {}
    participant = inner.get("participant") or {}
    extra = inner.get("data") or {}
    stamp = inner.get("timestamp") or {}
    pid = participant.get("id")
    return RealtimeEvent(
        kind=event.split(".", 1)[1],
        participant_id=str(pid) if pid is not None else None,
        name=participant.get("name"),
        is_host=bool(participant.get("is_host")),
        text=extra.get("text") if isinstance(extra, dict) else None,
        at=stamp.get("absolute") if isinstance(stamp, dict) else None,
        bot_id=(data.get("bot") or {}).get("id"),
    )
