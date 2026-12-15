"""The voice service: one small web application.

Three kinds of caller reach it:
- the meeting bot provider, over the public address: the pages the bot shows (its camera tile, which carries
  the voice, the shared screen and the deck), the tile's own WebRTC offer and its log, the participant-event
  socket, status webhooks, and, with the fallback voice, the offer of Recall.ai's own voice client. Each is
  tied to one meeting by an unguessable token; nothing else is public;
- Horus itself (the horus-meet tools and the command line), over the control routes, which always
  require the control token because the same port is reachable through the tunnel;
- nobody else.

Nothing is stored here. The transcript and the records are written by the engagement side, which reads
each session's events.
"""

from __future__ import annotations

import asyncio
import gzip
import hmac
import ipaddress
import json
import os
import re
import sys
import threading
import time
from datetime import datetime
from typing import Any, Awaitable, Callable, Optional

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from . import __version__, recall
from .botpage import voice_page
from .brief import BriefError, MeetingBrief
from .config import VoiceSettings, voice_transport
from .delegation import DelegationError
from .presenter import PresenterError, idle_page, screen_page
from .session import TERMINAL, GateError, SessionError, SessionOptions, VoiceSession

PAGE_HEADERS = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer"}
_DECK_GZIP: dict[int, tuple[str, bytes]] = {}


def deck_gzip(html: str) -> bytes:
    """The deck page compressed once per deck (the latest few are kept)."""
    key = hash(html)
    cached = _DECK_GZIP.get(key)
    if cached is None or cached[0] is not html:
        if len(_DECK_GZIP) >= 4:
            _DECK_GZIP.clear()
        cached = _DECK_GZIP[key] = (html, gzip.compress(html.encode("utf-8"), 6))
    return cached[1]
KEEP_FINISHED_S = 3600.0


class ServiceError(Exception):
    def __init__(self, status: int, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.extra = extra


async def _default_pipeline(session: VoiceSession, settings: VoiceSettings, connection: Any, messages: Optional[list]) -> Any:
    from . import pipeline as realtime

    handle = realtime.build_for_connection(session, settings, connection, messages=messages)
    await session.attach_audio(handle)
    await handle.launch()  # the answer to the offer must not wait for the speech services to connect
    asyncio.ensure_future(watch_pipeline_start(session, handle))
    return handle


async def watch_pipeline_start(session: VoiceSession, handle: Any) -> None:
    """Report a pipeline that does not start. One whose link was replaced or hung up before it started has not
    failed: the bot's page replaces a link that does not come up in time, and in the first browser test of the page
    (15 Dec 2026) the replaced link's pipeline was reported as failed 25 s later, which would have ended a live test
    as if Horus could neither hear nor speak."""
    try:
        await handle.wait_started()
    except Exception as exc:
        if getattr(handle, "closed", False) or session.audio is not handle:
            return
        await session.notice("pipeline_failed", f"The audio pipeline did not start: {exc}", level="error")


def candidate_kinds(sdp: Optional[str]) -> str:
    """The kinds of network address an SDP offers for the audio (host, srflx, prflx, relay), never the
    addresses themselves: enough to tell why a link did not come up."""
    kinds: list[str] = []
    for proto, address, kind in re.findall(r"^a=candidate:\S+ \d+ (\S+) \d+ (\S+) \d+ typ (\S+)", sdp or "", re.M):
        label = kind
        if kind == "host":
            try:
                ip = ipaddress.ip_address(address)
                label = "host (local)" if ip.is_private or ip.is_link_local else "host (public)"
            except ValueError:  # a .local name standing in for a private address
                label = "host (local)"
        if proto.lower() != "udp":
            label += f" over {proto.lower()}"
        if label not in kinds:
            kinds.append(label)
    return ", ".join(kinds) or "none"


def _log(message: str) -> None:
    """One line in the service log (the realtime framework's own logging is kept to errors)."""
    print(f"{datetime.now().strftime('%H:%M:%S')} {message}", flush=True)


def _word(value: Any) -> str:
    """A label from the other side, safe for one log line."""
    return re.sub(r"[^A-Za-z0-9_.-]", "", str(value))[:40] or "?"


def message_kind(message: Any) -> str:
    """What kind of data-channel message this is, never its content: the RTVI type, the kind of signalling, or
    its plain form."""
    if isinstance(message, (bytes, bytearray, memoryview)):
        return "a binary message"
    if isinstance(message, str):
        try:
            message = json.loads(message)
        except ValueError:
            return "a text message"
    if not isinstance(message, dict):
        return f"a {_word(type(message).__name__)} message"
    inner = message.get("message")
    if message.get("type") == "signalling" and isinstance(inner, dict):
        if inner.get("type") == "trackStatus":
            index = inner.get("receiver_index")
            return f"signalling trackStatus (track {index if isinstance(index, int) else '?'} {'on' if inner.get('enabled') else 'off'})"
        return f"signalling {_word(inner.get('type'))}"
    return _word(message.get("type")) if message.get("type") else "an untyped message"


LINK_CLOSED = "the audio connection closed"
NEVER_CONNECTED_S = 45.0  # voice "page": after a reload, how long the page has to open the voice before Horus gives up

# What the bot's page may report (assets/voice-page.js), and the fields kept: kinds and numbers, never sound or words.
PAGE_EVENTS = frozenset(("page_loaded", "connecting", "connected", "ready", "interrupted", "lost", "connect_failed", "connect_timeout", "horus_audio", "horus_audio_stalled", "horus_audio_missing", "meeting_audio", "meeting_audio_slow", "meeting_audio_failed", "meeting_audio_ended", "playback_blocked", "service_error", "quality", "finished", "page_closed"))
PAGE_FIELDS = ("link", "t", "why", "failures", "error", "after_s", "outage_s", "route", "held_s", "state", "ice", "packets", "rate", "channels", "chrome", "span_s", "in_pps", "in_lost", "jitter_ms", "horus_level", "out_pps", "out_lost", "meeting_level", "rtt_ms")
PAGE_BODY_LIMIT = 64 * 1024


def page_value(value: Any) -> Any:
    """A value from the bot's page, safe for one log line and the session's events."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return max(-10**9, min(10**9, value))
    if isinstance(value, float):
        return round(max(-1e9, min(1e9, value)), 2) if value == value else None
    return re.sub(r"[^A-Za-z0-9 .,:'()/_-]", "", str(value))[:80]
STOP_GRACE_S = 20.0  # a stopping service started by `serve` ends by then, whatever is still running


def exit_after(grace_s: float) -> None:
    """End this process `grace_s` from now. A stopped service was found still running a quarter of an hour after
    its server closed, deaf to SIGTERM (15 Dec 2026): some WebRTC or speech task outlived the shutdown."""

    def _exit() -> None:
        time.sleep(grace_s)
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        finally:
            os._exit(0)

    threading.Thread(target=_exit, name="horus-voice-exit", daemon=True).start()


class LinkWatch:
    """What watch_link has seen of one audio link."""

    def __init__(self) -> None:
        self.pings = 0
        self.last_ping: Optional[float] = None
        self.ended = False
        self.quality: list[dict] = []  # link samples since the last quality line
        self.quality_before: Optional[dict] = None  # the sample that closed the last line

    def silent_for(self) -> Optional[float]:
        """Seconds since the bot's last keep-alive ping; None before the first."""
        return None if self.last_ping is None else time.monotonic() - self.last_ping

    def summary(self) -> str:
        if not self.pings:
            return "no keep-alive pings from the bot"
        return f"{self.pings} keep-alive ping{'' if self.pings == 1 else 's'} from the bot, the last {self.silent_for():.1f} s before"


def watch_link(session_id: str, connection: Any, on_hangup: Optional[Callable[[str], None]] = None) -> LinkWatch:
    """Record in the service log what crosses the audio link, as kinds and never words: each message either way,
    the link's states, and the bot's keep-alive pings (pipecat counts the link as live only while one arrives every
    3 s). The meeting bot gives no reason when it hangs up (15 Dec 2026): this is the record to read when it does.
    `on_hangup` hears of the bot's own hang-up (RTVI disconnect-bot), after which its side sends nothing more."""
    watch = LinkWatch()

    send = getattr(connection, "send_app_message", None)
    if callable(send):

        def send_app_message(message: Any) -> Any:
            _log(f"{session_id}: Horus sent {message_kind(message)}")
            return send(message)

        connection.send_app_message = send_app_message

    for change in ("connected", "disconnected", "failed"):

        async def _state(_connection: Any, change: str = change) -> None:
            _log(f"{session_id}: audio link {change}" + ("" if change == "connected" else f"; {watch.summary()}"))

        connection.event_handler(change)(_state)

    pc = getattr(connection, "pc", None)
    on = getattr(pc, "on", None)
    if not callable(on):
        return watch

    def _ice() -> None:
        _log(f"{session_id}: ICE {_word(getattr(pc, 'iceConnectionState', '?'))}")

    def _channel(channel: Any) -> None:
        _log(f"{session_id}: the bot opened a data channel")

        def _incoming(message: Any) -> None:
            if isinstance(message, str) and message.startswith("ping"):
                now = time.monotonic()
                if watch.last_ping is None:
                    _log(f"{session_id}: the bot's keep-alive pings started")
                elif now - watch.last_ping > 2.5:
                    _log(f"{session_id}: the bot's keep-alive pings resumed after a {now - watch.last_ping:.1f} s gap")
                watch.pings += 1
                watch.last_ping = now
                return
            kind = message_kind(message)
            _log(f"{session_id}: the bot sent {kind}" + (f"; {watch.summary()}" if kind == "disconnect-bot" else ""))
            if kind == "disconnect-bot" and on_hangup is not None:
                on_hangup("the meeting bot hung up its side of the audio")

        channel.on("message", _incoming)

    on("iceconnectionstatechange", _ice)
    on("datachannel", _channel)
    return watch


def link_sample(report: Any) -> dict:
    """The numbers worth logging from an aiortc stats report, never content: Horus's audio packets out, what the
    bot reports of them in its RTCP receiver reports (lost, jitter, round trip), and the bot's audio packets in."""
    sample: dict = {"at": time.monotonic()}
    stats = report.values() if hasattr(report, "values") else (report or [])
    for stat in stats:
        kind = getattr(stat, "type", None)
        if getattr(stat, "kind", "audio") != "audio":
            continue
        if kind == "outbound-rtp":
            sample["sent"], sample["sent_bytes"] = getattr(stat, "packetsSent", 0) or 0, getattr(stat, "bytesSent", 0) or 0
        elif kind == "remote-inbound-rtp":
            sample["lost"] = getattr(stat, "packetsLost", 0) or 0
            sample["jitter"] = getattr(stat, "jitter", None)
            sample["rtt"] = getattr(stat, "roundTripTime", None)
        elif kind == "inbound-rtp":
            sample["got"], sample["got_lost"] = getattr(stat, "packetsReceived", 0) or 0, getattr(stat, "packetsLost", 0) or 0
    return sample


LINE_LOSS_IN = 5.0  # per cent of the bot's packets lost on the way in that the room is told about
LINE_LOSS_OUT = 3.0  # per cent of Horus's packets lost on the way out


def line_loss(window: list[dict], before: Optional[dict] = None) -> tuple[float, float]:
    """Per cent of the bot's packets lost on their way to this machine, and of Horus's packets lost on their way to
    the bot, over the samples of the last few seconds."""
    if not window:
        return 0.0, 0.0
    first, last = before or window[0], window[-1]
    coming = going = 0.0
    if "got" in last:
        got = last["got"] - first.get("got", 0)
        lost = last.get("got_lost", 0) - first.get("got_lost", 0)
        coming = 100.0 * lost / (got + lost) if got + lost > 0 else 0.0
    if "lost" in last and "sent" in last:
        sent = last["sent"] - first.get("sent", 0)
        lost = last["lost"] - first["lost"] if "lost" in first else last["lost"]
        going = 100.0 * lost / sent if sent > 0 else 0.0
    return round(max(0.0, coming), 1), round(max(0.0, going), 1)


def quality_line(window: list[dict], before: Optional[dict] = None) -> str:
    """One service-log line from the link samples of the last few seconds."""
    if not window:
        return "no samples"
    first, last = before or window[0], window[-1]
    span = max(last["at"] - first["at"], 1e-3)
    parts = []
    if "sent" in last:
        rate = (last["sent"] - first.get("sent", 0)) / span
        kbit = (last["sent_bytes"] - first.get("sent_bytes", 0)) * 8 / span / 1000
        parts.append(f"Horus sent {rate:.0f} packets/s ({kbit:.0f} kbit/s)")
    if "lost" in last:
        lost = last["lost"] - first["lost"] if "lost" in first else last["lost"]
        bits = [f"the bot reports {lost} lost ({last['lost']} in all)"]
        jitters = [x["jitter"] for x in window if x.get("jitter") is not None]
        if jitters:
            bits.append(f"jitter up to {max(jitters) * 1000:.0f} ms")
        rtts = [x["rtt"] for x in window if x.get("rtt") is not None]
        if rtts:
            bits.append(f"round trip {rtts[-1] * 1000:.0f} ms (up to {max(rtts) * 1000:.0f})")
        parts.append(", ".join(bits))
    else:
        parts.append("no receiver report from the bot")
    if "got" in last:
        rate = (last["got"] - first.get("got", 0)) / span
        parts.append(f"from the bot {rate:.0f} packets/s, {last['got_lost'] - first.get('got_lost', 0)} lost")
    lags = [x["lag"] for x in window if x.get("lag") is not None]
    if lags:
        parts.append(f"this process late by up to {max(lags) * 1000:.0f} ms")
    return "; ".join(parts) + f" (over {span:.0f} s)"


def _default_connection(ice_servers: Optional[list]) -> Any:
    from pipecat.transports.smallwebrtc.connection import IceServer, SmallWebRTCConnection

    from .pipeline import set_voice_bitrate

    set_voice_bitrate()
    servers = [IceServer(urls=s["urls"], username=s.get("username") or "", credential=s.get("credential") or "") for s in ice_servers] if ice_servers else None
    return SmallWebRTCConnection(ice_servers=servers)


class VoiceService:
    """The sessions of this process and everything the routes need."""

    def __init__(
        self,
        settings: VoiceSettings,
        *,
        bot: Any = None,
        pipeline_factory: Optional[Callable[..., Awaitable[Any]]] = None,
        connection_factory: Optional[Callable[[Optional[list]], Any]] = None,
        control_token: Optional[str] = None,
        watch_interval_s: float = 10.0,
        idle_exit_s: Optional[float] = None,
        link_silence_s: float = 10.0,
        audio_wait_s: tuple = (2.0, 15.0, 45.0),
        quality_every_s: float = 1.0,
        quality_log_s: float = 5.0,
    ) -> None:
        self.settings = settings
        self._bot = bot
        self._injected_bot = bot is not None
        self._pipeline_factory = pipeline_factory or _default_pipeline
        self._connection_factory = connection_factory or _default_connection
        self.control_token = control_token or settings.resolve_control_token(create=True)
        self.watch_interval_s = watch_interval_s
        self.idle_exit_s = idle_exit_s
        self.link_silence_s = link_silence_s  # no keep-alive ping for this long: the bot's side of the link is gone
        self.audio_wait_s = audio_wait_s  # status reads after a drop; the first is followed by a reconnect request
        self.quality_every_s = quality_every_s  # how often the audio link's numbers are read
        self.quality_log_s = quality_log_s  # how often they are written to the service log
        self.sessions: dict[str, VoiceSession] = {}
        self.by_token: dict[str, VoiceSession] = {}
        self.by_stage: dict[str, VoiceSession] = {}
        self.connections: dict[str, Any] = {}
        self.link_enders: dict[str, Callable[[str], Awaitable[None]]] = {}  # ends the current link of a session
        self.locks: dict[str, asyncio.Lock] = {}
        self.finished_at: dict[str, float] = {}
        self.tasks: set[asyncio.Task] = set()
        self.started = time.monotonic()
        self.last_activity = time.monotonic()
        self.server: Any = None  # the uvicorn server, when run by `serve`
        self.exit_grace_s: Optional[float] = None  # set by `serve`: once stopping, the process ends this long after
        self._exit_armed = False

    # ------------------------------------------------------------------ helpers
    def _spawn(self, coro: Awaitable[Any]) -> asyncio.Task:
        task = asyncio.ensure_future(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    def stop(self) -> None:
        """Ask the server that `serve` started to stop, and make sure the process then ends."""
        if self.server is not None:
            self.server.should_exit = True
        self.arm_exit()

    def arm_exit(self) -> None:
        if self.exit_grace_s is not None and not self._exit_armed:
            self._exit_armed = True
            exit_after(self.exit_grace_s)

    def bot(self) -> Any:
        if self._bot is None:
            self._bot = recall.RecallClient(self.settings.recall_api_key or "", self.settings.recall_region)
        return self._bot

    def active(self) -> list[VoiceSession]:
        return [s for s in self.sessions.values() if s.state not in TERMINAL]

    def get(self, session_id: str) -> VoiceSession:
        session = self.sessions.get(session_id)
        if session is None:
            raise ServiceError(404, f"no voice session {session_id!r} on this service (it may have restarted)")
        return session

    def readiness(self, language: Optional[str] = None) -> dict:
        missing = [] if self._injected_bot else self.settings.missing_for_meeting()
        if not self._injected_bot:
            voice = self.settings.missing_voice(language or "ar")
            if voice:
                missing.append(voice)
        return {"ready": not missing, "missing": [{"name": name, "fix": fix} for name, fix in missing], "status_updates": "webhook" if self.settings.recall_webhook_secret else "audio connection and occasional status reads", "version": __version__}

    def _sweep(self) -> None:
        now = time.monotonic()
        for sid, session in list(self.sessions.items()):
            if session.state in TERMINAL:
                done = self.finished_at.setdefault(sid, now)
                if now - done > KEEP_FINISHED_S:
                    self.sessions.pop(sid, None)
                    self.by_token.pop(session.token, None)
                    self.by_stage.pop(session.presenter.token, None)
                    self.connections.pop(sid, None)
                    self.link_enders.pop(sid, None)
                    self.locks.pop(sid, None)
                    self.finished_at.pop(sid, None)

    # ------------------------------------------------------------------ sessions
    async def create_session(self, body: dict) -> dict:
        self._sweep()
        try:
            brief = MeetingBrief.from_dict(body.get("brief") or {})
            brief.validate()
        except BriefError as exc:
            raise ServiceError(422, str(exc), gate=True) from exc
        meeting_url = str(body.get("meeting_url") or "").strip()
        if not meeting_url.lower().startswith("https://"):
            raise ServiceError(422, "meeting_url must be the https link of the meeting")
        for existing in self.active():
            if existing.meeting_id == brief.meeting_id:
                return {**existing.status(), "already": True}
        busy = self.active()
        if len(busy) >= self.settings.max_meetings:
            held = ", ".join(s.meeting_id for s in busy)
            raise ServiceError(409, f"Horus is already in {held} and this service holds {self.settings.max_meetings} meeting at a time (HORUS_VOICE_MAX_MEETINGS). Hold this meeting after that one ends, or let a person lead it.", busy=[s.meeting_id for s in busy])
        ready = self.readiness(brief.language)
        if not ready["ready"]:
            raise ServiceError(503, "the voice service is not configured: " + "; ".join(f"{m['name']} ({m['fix']})" for m in ready["missing"]), missing=ready["missing"])
        raw = body.get("options") or {}
        options = SessionOptions(voice=self.settings.voice_transport)
        for name in ("delegation_timeout_s", "waiting_room_timeout_s", "auto_disclose", "camera_tile", "presence_wait_s", "empty_room_wait_s", "empty_room_leave_s", "audio_restarts", "stable_link_s", "voice", "page_return_s", "page_first_s", "audio_lost_notice_s", "present_quiet_s", "deck_shown_wait_s", "interview_quiet_s", "intro_quiet_s", "intro_wait_s", "answer_wait_s", "reply_wait_s", "quiet_prompts"):
            if raw.get(name) is not None:
                setattr(options, name, type(getattr(options, name))(raw[name]))
        options.voice = voice_transport(options.voice)
        session = VoiceSession(brief, meeting_url=meeting_url, public_url=self.settings.public_url or "", bot_name=str(body.get("bot_name") or self.settings.bot_name), bot=self.bot(), options=options)
        # Registered before the bot is requested: the provider can send the audio offer before it returns the bot id.
        self.sessions[session.id] = session
        self.by_token[session.token] = session
        self.by_stage[session.presenter.token] = session
        self.locks[session.id] = asyncio.Lock()
        deck = body.get("deck")
        try:
            if deck:
                await session.load_deck(deck.get("html") or "", deck.get("notes"), deck.get("title"))
            await session.join()
        except PresenterError as exc:
            await session._finish("failed", detail=str(exc))
            raise ServiceError(422, str(exc)) from exc
        except recall.RecallError as exc:
            raise ServiceError(502, str(exc)) from exc
        if not self.settings.recall_webhook_secret:
            self._spawn(self._watch_until_in_call(session))
        if session.options.voice == "page":
            self._spawn(self._watch_page_start(session))
        return session.status()

    async def _read_status(self, session: VoiceSession) -> None:
        if not session.bot_id or session.state in TERMINAL:
            return
        try:
            event = recall.status_from_bot(await self.bot().get_bot(session.bot_id))
        except Exception:
            return
        if event is not None:
            await session.on_bot_status(event.state, event.code, event.sub_code, event.meaning, event.updated_at)

    async def _watch_until_in_call(self, session: VoiceSession) -> None:
        """Without a status webhook, read the bot's status now and then while it waits to be admitted,
        so that a refused or timed-out admission is noticed. Stops as soon as the bot is in the call."""
        deadline = time.monotonic() + session.options.waiting_room_timeout_s + 120
        while session.state in ("created", "joining", "waiting_room") and time.monotonic() < deadline:
            await asyncio.sleep(self.watch_interval_s)
            await self._read_status(session)

    async def _after_audio_closed(self, session: VoiceSession, at_once: bool = False) -> None:
        """The audio connection closed: one or two status reads tell a dropped connection from an ended meeting.
        While the bot is still in the call, Horus asks it once to reconnect the voice. A later drop has its own watch.
        `at_once` (the bot hung up, or its keep-alive stopped) skips the first wait: the fifth live test was silent
        for 6 s, 2 of them spent waiting (15 Dec 2026). With voice "page" the page reconnects by itself instead."""
        if session.options.voice == "page":
            await self._after_page_lost(session)
            return
        drops = session.audio_drops
        for n, delay in enumerate(self.audio_wait_s):
            await asyncio.sleep(0.0 if at_once and n == 0 else delay)
            if session.state in TERMINAL or session.audio_connected or session.audio_drops != drops:
                return
            await self._read_status(session)
            if n == 0:
                outcome = await self._restart_audio(session)
                if outcome == "used_up" and session.state not in TERMINAL and not session.audio_connected:
                    # No reconnect is left: say so now, not after a minute of silence (the sixth live test, 15 Dec 2026).
                    await session.notice("audio_not_restored", f"The meeting bot dropped the voice again, and Horus has used the {session.options.audio_restarts} reconnects it may ask for in a meeting. Horus cannot hear or speak: leave the meeting and follow up in writing.", level="error")
                    return
        if session.state not in TERMINAL and not session.audio_connected and session.audio_ever_connected and not self._injected_bot:
            await session.notice("audio_not_restored", "The audio connection has been down for a minute and the meeting bot has not reported that the meeting ended. Leave the meeting and follow up in writing.", level="error")

    async def _restart_audio(self, session: VoiceSession) -> str:
        """Recall.ai does not reconnect a voice its side dropped; its log says to "replace the audio source to
        retry". Horus does that itself while the bot is in the call, up to SessionOptions.audio_restarts times a
        meeting; a drop after a link that had held for stable_link_s does not count, so a long meeting survives an
        occasional drop while a link that keeps failing is given up. The new connection carries the conversation
        over, and a disclosure that was cut is said again. Returns asked, used_up, failed or skipped."""
        if session.state in TERMINAL or session.state == "closing" or session.audio_connected or not session.audio_ever_connected or not session.bot_id:
            return "skipped"
        held = session.last_link_s is not None and session.last_link_s >= session.options.stable_link_s
        if not held and session.audio_restarts >= session.options.audio_restarts:
            return "used_up"
        if not held:
            session.audio_restarts += 1
        try:
            await self.bot().restart_audio(session.bot_id, session.public_url, session.token)
        except Exception as exc:
            await session.notice("audio_restart_failed", f"Horus could not ask the meeting bot to reconnect the voice: {exc}", level="error")
            return "failed"
        if held and session.last_link_s is not None:
            count = "not counted: the link had held for " + (f"{session.last_link_s / 60:.0f} minutes" if session.last_link_s >= 120 else f"{session.last_link_s:.0f} s")
        else:
            count = f"{session.audio_restarts} of {session.options.audio_restarts}"
        await session.notice("audio_restart", f"The meeting bot dropped the voice; Horus asked it to reconnect ({count}).", level="warning")
        return "asked"

    async def _after_page_lost(self, session: VoiceSession) -> None:
        """Voice "page": the page opens a new link by itself, usually within a second or two. If it has not within
        page_return_s, the page itself has stopped answering, and Horus reloads it in the bot; if the voice is still down
        after that, the slow tier is told. A link that never came up is the business of _watch_page_start."""
        if not session.audio_ever_connected:
            return
        drops = session.audio_drops
        await asyncio.sleep(session.options.page_return_s)
        if session.state in TERMINAL or session.audio_connected or session.audio_drops != drops:
            return
        await self._read_status(session)  # the meeting may have ended
        if session.state in TERMINAL or session.audio_connected:
            return
        outcome = await self._reload_page(session, f"the voice dropped and the bot's page did not reconnect it within {session.options.page_return_s:.0f} s")
        if outcome == "used_up":
            await session.notice("audio_not_restored", f"The voice dropped again, and Horus has reloaded its page in the meeting bot the {session.options.audio_restarts} times it may in a meeting. Horus cannot hear or speak: leave the meeting and follow up in writing.", level="error")
            return
        await asyncio.sleep(NEVER_CONNECTED_S)
        if session.state not in TERMINAL and not session.audio_connected and session.audio_drops == drops and not self._injected_bot:
            await session.notice("audio_not_restored", "The voice has been down for a minute and the meeting bot has not reported that the meeting ended. Leave the meeting and follow up in writing.", level="error")

    async def _watch_page_start(self, session: VoiceSession) -> None:
        """Voice "page": once the bot is in the call, its page has page_first_s to open the voice. If it has not, Horus
        reloads the page once; if the voice still does not come, the slow tier is told Horus cannot hear or speak."""
        deadline = time.monotonic() + session.options.waiting_room_timeout_s + 180
        while session.state in ("created", "joining", "waiting_room") and not session.audio_ever_connected and time.monotonic() < deadline:
            await asyncio.sleep(1.0)
        for wait, last in ((session.options.page_first_s, False), (NEVER_CONNECTED_S, True)):
            until = time.monotonic() + wait
            while time.monotonic() < until:
                if session.audio_ever_connected or session.state in TERMINAL or session.state == "closing":
                    return
                await asyncio.sleep(0.5)
            if last:
                await session.notice("audio_never_connected", f"Horus's page in the meeting bot has not opened the voice ({session.audio_link or 'no offer from the page'}). Horus cannot hear or speak in this meeting: leave it and follow up in writing. If this happens again on this network, set a TURN relay in HORUS_VOICE_ICE_SERVERS.", level="error")
                return
            await self._reload_page(session, f"the bot's page had not opened the voice {wait:.0f} s after the bot joined the call")

    async def _reload_page(self, session: VoiceSession, why: str) -> str:
        """Load Horus's page in the bot again, counted like a reconnect of the fallback voice. Returns asked, used_up,
        failed or skipped."""
        if session.state in TERMINAL or session.state == "closing" or session.audio_connected or not session.bot_id:
            return "skipped"
        held = session.last_link_s is not None and session.last_link_s >= session.options.stable_link_s
        if not held and session.audio_restarts >= session.options.audio_restarts:
            return "used_up"
        if not held:
            session.audio_restarts += 1
        try:
            await self.bot().restart_camera(session.bot_id, session.presenter.camera_url(session.public_url))
        except Exception as exc:
            await session.notice("audio_restart_failed", f"Horus could not reload its page in the meeting bot: {exc}", level="error")
            return "failed"
        count = "not counted: the link had held for a while" if held else f"{session.audio_restarts} of {session.options.audio_restarts}"
        _log(f"{session.id}: reloaded the bot's page ({why})")
        await session.notice("audio_restart", f"{why[0].upper()}{why[1:]}; Horus reloaded its page in the meeting bot ({count}).", level="warning")
        return "asked"

    async def _retire_audio(self, session: VoiceSession, audio: Any) -> None:
        """The pipeline of a link that dropped stops at once. Until the sixth live test it ran on until a reconnect
        replaced it; with no reconnect left it moved a slide and narrated into the dead link, and its words went into
        the transcript as said (15 Dec 2026)."""
        await asyncio.sleep(0)
        if session.audio is audio and not session.audio_connected:
            try:
                await audio.close()
            except Exception:
                pass

    async def _watch_quality(self, session: VoiceSession, link: Any, watch: LinkWatch) -> None:
        """Every few seconds, write how the audio link is doing: Horus's packets out, what the bot reports of them
        (lost, jitter, round trip), the bot's packets in, and how late this process's own event loop runs. The bot
        hangs up without a reason (15 Dec 2026): these say whether the network or this machine was struggling."""
        pc = getattr(link, "pc", None)
        if not callable(getattr(pc, "getStats", None)):
            return
        logged = time.monotonic()
        while self.connections.get(session.id) is link and session.state not in TERMINAL and not watch.ended:
            started = time.monotonic()
            await asyncio.sleep(self.quality_every_s)
            lag = max(0.0, time.monotonic() - started - self.quality_every_s)
            if watch.ended:
                return
            try:
                sample = link_sample(await pc.getStats())
            except Exception:
                continue
            sample["lag"] = lag
            watch.quality.append(sample)
            if time.monotonic() - logged >= self.quality_log_s:
                _log(f"{session.id}: link quality: {quality_line(watch.quality, watch.quality_before)}")
                coming, going = line_loss(watch.quality, watch.quality_before)
                watch.quality_before, watch.quality, logged = watch.quality[-1], [], time.monotonic()
                if coming >= LINE_LOSS_IN or going >= LINE_LOSS_OUT:
                    await session.on_line_loss(coming, going)

    async def _drop_link(self, session: VoiceSession, link: Any, reason: str, link_ended: Callable[[str], Awaitable[None]]) -> None:
        """The bot's side of the audio is gone: end this side now, rather than when the network check gives up
        about 30 s later (the fourth live test, 15 Dec 2026), so the session knows at once."""
        from .pipeline import hang_up

        if self.connections.get(session.id) is not link:
            return
        await link_ended(reason)
        await hang_up(link)

    async def _watch_pings(self, session: VoiceSession, link: Any, watch: LinkWatch, link_ended: Callable[[str], Awaitable[None]]) -> None:
        """The bot pings every second over the data channel. Pings that stop mean its side is gone even when nothing
        says so: the second and fourth live tests' bots vanished without closing the link (15 Dec 2026)."""
        while self.connections.get(session.id) is link and session.state not in TERMINAL and not watch.ended:
            await asyncio.sleep(min(1.0, self.link_silence_s / 4))
            silent = watch.silent_for()
            if not watch.ended and silent is not None and silent >= self.link_silence_s:
                _log(f"{session.id}: the bot's keep-alive pings stopped {silent:.0f} s ago")
                await self._drop_link(session, link, f"the meeting bot's keep-alive stopped {silent:.0f} s ago", link_ended)
                return

    # ------------------------------------------------------------------ the audio offer
    async def offer(self, data: dict) -> dict:
        """The offer of Recall.ai's own voice client (voice "recall"), with the session token in requestData."""
        request_data = data.get("requestData") or data.get("request_data") or {}
        token = request_data.get("session_token") if isinstance(request_data, dict) else None
        session = self.by_token.get(token or "")
        if session is None or session.state in TERMINAL:
            raise ServiceError(403, "unknown or finished session")
        if session.options.voice == "page":
            raise ServiceError(409, "this meeting's voice runs in Horus's own page in the meeting bot")
        sdp, kind = data.get("sdp"), data.get("type")
        if not sdp or not kind:
            raise ServiceError(400, "an offer needs sdp and type")
        async with self.locks[session.id]:
            connection = self.connections.get(session.id)
            pc_id = data.get("pc_id")
            if connection is not None and pc_id and getattr(connection, "pc_id", None) == pc_id:
                await connection.renegotiate(sdp=sdp, type=kind, restart_pc=bool(data.get("restart_pc")))
                return connection.get_answer()
            if connection is not None and session.audio_connected:
                raise ServiceError(409, "this session already has a live audio connection")
            return await self._open_link(session, sdp, kind, offered_by="the bot")

    async def page_offer(self, session: VoiceSession, data: dict) -> dict:
        """The offer of Horus's own page in the bot (voice "page"). A new offer always replaces the link before it:
        the page sends one only once it has given that link up, and it opens it again without limit. 410 tells the
        page that the meeting is over, and it stops."""
        if session.state in TERMINAL or session.state == "closing" or session._closing:
            raise ServiceError(410, "the meeting has ended")
        if session.options.voice != "page":
            raise ServiceError(409, "this meeting's voice runs in Recall.ai's own voice client")
        sdp, kind = data.get("sdp"), data.get("type")
        if not isinstance(sdp, str) or not sdp or kind != "offer":
            raise ServiceError(400, "an offer needs sdp and type")
        async with self.locks[session.id]:
            if session.state in TERMINAL or session._closing:
                raise ServiceError(410, "the meeting has ended")
            old = self.connections.get(session.id)
            if old is not None:
                ender = self.link_enders.get(session.id)
                if ender is not None:
                    await ender(f"the bot's page opened link {page_value(data.get('link'))} ({page_value(data.get('why') or 'no reason given')})")
                self._spawn(self._hang_up_old(old))
            return await self._open_link(session, sdp, kind, offered_by=f"the bot's page (link {page_value(data.get('link'))})")

    async def _hang_up_old(self, connection: Any) -> None:
        """End a link the page has given up (the page has closed its side already)."""
        try:
            from .pipeline import hang_up

            await hang_up(connection)
        except Exception:
            pass

    async def page_log(self, session: VoiceSession, data: dict) -> dict:
        """What the bot's page reports of its links: one line each in the service log, and, all but the link numbers
        of every few seconds, an event of the session."""
        events = data.get("events")
        if not isinstance(events, list):
            raise ServiceError(400, "a page log needs events")
        kept = 0
        for item in events[:20]:
            if not isinstance(item, dict) or item.get("kind") not in PAGE_EVENTS:
                continue
            kind = item["kind"]
            fields = {name: page_value(item[name]) for name in PAGE_FIELDS if item.get(name) is not None}
            link = fields.pop("link", "?")
            fields.pop("t", None)
            details = ", ".join(f"{name} {value}" for name, value in fields.items())
            _log(f"{session.id}: page link {link}: {kind.replace('_', ' ')}" + (f" ({details})" if details else ""))
            if kind != "quality" and session.state not in TERMINAL:
                await session.emit("page", what=kind, link=link, **fields)
            kept += 1
        return {"ok": True, "kept": kept}

    async def _open_link(self, session: VoiceSession, sdp: str, kind: str, *, offered_by: str) -> dict:
        """Answer an offer with a new link and an audio pipeline on it, carrying the conversation over from the link
        before, if any. Called with the session's lock held."""
        previous = session.audio
        messages = previous.messages() if previous is not None and hasattr(previous, "messages") else None
        connection = self._connection_factory(self.settings.webrtc_ice_servers())
        await connection.initialize(sdp=sdp, type=kind)
        self.connections[session.id] = connection
        session.audio_link = f"{offered_by} offered {candidate_kinds(sdp)}; this machine answered {candidate_kinds((connection.get_answer() or {}).get('sdp'))}"
        _log(f"{session.id}: audio offer answered ({session.audio_link})")

        link = connection

        async def link_ended(reason: str) -> None:
            if watch.ended or self.connections.get(session.id) is not link:
                return
            watch.ended = True
            why = "" if reason == LINK_CLOSED else f" ({reason})"
            _log(f"{session.id}: audio link closed" + ("" if session.audio_ever_connected else " without ever connecting") + f"{why}; {watch.summary()}")
            if watch.quality:
                _log(f"{session.id}: link quality in its last seconds: {quality_line(watch.quality, watch.quality_before)}")
                watch.quality = []
            await session.on_audio_disconnected(reason)
            if session.audio is not None and session.audio_ever_connected:
                self._spawn(self._retire_audio(session, session.audio))
            if not session.audio_ever_connected and session.state not in TERMINAL and session.state != "closing" and session.options.voice != "page":
                await session.notice("audio_never_connected", f"The audio link to the meeting bot never connected: the bot and this machine could not reach each other over WebRTC ({session.audio_link}). Horus cannot hear or speak in this meeting: leave it and follow up in writing. If this happens again on this network, set a TURN relay in HORUS_VOICE_ICE_SERVERS.", level="error")
            self._spawn(self._after_audio_closed(session, at_once=reason != LINK_CLOSED))

        watch = watch_link(session.id, link, on_hangup=lambda reason: self._spawn(self._drop_link(session, link, reason, link_ended)))
        self.link_enders[session.id] = link_ended

        @link.event_handler("closed")
        async def _closed(_connection: Any) -> None:
            await link_ended(LINK_CLOSED)

        self._spawn(self._watch_pings(session, link, watch, link_ended))
        self._spawn(self._watch_quality(session, link, watch))

        try:
            await self._pipeline_factory(session, self.settings, connection, messages)
        except Exception as exc:
            self.connections.pop(session.id, None)
            await session.notice("pipeline_failed", f"The audio pipeline could not start: {exc}", level="error")
            raise ServiceError(500, "the audio pipeline could not start") from exc
        answer = connection.get_answer()
        if answer is None:
            raise ServiceError(500, "no answer to the audio offer")
        return answer

    # ------------------------------------------------------------------ control actions
    async def act(self, session: VoiceSession, action: str, body: dict) -> dict:
        if action == "say":
            return await session.say(str(body.get("text") or ""), interruptible=bool(body.get("interruptible", True)))
        if action == "note":
            return await session.brief_fast_tier(body.get("note"), body.get("facts"), respond=bool(body.get("respond")), people=body.get("people"))
        if action == "disclose":
            return await session.disclose()
        if action == "consent":
            if "granted" not in body:
                raise ServiceError(400, "consent needs granted true or false")
            return await session.record_consent(bool(body["granted"]), body.get("given_by"), body.get("quote"))
        if action == "answer":
            return await session.answer(str(body.get("id") or ""), str(body.get("text") or ""))
        if action == "mode":
            result: dict = {}
            if body.get("language"):
                result.update(await session.set_language(str(body["language"])))
            if body.get("mode"):
                result.update(await session.set_mode(str(body["mode"])))
            if "paused" in body:
                result.update(await session.pause(bool(body["paused"])))
            return result or {"mode": session.mode, "language": session.language, "paused": session.paused}
        if action == "deck":
            return await session.load_deck(str(body.get("html") or ""), body.get("notes"), body.get("title"))
        if action == "present":
            what = str(body.get("action") or "start")
            if what == "start":
                return await session.present_start(int(body.get("slide") or 1))
            if what == "stop":
                return await session.present_stop()
            if what == "goto":
                return await session.goto_slide(body.get("slide") or "next", by="backstage", narrate=bool(body.get("narrate", True)))
            raise ServiceError(400, "present action must be start, stop or goto")
        if action == "chat":
            return await session.chat(str(body.get("text") or ""))
        if action == "mark":
            return await session.mark(str(body.get("label") or "other"), body.get("note"), by="backstage")
        if action == "leave":
            return await session.leave(body.get("closing_text"), reason=str(body.get("reason") or "completed"))
        raise ServiceError(404, f"unknown action {action!r}")

    async def close(self) -> None:
        for session in self.active():
            try:
                await session.leave(None, reason="service_stopped")
            except Exception:
                pass
        for task in list(self.tasks):
            task.cancel()
        if self._bot is not None and hasattr(self._bot, "aclose"):
            try:
                await self._bot.aclose()
            except Exception:
                pass


# ---------------------------------------------------------------------- the web application
def _json(payload: Any, status: int = 200, headers: Optional[dict] = None) -> JSONResponse:
    return JSONResponse(json.loads(json.dumps(payload, default=str, ensure_ascii=False)), status_code=status, headers={"Cache-Control": "no-store", **(headers or {})})


def _iso_to_epoch(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def create_app(service: VoiceService) -> Starlette:
    def authorised(request: Request) -> bool:
        header = request.headers.get("authorization") or ""
        given = header[7:].strip() if header.lower().startswith("bearer ") else ""
        return bool(given) and hmac.compare_digest(given.encode(), service.control_token.encode())

    def guarded(handler: Callable[[Request], Awaitable[Response]]) -> Callable[[Request], Awaitable[Response]]:
        async def wrapped(request: Request) -> Response:
            if not authorised(request):
                return _json({"error": "unauthorised", "message": "the control routes need the Horus voice control token"}, 401)
            service.last_activity = time.monotonic()
            try:
                return await handler(request)
            except ServiceError as exc:
                return _json({"error": "refused", "message": str(exc), **exc.extra}, exc.status)
            except GateError as exc:
                return _json({"error": "gate", "message": str(exc), "gate": True}, 409)
            except (SessionError, DelegationError, PresenterError, BriefError, ValueError) as exc:
                return _json({"error": type(exc).__name__, "message": str(exc)}, 400)
            except recall.RecallError as exc:
                return _json({"error": "meeting_bot", "message": str(exc)}, 502)

        return wrapped

    async def body_of(request: Request) -> dict:
        raw = await request.body()
        if not raw:
            return {}
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise ServiceError(400, "the request body is not JSON") from exc
        if not isinstance(data, dict):
            raise ServiceError(400, "the request body must be a JSON object")
        return data

    # ---- public -----------------------------------------------------------------------------
    async def health(_request: Request) -> Response:
        return _json({"ok": True, "service": "horus-voice", "version": __version__})

    async def offer(request: Request) -> Response:
        try:
            return _json(await service.offer(await body_of(request)))
        except ServiceError as exc:
            return _json({"error": "refused", "message": str(exc)}, exc.status)

    async def webhook(request: Request) -> Response:
        secret = service.settings.recall_webhook_secret
        if not secret:
            return _json({"error": "not_configured", "message": "status webhooks are not configured on this service"}, 503)
        raw = await request.body()
        if not recall.verify_signature(secret, request.headers, raw):
            return _json({"error": "bad_signature"}, 401)
        event = recall.parse_status_webhook(raw)
        if event is not None:
            session = service.sessions.get(str(event.metadata.get("horus_session") or ""))
            if session is None and event.bot_id:
                session = next((s for s in service.sessions.values() if s.bot_id == event.bot_id), None)
            if session is not None:
                await session.on_bot_status(event.state, event.code, event.sub_code, event.meaning, event.updated_at)
        return _json({"ok": True})

    async def realtime(websocket: WebSocket) -> None:
        session = service.by_token.get(websocket.query_params.get("token") or "")
        secret = service.settings.recall_webhook_secret
        signed = any(h in websocket.headers for h in ("webhook-signature", "svix-signature"))
        if session is None or session.state in TERMINAL or (secret and signed and not recall.verify_signature(secret, websocket.headers, "")):
            await websocket.close(code=4401)
            return
        await websocket.accept()
        session.realtime_connected = True
        try:
            while True:
                event = recall.parse_realtime_event(await websocket.receive_text())
                if event is not None:
                    await session.on_participant(event.kind, event.participant_id, event.name, event.is_host, event.text, _iso_to_epoch(event.at))
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            session.realtime_connected = False

    def staged(request: Request) -> VoiceSession:
        session = service.by_stage.get(request.path_params["token"])
        if session is None:
            raise ServiceError(404, "not found")
        return session

    async def camera(request: Request) -> Response:
        """The bot's camera tile: with voice "page" Horus's own page, which also carries the voice."""
        try:
            session = staged(request)
        except ServiceError:
            return Response(status_code=404)
        if session.options.voice == "page":
            return HTMLResponse(voice_page(session.language, service.settings.webrtc_ice_servers()), headers=PAGE_HEADERS)
        return HTMLResponse(idle_page(), headers=PAGE_HEADERS)

    async def screen(request: Request) -> Response:
        try:
            session = staged(request)
        except ServiceError:
            return Response(status_code=404)
        return HTMLResponse(screen_page(session.language), headers=PAGE_HEADERS)

    async def page_body(request: Request) -> dict:
        raw = await request.body()
        if len(raw) > PAGE_BODY_LIMIT:
            raise ServiceError(413, "too large")
        try:
            data = json.loads(raw or b"{}")
        except ValueError as exc:
            raise ServiceError(400, "the request body is not JSON") from exc
        if not isinstance(data, dict):
            raise ServiceError(400, "the request body must be a JSON object")
        return data

    async def voice_offer(request: Request) -> Response:
        """The bot's page opens its voice link here. An unknown token is answered as a finished meeting (410), so that
        a page left over from an earlier meeting, or one this service no longer knows, stops."""
        session = service.by_stage.get(request.path_params["token"])
        if session is None:
            return _json({"error": "gone", "message": "the meeting has ended"}, 410)
        service.last_activity = time.monotonic()
        try:
            return _json(await service.page_offer(session, await page_body(request)), headers=PAGE_HEADERS)
        except ServiceError as exc:
            return _json({"error": "refused", "message": str(exc)}, exc.status, headers=PAGE_HEADERS)
        except Exception as exc:  # the page tries again; the reason goes to the service log, not to the page
            _log(f"{session.id}: the page's offer failed: {type(exc).__name__}: {exc}")
            return _json({"error": "failed", "message": "the offer could not be answered"}, 500, headers=PAGE_HEADERS)

    async def voice_log(request: Request) -> Response:
        session = service.by_stage.get(request.path_params["token"])
        if session is None:
            return _json({"error": "gone"}, 410)
        try:
            return _json(await service.page_log(session, await page_body(request)), headers=PAGE_HEADERS)
        except ServiceError as exc:
            return _json({"error": "refused", "message": str(exc)}, exc.status, headers=PAGE_HEADERS)

    async def deck(request: Request) -> Response:
        try:
            session = staged(request)
        except ServiceError:
            return Response(status_code=404)
        deck = session.presenter.deck
        if deck is None:
            return Response(status_code=404)
        if "gzip" in (request.headers.get("accept-encoding") or "").lower():
            # The bot fetches the deck through the host's upload, which also carries the voice: a third less to send.
            return Response(deck_gzip(deck.html), media_type="text/html; charset=utf-8", headers={**PAGE_HEADERS, "Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
        return HTMLResponse(deck.html, headers={**PAGE_HEADERS, "Vary": "Accept-Encoding"})

    async def stage_state(request: Request) -> Response:
        try:
            session = staged(request)
        except ServiceError:
            return Response(status_code=404)
        return _json(session.presenter.page_state())

    async def stage_shown(request: Request) -> Response:
        """The shared page has the deck on its screen. Horus waits for this before it presents (the tenth live test)."""
        try:
            session = staged(request)
        except ServiceError:
            return Response(status_code=404)
        try:
            version = int(request.query_params.get("v") or "")
        except ValueError:
            return Response(status_code=400)
        session.presenter.mark_shown(version)
        return Response(status_code=204, headers=PAGE_HEADERS)

    async def stage_events(request: Request) -> Response:
        try:
            session = staged(request)
        except ServiceError:
            return Response(status_code=404)
        presenter = session.presenter

        async def stream():
            queue = presenter.subscribe()
            try:
                yield f"data: {json.dumps(presenter.page_state())}\n\n"
                while session.state not in TERMINAL:
                    try:
                        state = await asyncio.wait_for(queue.get(), timeout=15)
                        yield f"data: {json.dumps(state)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keep-alive\n\n"
            finally:
                presenter.unsubscribe(queue)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={**PAGE_HEADERS, "X-Accel-Buffering": "no"})

    # ---- control ----------------------------------------------------------------------------
    @guarded
    async def check(_request: Request) -> Response:
        service._sweep()
        return _json({**service.readiness(), "settings": service.settings.describe(), "sessions": [{"session_id": s.id, "meeting_id": s.meeting_id, "state": s.state} for s in service.sessions.values()]})

    @guarded
    async def sessions(request: Request) -> Response:
        if request.method == "POST":
            return _json(await service.create_session(await body_of(request)), 201)
        return _json({"sessions": [s.status() for s in service.sessions.values()]})

    @guarded
    async def session_status(request: Request) -> Response:
        return _json(service.get(request.path_params["sid"]).status())

    @guarded
    async def session_events(request: Request) -> Response:
        session = service.get(request.path_params["sid"])
        after = int(request.query_params.get("after") or 0)
        wait = min(max(float(request.query_params.get("wait") or 0), 0.0), 55.0)
        events = await session.events_after(after, wait)
        return _json({"events": events, "last_seq": len(session.events), "state": session.state})

    @guarded
    async def session_transcript(request: Request) -> Response:
        session = service.get(request.path_params["sid"])
        since = max(0, int(request.query_params.get("since") or 0))
        return _json({"from": since, "turns": session.transcript[since:]})

    @guarded
    async def session_action(request: Request) -> Response:
        session = service.get(request.path_params["sid"])
        return _json(await service.act(session, request.path_params["action"], await body_of(request)))

    @guarded
    async def shutdown(request: Request) -> Response:
        body = await body_of(request)
        if service.active() and not body.get("force"):
            raise ServiceError(409, "a meeting is in progress on this service")
        if service.server is None:
            raise ServiceError(409, "this service was not started by horus-voice serve")
        service.stop()
        return _json({"stopping": True})

    async def lifespan(_app: Starlette):
        task = None
        if service.idle_exit_s:

            async def idle_watch() -> None:
                while True:
                    await asyncio.sleep(min(30.0, service.idle_exit_s))
                    if not service.active() and time.monotonic() - service.last_activity > service.idle_exit_s and service.server is not None:
                        service.stop()
                        return

            task = asyncio.ensure_future(idle_watch())
        try:
            yield
        finally:
            service.arm_exit()  # stopped by a signal, too
            if task is not None:
                task.cancel()
            await service.close()

    from contextlib import asynccontextmanager

    routes = [
        Route("/health", health, methods=["GET"]),
        Route("/api/offer", offer, methods=["POST"]),
        Route("/recall/webhook", webhook, methods=["POST"]),
        WebSocketRoute("/recall/realtime", realtime),
        Route("/stage/{token}/camera", camera, methods=["GET"]),
        Route("/stage/{token}/screen", screen, methods=["GET"]),
        Route("/stage/{token}/deck.html", deck, methods=["GET"]),
        Route("/stage/{token}/state", stage_state, methods=["GET"]),
        Route("/stage/{token}/events", stage_events, methods=["GET"]),
        Route("/stage/{token}/shown", stage_shown, methods=["POST"]),
        Route("/stage/{token}/voice/offer", voice_offer, methods=["POST"]),
        Route("/stage/{token}/voice/log", voice_log, methods=["POST"]),
        Route("/control/check", check, methods=["GET"]),
        Route("/control/sessions", sessions, methods=["GET", "POST"]),
        Route("/control/sessions/{sid}", session_status, methods=["GET"]),
        Route("/control/sessions/{sid}/events", session_events, methods=["GET"]),
        Route("/control/sessions/{sid}/transcript", session_transcript, methods=["GET"]),
        Route("/control/sessions/{sid}/{action}", session_action, methods=["POST"]),
        Route("/control/shutdown", shutdown, methods=["POST"]),
    ]
    app = Starlette(routes=routes, lifespan=asynccontextmanager(lifespan))
    app.state.service = service
    return app


def serve(settings: VoiceSettings, *, host: Optional[str] = None, port: Optional[int] = None, idle_exit_s: Optional[float] = None) -> None:
    """Run the service until stopped. Used by `python -m horus_voice serve`."""
    import uvicorn

    try:
        from .pipeline import quiet_logs

        quiet_logs("WARNING")
    except ImportError:
        pass
    service = VoiceService(settings, idle_exit_s=idle_exit_s)
    config = uvicorn.Config(create_app(service), host=host or settings.host, port=port or settings.port, log_level="warning", access_log=False, ws_ping_interval=20.0, ws_ping_timeout=30.0)
    server = uvicorn.Server(config)
    service.server = server
    service.exit_grace_s = STOP_GRACE_S
    server.run()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)  # without waiting on threads a library left behind
