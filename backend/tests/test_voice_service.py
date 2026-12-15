"""The voice service over HTTP, its client, the realtime pipeline with fake ends, the self-test in fake
mode and the founder's live test driven against a fake meeting (no network, no keys)."""

import asyncio
import base64
import json
import re
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from horus_voice import fakes, lines, recall
from horus_voice.app import VoiceService, create_app
from horus_voice.client import VoiceClient, VoiceServiceError, ensure_service
from horus_voice.config import VoiceSettings
from horus_voice.livetest import meeting_test
from horus_voice.presenter import OBSIDIAN
from test_voice_session import DECK_HTML, DECK_NOTES, make_brief, until

TOKEN = "test-control-token-0123456789"


class FakeConnection:
    """Stands in for the WebRTC connection the bot opens to /api/offer."""

    def __init__(self, pc_id: str = "pc-1") -> None:
        self.pc_id = pc_id
        self.handlers: dict = {}
        self.renegotiated = None

    async def initialize(self, sdp, type):
        self.offer = (sdp, type)

    def get_answer(self):
        return {"pc_id": self.pc_id, "sdp": "v=0", "type": "answer"}

    def event_handler(self, name):
        def register(fn):
            self.handlers[name] = fn
            return fn

        return register

    async def renegotiate(self, **kwargs):
        self.renegotiated = kwargs


class Emitter:
    """Stands in for the aiortc peer connection, or for the bot's data channel."""

    def __init__(self):
        self.handlers: dict = {}
        self.iceConnectionState = "checking"

    def on(self, name, fn):
        self.handlers[name] = fn
        return fn


class LiveLink(FakeConnection):
    """A connection whose peer connection can be watched: the bot's data channel carries its messages, and
    hanging up closes the link the way pipecat does."""

    def __init__(self, pc_id: str = "pc-1") -> None:
        super().__init__(pc_id)
        self.pc = Emitter()
        self.channel = Emitter()
        self.disconnects = 0

    def bot_sends(self, *messages) -> None:
        if "message" not in self.channel.handlers:
            self.pc.handlers["datachannel"](self.channel)
        for message in messages:
            self.channel.handlers["message"](message)

    async def disconnect(self) -> None:
        self.disconnects += 1
        handler = self.handlers.get("closed")
        if handler is not None:
            await handler(self)


class StatsLink(LiveLink):
    """A LiveLink whose peer connection reports its numbers the way aiortc does."""

    def __init__(self, pc_id: str = "pc-1") -> None:
        super().__init__(pc_id)
        self.sent = 0

        async def get_stats():
            self.sent += 50
            return {
                "out": SimpleNamespace(type="outbound-rtp", kind="audio", packetsSent=self.sent, bytesSent=self.sent * 100),
                "remote": SimpleNamespace(type="remote-inbound-rtp", kind="audio", packetsLost=3, jitter=0.012, roundTripTime=0.085),
                "in": SimpleNamespace(type="inbound-rtp", kind="audio", packetsReceived=self.sent, packetsLost=0),
                "pair": SimpleNamespace(type="candidate-pair", nominated=True),
            }

        self.pc.getStats = get_stats


def voice_settings(tmp_path, **env) -> VoiceSettings:
    empty = tmp_path / "empty.env"  # never the real backend/.env
    empty.write_text("", encoding="utf-8")
    values = {"HORUS_VOICE_PUBLIC_URL": "https://voice.example.org", "HORUS_VOICE_HOME": str(tmp_path / "voice-home")}
    values.update(env)
    return VoiceSettings.load(env_path=empty, environ=values)


def build_stack(tmp_path, clients: bool = True, **env) -> SimpleNamespace:
    settings = voice_settings(tmp_path, **env)
    bot = fakes.FakeRecall()
    paths: dict = {}

    async def pipeline_factory(session, _settings, _connection, _messages):
        path = fakes.FakeAudioPath()
        paths[session.id] = path
        await session.attach_audio(path)
        await session.on_audio_connected()
        return path

    service = VoiceService(settings, bot=bot, pipeline_factory=pipeline_factory, connection_factory=lambda _ice: FakeConnection(), control_token=TOKEN)
    app = create_app(service)
    stack = SimpleNamespace(settings=settings, bot=bot, paths=paths, service=service, app=app)
    if clients:
        transport = httpx.ASGITransport(app=app)
        stack.client = VoiceClient("http://voice.test", TOKEN, transport=transport)
        stack.raw = httpx.AsyncClient(transport=transport, base_url="http://voice.test")
    return stack


@pytest.fixture
async def stack(tmp_path):
    s = build_stack(tmp_path)
    yield s
    await s.client.aclose()
    await s.raw.aclose()
    await s.service.close()


def bot_body(bot: fakes.FakeRecall) -> dict:
    return [arg for name, arg in bot.calls if name == "create_bot"][-1]


def session_token(bot: fakes.FakeRecall) -> str:
    """The token Recall.ai's own voice client (voice "recall") sends with its offer."""
    return bot_body(bot)["output_media"]["audio"]["config"]["body"]["session_token"]


def page_path(bot: fakes.FakeRecall, route: str = "voice/offer") -> str:
    """A route of the bot's page (voice "page"), from the camera address the bot was given."""
    url = bot_body(bot)["output_media"]["camera"]["config"]["url"]
    return url.replace("https://voice.example.org", "").rsplit("/", 1)[0] + "/" + route


async def offer_audio(raw: httpx.AsyncClient, bot: fakes.FakeRecall, sdp: str = "x", link: int = 1, why: str = "the page opened") -> httpx.Response:
    """The bot's voice connects: through Horus's page, or through Recall.ai's own client with voice "recall"."""
    if "camera" in bot_body(bot)["output_media"]:
        return await raw.post(page_path(bot), json={"sdp": sdp, "type": "offer", "link": link, "why": why})
    return await raw.post("/api/offer", json={"sdp": sdp, "type": "offer", "requestData": {"session_token": session_token(bot)}})


# ---------------------------------------------------------------------- the service
async def test_control_routes_need_the_token(stack):
    assert await stack.client.health()
    assert (await stack.raw.get("/control/check")).status_code == 401
    assert (await stack.raw.get("/control/check", headers={"Authorization": "Bearer wrong"})).status_code == 401
    ready = await stack.client.check()
    assert ready["ready"] is True and ready["sessions"] == []
    assert TOKEN not in json.dumps(ready)  # settings are described by name and state, never by value


async def test_session_creation_refuses_what_rule_21_refuses(stack):
    with pytest.raises(VoiceServiceError) as refused:
        await stack.client.create_session(make_brief(disclosure_script="").to_dict(), "https://meet.google.com/abc-defg-hij")
    assert refused.value.gate is True and refused.value.status == 422
    with pytest.raises(VoiceServiceError, match="https"):
        await stack.client.create_session(make_brief().to_dict(), "http://meet.google.com/abc-defg-hij")
    assert stack.bot.calls == []  # no bot was sent


async def test_meeting_over_http_from_offer_to_leave(stack):
    created = await stack.client.create_session(make_brief().to_dict(), "https://meet.google.com/abc-defg-hij", options={"delegation_timeout_s": 30, "deck_shown_wait_s": 0.1}, deck={"html": DECK_HTML, "notes": DECK_NOTES, "title": "Fixture"})
    sid = created["session_id"]
    assert created["state"] == "joining" and created["presenter"]["count"] == 3
    again = await stack.client.create_session(make_brief().to_dict(), "https://meet.google.com/abc-defg-hij")
    assert again["already"] is True and again["session_id"] == sid  # one meeting, one bot
    body = [arg for name, arg in stack.bot.calls if name == "create_bot"][0]
    camera = stack.service.sessions[sid].presenter.paths()["camera"]
    # Horus's own page is the bot's only output: its camera tile, which carries the voice
    assert body["output_media"] == {"camera": {"kind": "webpage", "config": {"url": "https://voice.example.org" + camera}}} and "automatic_video_output" not in body

    # the page the bot shows, and its voice: the meeting's sound in, Horus's voice out, over its own link
    page = await stack.raw.get(camera)
    assert page.status_code == 200 and OBSIDIAN in page.text and page.headers.get("cache-control")
    assert 'fetch("voice/offer"' in page.text and "stun:stun.l.google.com:19302" in page.text and "وكيل ذكاء اصطناعي" in page.text
    assert (await stack.raw.post("/api/offer", json={"sdp": "x", "type": "offer", "requestData": {"session_token": "guess"}})).status_code == 403
    assert (await stack.raw.post("/stage/not-a-token/voice/offer", json={"sdp": "x", "type": "offer"})).status_code == 410  # a page from no meeting stops
    assert (await stack.raw.post(page_path(stack.bot), json={"sdp": "x", "type": "answer"})).status_code == 400
    answer = await offer_audio(stack.raw, stack.bot)
    assert answer.status_code == 200 and answer.json()["type"] == "answer"
    first = stack.paths[sid]
    second = await offer_audio(stack.raw, stack.bot, sdp="y", link=2, why="the link failed")
    assert second.status_code == 200  # the page gave its link up: the new one replaces it, the conversation carried over
    assert first.closed and stack.paths[sid] is not first and stack.service.sessions[sid].audio_connected
    logged = await stack.raw.post(page_path(stack.bot, "voice/log"), json={"events": [{"kind": "connected", "link": 2, "after_s": 0.4, "route": "host to srflx over udp"}, {"kind": "quality", "link": 2, "in_pps": 50}, {"kind": "not-a-kind"}]})
    assert logged.json() == {"ok": True, "kept": 2}
    pages = [e for e in stack.service.sessions[sid].events if e["kind"] == "page"]
    assert [(e["what"], e["link"], e.get("route")) for e in pages] == [("connected", 2, "host to srflx over udp")]  # the numbers of every few seconds stay in the log
    deck_url = camera.replace("/camera", "/deck.html")
    zipped = await stack.raw.get(deck_url)  # the bot accepts gzip: a third less over the host's upload
    assert zipped.headers.get("content-encoding") == "gzip" and zipped.text == DECK_HTML
    plain = await stack.raw.get(deck_url, headers={"Accept-Encoding": "identity"})
    assert plain.headers.get("content-encoding") is None and plain.text == DECK_HTML
    assert (await stack.raw.get("/stage/not-a-token/camera")).status_code == 404

    session = stack.service.sessions[sid]
    audio = stack.paths[sid]
    await session.on_participant("join", "p1", "Dr. Example")
    assert await until(lambda: session.state == "awaiting_consent", 5.0)
    with pytest.raises(VoiceServiceError) as gated:
        await stack.client.act(sid, "present", action="start")
    assert gated.value.status == 409 and gated.value.gate is True
    await session.on_user_turn("أيوه، اتفضل")
    with pytest.raises(VoiceServiceError):
        await stack.client.act(sid, "consent")  # granted is required
    consent = await stack.client.act(sid, "consent", granted=True, given_by="STK-0001")
    assert consent["granted"] is True and (await stack.client.status(sid))["state"] == "live"

    shown = await stack.client.act(sid, "present", action="start")
    assert shown["sharing"] is True and ("start_screenshare", session.presenter.screen_url("https://voice.example.org")) in stack.bot.calls
    # the shared page says when the deck is on its screen; here no page loads it, so Horus went on after the wait
    assert [e["shown"] for e in session.events if e["kind"] == "deck_shown"] == [False]
    shown_url = camera.replace("/camera", "/shown")
    assert (await stack.raw.post(shown_url, params={"v": "9"})).status_code == 204 and not session.presenter.shown()  # another deck
    assert (await stack.raw.post(shown_url, params={"v": "x"})).status_code == 400
    assert (await stack.raw.post("/stage/not-a-token/shown", params={"v": "1"})).status_code == 404
    assert (await stack.raw.post(shown_url, params={"v": "1"})).status_code == 204 and session.presenter.shown()
    state_url = camera.replace("/camera", "/state")
    moved = await stack.client.act(sid, "present", action="goto", slide=3)
    assert moved["slide"] == 3 and (await stack.raw.get(state_url)).json() == {"loaded": True, "slide": 3, "version": 1, "closing": False}
    stopped = await stack.client.act(sid, "present", action="stop")
    assert stopped["sharing"] is False and stopped["screen"] == "closing card" and (await stack.raw.get(state_url)).json()["closing"] is True
    assert "stop_screenshare" not in stack.bot.names()  # the share stays up until Horus leaves

    await session.hand_over("كام شركة سجلت؟", "needs_facts")
    answered = await stack.client.act(sid, "answer", id="DLG-1", text="سجلت ألف ومتين شركة.")
    assert answered["spoken"] is True and audio.said()[-1] == "سجلت ألف ومتين شركة."
    with pytest.raises(VoiceServiceError):
        await stack.client.act(sid, "answer", id="DLG-1", text="again")
    await stack.client.act(sid, "mode", paused=True)
    assert audio.replies is False
    await stack.client.act(sid, "mode", paused=False, language="en")
    assert audio.language == "en"
    marked = await stack.client.act(sid, "mark", label="document_promised", note="survey")
    assert marked["status"] == "marked"

    left = await stack.client.act(sid, "leave", closing_text="Thank you.")
    assert left["state"] == "ended" and audio.said()[-1] == "Thank you."
    assert [name for name, _ in stack.bot.calls][-1] == "leave" and "stop_screenshare" not in stack.bot.names()
    assert (await offer_audio(stack.raw, stack.bot, link=3)).status_code == 410  # the page stops trying once the meeting is over
    events = await stack.client.events(sid, 0, 0)
    kinds = {e["kind"] for e in events["events"]}
    assert {"status", "bot", "audio", "disclosed", "consent", "deck", "slide", "delegation", "mark", "ended", "page"} <= kinds
    transcript = await stack.client.transcript(sid)
    assert [t["text"] for t in transcript["turns"]] == ["أيوه، اتفضل"]


async def test_the_fallback_voice_is_recalls_own_client(stack):
    """With voice "recall" the bot's voice is Recall.ai's own client again, matched by the session token."""
    sid = (await stack.client.create_session(make_brief().to_dict(), "https://meet.google.com/abc-defg-hij", options={"voice": "recall"}))["session_id"]
    body = bot_body(stack.bot)
    assert list(body["output_media"]) == ["audio"] and body["output_media"]["audio"]["kind"] == "pipecat"
    session = stack.service.sessions[sid]
    assert (await stack.raw.post(session.presenter.paths()["camera"].replace("/camera", "/voice/offer"), json={"sdp": "x", "type": "offer"})).status_code == 409
    assert (await stack.raw.post("/api/offer", json={"sdp": "x", "type": "offer", "requestData": {"session_token": "guess"}})).status_code == 403
    assert (await offer_audio(stack.raw, stack.bot)).status_code == 200
    second = await stack.raw.post("/api/offer", json={"sdp": "y", "type": "offer", "pc_id": "other", "requestData": {"session_token": session_token(stack.bot)}})
    assert second.status_code == 409  # one live audio connection per meeting
    page = await stack.raw.get(session.presenter.paths()["camera"])
    assert "voice/offer" not in page.text  # no voice in the camera page of a fallback meeting
    assert (await stack.client.act(sid, "leave"))["state"] == "ended"


async def test_a_page_that_never_opens_the_voice_is_reloaded_once_then_reported(tmp_path, monkeypatch):
    from horus_voice import app as service_app

    monkeypatch.setattr(service_app, "NEVER_CONNECTED_S", 0.3)
    stack = build_stack(tmp_path)
    try:
        sid = (await stack.client.create_session(make_brief().to_dict(), "https://meet.google.com/abc-defg-hij", options={"page_first_s": 0.2}))["session_id"]
        session = stack.service.sessions[sid]
        await session.on_bot_status("in_call", "in_call_not_recording")
        assert await until(lambda: "restart_camera" in stack.bot.names(), 2.0)
        assert ("restart_camera", session.presenter.camera_url("https://voice.example.org")) in stack.bot.calls
        assert await until(lambda: any(e.get("code") == "audio_never_connected" for e in session.events), 2.0)
        assert stack.bot.names().count("restart_camera") == 1 and session.audio_restarts == 1
        assert (await stack.client.act(sid, "leave"))["state"] == "ended"
    finally:
        await stack.client.aclose()
        await stack.raw.aclose()
        await stack.service.close()


async def test_a_page_that_does_not_come_back_is_reloaded(tmp_path):
    """The page reconnects by itself; one that has stopped answering is loaded again, counted like a reconnect."""
    stack = live_stack(tmp_path)
    try:
        sid = (await stack.client.create_session(make_brief().to_dict(), "https://meet.google.com/abc-defg-hij", options={"page_return_s": 0.2, "audio_lost_notice_s": 0.1, "audio_restarts": 1}))["session_id"]
        session = stack.service.sessions[sid]
        assert (await offer_audio(stack.raw, stack.bot, sdp=OFFER_SDP)).status_code == 200
        assert (await offer_audio(stack.raw, stack.bot, sdp=OFFER_SDP, link=2, why="Horus's audio stopped arriving")).status_code == 200
        assert session.audio_connected and session.audio_drops == 1 and stack.paths[0].closed
        assert "restart_camera" not in stack.bot.names() and not any(e.get("code") == "audio_lost" for e in session.events)  # back at once: nothing to report
        await asyncio.sleep(0.4)
        assert "restart_camera" not in stack.bot.names() and "restart_audio" not in stack.bot.names()
        await stack.links[-1].handlers["closed"](stack.links[-1])  # and this time the page does not return
        assert await until(lambda: any(e.get("code") == "audio_lost" for e in session.events), 2.0)
        assert await until(lambda: "restart_camera" in stack.bot.names(), 2.0)
        assert session.audio_restarts == 1 and "restart_audio" not in stack.bot.names()
        assert (await offer_audio(stack.raw, stack.bot, sdp=OFFER_SDP, link=3, why="the page opened")).status_code == 200  # the reloaded page
        assert session.audio_connected
        await stack.links[-1].handlers["closed"](stack.links[-1])
        assert await until(lambda: any(e.get("code") == "audio_not_restored" for e in session.events), 2.0)  # no reload is left
        assert (await stack.client.act(sid, "leave"))["state"] == "ended"
    finally:
        await close_stack(stack)


async def test_one_meeting_at_a_time(stack):
    first = await stack.client.create_session(make_brief(meeting_id="MTG-0003").to_dict(), "https://meet.google.com/abc-defg-hij")
    with pytest.raises(VoiceServiceError) as busy:
        await stack.client.create_session(make_brief(meeting_id="MTG-0004").to_dict(), "https://meet.google.com/klm-nopq-rst")
    assert busy.value.status == 409 and "MTG-0003" in str(busy.value) and "HORUS_VOICE_MAX_MEETINGS" in str(busy.value)
    await stack.client.act(first["session_id"], "leave")
    second = await stack.client.create_session(make_brief(meeting_id="MTG-0004").to_dict(), "https://meet.google.com/klm-nopq-rst")
    assert second["state"] == "joining"


async def test_events_long_poll_returns_when_something_happens(stack):
    created = await stack.client.create_session(make_brief().to_dict(), "https://meet.google.com/abc-defg-hij")
    sid = created["session_id"]
    first = await stack.client.events(sid, 0, 0)
    last = first["last_seq"]
    started = time.monotonic()
    waiting = asyncio.ensure_future(stack.client.events(sid, last, wait_s=10))
    await asyncio.sleep(0.2)
    await stack.service.sessions[sid].notice("check", "a moment")
    got = await waiting
    assert time.monotonic() - started < 5 and got["events"][0]["kind"] == "notice"


def test_status_webhook_and_participant_socket(tmp_path):
    from starlette.testclient import TestClient

    secret = "whsec_" + base64.b64encode(b"fedcba9876543210fedcba9876543210").decode()
    s = build_stack(tmp_path, clients=False, RECALL_WEBHOOK_SECRET=secret)
    with TestClient(s.app) as http:
        headers = {"Authorization": f"Bearer {TOKEN}"}
        created = http.post("/control/sessions", json={"brief": make_brief().to_dict(), "meeting_url": "https://meet.google.com/abc-defg-hij"}, headers=headers).json()
        sid = created["session_id"]
        session = s.service.sessions[sid]
        payload = json.dumps({"event": "bot.in_waiting_room", "data": {"data": {"code": "in_waiting_room", "updated_at": "2026-12-13T10:00:00Z"}, "bot": {"id": "bot-fake-1", "metadata": {"horus_session": sid}}}})
        stamp = int(time.time())
        assert http.post("/recall/webhook", content=payload, headers={"webhook-id": "m1", "webhook-timestamp": str(stamp), "webhook-signature": "v1,AAAA"}).status_code == 401
        signed = {"webhook-id": "m1", "webhook-timestamp": str(stamp), "webhook-signature": recall.sign(secret, "m1", stamp, payload), "content-type": "application/json"}
        assert http.post("/recall/webhook", content=payload, headers=signed).status_code == 200
        assert session.state == "waiting_room"
        with http.websocket_connect(f"/recall/realtime?token={session.token}") as socket:
            socket.send_text(json.dumps({"event": "participant_events.join", "data": {"data": {"participant": {"id": 1, "name": "Dr. Example", "is_host": True}, "timestamp": {"absolute": "2026-12-13T10:00:01Z"}}, "bot": {"id": "bot-fake-1"}}}))
            socket.send_text(json.dumps({"event": "participant_events.chat_message", "data": {"data": {"participant": {"id": 1, "name": "Dr. Example"}, "data": {"text": "صباح الخير"}}, "bot": {"id": "bot-fake-1"}}}))
            deadline = time.monotonic() + 3
            while not any(e["kind"] == "chat" for e in session.events) and time.monotonic() < deadline:
                time.sleep(0.02)
        assert [p.name for p in session.speakers.humans()] == ["Dr. Example"]
        assert [e for e in session.events if e["kind"] == "chat"][-1]["text"] == "صباح الخير"
        try:
            with http.websocket_connect("/recall/realtime?token=wrong") as socket:
                socket.receive_text()
            refused = False
        except Exception:
            refused = True
        assert refused


# ---------------------------------------------------------------------- the audio link (15 Dec 2026: the first live test)
OFFER_SDP = "v=0\r\na=candidate:1 1 udp 2130706431 10.1.2.3 50000 typ host\r\na=candidate:2 1 udp 1694498815 203.0.113.9 50000 typ srflx raddr 10.1.2.3 rport 50000\r\n"


def test_the_audio_connection_gets_a_public_stun_server(tmp_path):
    from horus_voice.config import DEFAULT_STUN

    plain = voice_settings(tmp_path)
    assert plain.ice_servers == [] and plain.webrtc_ice_servers() == [{"urls": DEFAULT_STUN}]
    assert plain.describe()["HORUS_VOICE_ICE_SERVERS"] == "default, with the public STUN server"
    relay = voice_settings(tmp_path, HORUS_VOICE_ICE_SERVERS='[{"urls": "turn:relay.example.org:3478", "username": "u", "credential": "secret-p"}]')
    assert relay.webrtc_ice_servers() == [{"urls": DEFAULT_STUN}, {"urls": "turn:relay.example.org:3478", "username": "u", "credential": "secret-p"}]
    assert "secret-p" not in json.dumps(relay.describe())
    own = voice_settings(tmp_path, HORUS_VOICE_ICE_SERVERS="stun:stun.example.org:3478")
    assert own.webrtc_ice_servers() == [{"urls": "stun:stun.example.org:3478"}] and own.describe()["HORUS_VOICE_ICE_SERVERS"] == "1 configured"


async def test_a_link_that_never_connects_is_reported_with_what_each_side_offered(tmp_path, capsys):
    settings = voice_settings(tmp_path)
    bot = fakes.FakeRecall()
    given: list = []
    links: list = []

    def connection_factory(ice):
        given.append(ice)
        links.append(FakeConnection())
        return links[-1]

    async def silent_pipeline(session, _settings, _connection, _messages):  # the bot never reaches this machine
        path = fakes.FakeAudioPath()
        await session.attach_audio(path)
        return path

    service = VoiceService(settings, bot=bot, pipeline_factory=silent_pipeline, connection_factory=connection_factory, control_token=TOKEN)
    transport = httpx.ASGITransport(app=create_app(service))
    client = VoiceClient("http://voice.test", TOKEN, transport=transport)
    raw = httpx.AsyncClient(transport=transport, base_url="http://voice.test")
    try:
        sid = (await client.create_session(make_brief().to_dict(), "https://meet.google.com/abc-defg-hij", options={"voice": "recall"}))["session_id"]
        answer = await raw.post("/api/offer", json={"sdp": OFFER_SDP, "type": "offer", "requestData": {"session_token": session_token(bot)}})
        assert answer.status_code == 200 and given == [settings.webrtc_ice_servers()]
        session = service.sessions[sid]
        assert session.audio_link == "the bot offered host (local), srflx; this machine answered none"
        await links[0].handlers["closed"](links[0])  # the framework's connect timeout gives up
        log = capsys.readouterr().out
        assert "audio offer answered (the bot offered host (local), srflx" in log
        assert "audio link closed without ever connecting; no keep-alive pings from the bot" in log
        notices = [e for e in (await client.events(sid, 0, 0))["events"] if e["kind"] == "notice"]
        assert [n["code"] for n in notices] == ["audio_never_connected"]  # not "dropped" or "down for a minute"
        assert "host (local), srflx" in notices[0]["message"] and "HORUS_VOICE_ICE_SERVERS" in notices[0]["message"]
        assert (await client.act(sid, "leave"))["state"] == "ended"
    finally:
        await client.aclose()
        await raw.aclose()
        await service.close()


def test_the_link_log_shows_kinds_and_never_words(capsys):
    """What crosses the audio link is logged by kind, either way, with the bot's keep-alive pings counted, so that
    the next time the bot hangs up the log says what came before (15 Dec 2026)."""
    from horus_voice.app import message_kind, watch_link

    sent: list = []
    hangups: list = []

    class Link(FakeConnection):
        def __init__(self):
            super().__init__()
            self.pc = Emitter()

        def send_app_message(self, message):
            sent.append(message)

    link = Link()
    watch = watch_link("vs_1", link, on_hangup=hangups.append)
    assert watch.summary() == "no keep-alive pings from the bot" and watch.silent_for() is None
    channel = Emitter()
    link.pc.handlers["datachannel"](channel)
    link.pc.iceConnectionState = "completed"
    link.pc.handlers["iceconnectionstatechange"]()
    incoming = channel.handlers["message"]
    incoming("ping: 1765774000")
    incoming("ping: 1765774001")
    incoming(json.dumps({"label": "rtvi-ai", "type": "client-ready", "data": {"about": "private words"}}))
    incoming(json.dumps({"type": "signalling", "message": {"type": "trackStatus", "receiver_index": 0, "enabled": False}}))
    incoming("not json\nwith a second line")
    incoming(json.dumps({"label": "rtvi-ai", "type": "disconnect-bot\nforged line"}))
    assert hangups == []  # only the bot's own hang-up counts
    incoming(json.dumps({"label": "rtvi-ai", "type": "disconnect-bot"}))
    assert hangups == ["the meeting bot hung up its side of the audio"]
    link.send_app_message({"label": "rtvi-ai", "type": "bot-ready", "data": {"secret": "more private words"}})
    link.send_app_message({"type": "signalling", "message": {"type": "peerLeft"}})
    assert len(sent) == 2 and sent[0]["type"] == "bot-ready"  # still delivered
    log = capsys.readouterr().out
    for line in ("vs_1: the bot opened a data channel", "vs_1: ICE completed", "vs_1: the bot's keep-alive pings started", "vs_1: the bot sent client-ready", "vs_1: the bot sent signalling trackStatus (track 0 off)", "vs_1: the bot sent a text message", "vs_1: the bot sent disconnect-botforgedline", "vs_1: the bot sent disconnect-bot; 2 keep-alive pings from the bot, the last ", "vs_1: Horus sent bot-ready", "vs_1: Horus sent signalling peerLeft"):
        assert line in log, line
    assert "private words" not in log and "1765774000" not in log and "forged line" not in log
    assert len(log.strip().splitlines()) == 10  # one line each; the second ping adds none
    assert watch.summary().startswith("2 keep-alive pings from the bot, the last ") and watch.silent_for() < 5
    assert message_kind(b"\x00") == "a binary message" and message_kind(["x"]) == "a list message" and message_kind({}) == "an untyped message"


def live_stack(tmp_path, link_class=None, **service_options) -> SimpleNamespace:
    """A service whose audio links are LiveLinks, one per offer."""
    settings = voice_settings(tmp_path)
    bot = fakes.FakeRecall()
    links: list = []
    paths: list = []

    def connection_factory(_ice):
        links.append((link_class or LiveLink)(f"pc-{len(links) + 1}"))
        return links[-1]

    async def pipeline_factory(session, _settings, _connection, _messages):
        path = fakes.FakeAudioPath()
        paths.append(path)
        await session.attach_audio(path)
        await session.on_audio_connected()
        return path

    service = VoiceService(settings, bot=bot, pipeline_factory=pipeline_factory, connection_factory=connection_factory, control_token=TOKEN, **service_options)
    transport = httpx.ASGITransport(app=create_app(service))
    return SimpleNamespace(service=service, bot=bot, links=links, paths=paths, client=VoiceClient("http://voice.test", TOKEN, transport=transport), raw=httpx.AsyncClient(transport=transport, base_url="http://voice.test"))


async def close_stack(stack) -> None:
    await stack.client.aclose()
    await stack.raw.aclose()
    await stack.service.close()


HANG_UP = json.dumps({"label": "rtvi-ai", "type": "disconnect-bot"})


async def test_a_link_that_held_does_not_use_up_a_reconnect(tmp_path):
    """A long meeting survives an occasional drop, while a link that keeps failing is given up, and the service says
    so at once instead of after a minute of silence (the sixth live test, 15 Dec 2026)."""
    stack = live_stack(tmp_path, audio_wait_s=(5.0, 30.0, 30.0))
    try:
        sid = (await stack.client.create_session(make_brief().to_dict(), "https://meet.google.com/abc-defg-hij", options={"voice": "recall", "audio_restarts": 1, "stable_link_s": 0.3}))["session_id"]
        session = stack.service.sessions[sid]
        offer = {"sdp": OFFER_SDP, "type": "offer", "requestData": {"session_token": session_token(stack.bot)}}
        assert (await stack.raw.post("/api/offer", json=offer)).status_code == 200
        await asyncio.sleep(0.45)  # this link holds past stable_link_s
        stack.links[-1].bot_sends("ping: 1", HANG_UP)
        assert await until(lambda: stack.bot.names().count("restart_audio") == 1)
        assert session.audio_restarts == 0 and session.last_link_s >= 0.3
        assert (await stack.raw.post("/api/offer", json=offer)).status_code == 200
        stack.links[-1].bot_sends("ping: 1", HANG_UP)  # this one fails at once: it uses the only reconnect
        assert await until(lambda: stack.bot.names().count("restart_audio") == 2)
        assert session.audio_restarts == 1
        assert (await stack.raw.post("/api/offer", json=offer)).status_code == 200
        stack.links[-1].bot_sends("ping: 1", HANG_UP)  # and again: none is left
        assert await until(lambda: any(e.get("code") == "audio_not_restored" for e in session.events), 2.0)
        assert stack.bot.names().count("restart_audio") == 2
        said = [e["message"] for e in session.events if e.get("code") == "audio_restart"]
        assert "(not counted: the link had held for " in said[0] and "(1 of 1)" in said[1]
        assert all(path.closed for path in stack.paths)  # no dropped pipeline went on talking into its dead link
        assert (await stack.client.act(sid, "leave"))["state"] == "ended"
    finally:
        await close_stack(stack)


async def test_the_link_quality_is_written_to_the_service_log(tmp_path, capsys):
    """The bot hangs up without a reason: the numbers before it did say whether the network was struggling."""
    for log_every, expected in ((0.15, "packets/s, 0 lost; this process late by up to "), (60.0, "link quality in its last seconds: Horus sent ")):
        stack = live_stack(tmp_path, link_class=StatsLink, quality_every_s=0.05, quality_log_s=log_every)
        try:
            sid = (await stack.client.create_session(make_brief().to_dict(), "https://meet.google.com/abc-defg-hij"))["session_id"]
            session = stack.service.sessions[sid]
            assert (await offer_audio(stack.raw, stack.bot, sdp=OFFER_SDP)).status_code == 200
            await asyncio.sleep(0.5)
            stack.links[-1].bot_sends("ping: 1", HANG_UP)
            assert await until(lambda: not session.audio_connected)
            await asyncio.sleep(0.1)
            log = capsys.readouterr().out
            assert expected in log, log[-1500:]
            assert "the bot reports 0 lost (3 in all), jitter up to 12 ms, round trip 85 ms (up to 85); from the bot " in log
            await stack.client.act(sid, "leave")
        finally:
            await close_stack(stack)


def test_link_numbers_are_summed_up_in_one_line():
    from horus_voice.app import link_sample, quality_line

    def report(sent, lost, rtt):
        return {"o": SimpleNamespace(type="outbound-rtp", kind="audio", packetsSent=sent, bytesSent=sent * 80), "r": SimpleNamespace(type="remote-inbound-rtp", kind="audio", packetsLost=lost, jitter=0.03, roundTripTime=rtt), "v": SimpleNamespace(type="outbound-rtp", kind="video", packetsSent=999, bytesSent=999)}

    a, b = link_sample(report(100, 2, 0.1)), link_sample(report(350, 9, 0.9))
    b["at"] = a["at"] + 5.0
    a["lag"], b["lag"] = 0.01, 0.4
    line = quality_line([b], a)
    assert line == "Horus sent 50 packets/s (32 kbit/s); the bot reports 7 lost (9 in all), jitter up to 30 ms, round trip 900 ms (up to 900); this process late by up to 400 ms (over 5 s)"
    assert quality_line([link_sample({})]).startswith("no receiver report from the bot")
    assert quality_line([]) == "no samples"


def test_the_loss_on_the_line_is_told_in_both_directions():
    from horus_voice.app import LINE_LOSS_IN, LINE_LOSS_OUT, line_loss, link_sample

    def report(sent, lost, got, got_lost):
        return {"o": SimpleNamespace(type="outbound-rtp", kind="audio", packetsSent=sent, bytesSent=sent * 80), "r": SimpleNamespace(type="remote-inbound-rtp", kind="audio", packetsLost=lost, jitter=0.01, roundTripTime=0.15), "i": SimpleNamespace(type="inbound-rtp", kind="audio", packetsReceived=got, packetsLost=got_lost)}

    # the tenth live test: 46 of the bot's packets lost in five seconds on the way in, Horus's own almost none
    a, b = link_sample(report(100, 2, 100, 0)), link_sample(report(350, 2, 304, 46))
    coming, going = line_loss([b], a)
    assert coming == 18.4 and going == 0.0 and coming >= LINE_LOSS_IN and going < LINE_LOSS_OUT
    assert line_loss([]) == (0.0, 0.0) and line_loss([link_sample({})]) == (0.0, 0.0)


def test_the_test_says_what_the_line_is_doing_before_horus_goes_in():
    from horus_voice.livetest import line_advice

    said = line_advice({"internet": 8.3, "router": 0.0})
    assert said[0] == "Your internet line right now: 8% of packets lost (none to the router, so the Wi-Fi is fine: it is the line itself)."
    assert "Restarting the router" in said[1] and "mobile data" in said[1]
    assert line_advice({"internet": 0.0, "router": 0.0}) == ["Your internet line right now: 0% of packets lost."]
    assert line_advice(None) == []


def test_horus_speaks_at_32_kbit_per_second():
    """aiortc sends Opus at 96 kbit/s; the voice shares the host's upload, 1.4 Mbit/s at the founder's (15 Dec 2026)."""
    pytest.importorskip("aiortc")
    import fractions

    import av
    from aiortc.codecs import opus

    from horus_voice.pipeline import VOICE_BITRATE, set_voice_bitrate

    assert set_voice_bitrate() and set_voice_bitrate() and VOICE_BITRATE == 32_000  # a second call changes nothing
    encoder = opus.OpusEncoder()
    assert encoder.codec.bit_rate == 32_000
    assert encoder.codec.options.get("fec") == "1" and encoder.codec.options.get("packet_loss") == "10"  # rebuilds a lost packet
    frame = av.AudioFrame(format="s16", layout="mono", samples=960)
    for plane in frame.planes:
        plane.update(bytes(plane.buffer_size))
    frame.sample_rate, frame.pts, frame.time_base = 48000, 0, fractions.Fraction(1, 48000)
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("error")  # an option the encoder did not take is a warning: it must take both
        payloads, _timestamp = encoder.encode(frame)
    assert payloads and all(isinstance(x, bytes) for x in payloads)


async def test_a_bot_that_hangs_up_is_asked_to_reconnect_the_voice(tmp_path, capsys):
    """In the live tests the bot hung up the voice ("disconnect-bot") and Recall.ai left it off: "Pipecat voice
    agent output failed ... replace the audio source to retry" (15 Dec 2026). Horus ends its side at once and asks
    the bot, twice a meeting at most, for a new voice connection, which carries the conversation over."""
    stack = live_stack(tmp_path, audio_wait_s=(5.0, 30.0, 30.0))  # a hang-up does not wait the first 5 s
    try:
        sid = (await stack.client.create_session(make_brief().to_dict(), "https://meet.google.com/abc-defg-hij", options={"voice": "recall", "audio_restarts": 2}))["session_id"]
        session = stack.service.sessions[sid]
        offer = {"sdp": OFFER_SDP, "type": "offer", "requestData": {"session_token": session_token(stack.bot)}}
        for n in range(3):
            assert (await stack.raw.post("/api/offer", json=offer)).status_code == 200
            link = stack.links[-1]
            assert session.audio_connected and len(stack.links) == n + 1
            link.bot_sends("ping: 1", json.dumps({"label": "rtvi-ai", "type": "disconnect-bot"}))
            assert await until(lambda: link.disconnects == 1 and not session.audio_connected)  # at once, not 30 s later
            assert await until(lambda: stack.bot.names().count("restart_audio") == min(n + 1, 2))
        await asyncio.sleep(0.3)
        assert stack.bot.names().count("restart_audio") == 2 and session.audio_restarts == 2 and session.audio_drops == 3
        assert all(link.disconnects == 1 for link in stack.links)  # the close it caused was not counted again
        notices = [e for e in (await stack.client.events(sid, 0, 0))["events"] if e["kind"] == "notice"]
        assert [n["code"] for n in notices].count("audio_lost") == 3 and [n["code"] for n in notices].count("audio_restart") == 2
        assert await until(lambda: any(e.get("code") == "audio_not_restored" for e in session.events))  # said at once
        assert all(path.closed for path in stack.paths[:3])  # each dropped pipeline was stopped, not left talking
        log = capsys.readouterr().out
        assert log.count("audio link closed (the meeting bot hung up its side of the audio); 1 keep-alive ping from the bot, the last ") == 3
        assert (await stack.client.act(sid, "leave"))["state"] == "ended"
    finally:
        await close_stack(stack)


async def test_a_plain_close_is_given_a_moment_before_a_new_voice_is_asked_for(tmp_path):
    """A link that simply closes may mean the meeting ended: the bot's status is read first."""
    stack = live_stack(tmp_path, audio_wait_s=(0.4, 30.0, 30.0))
    try:
        sid = (await stack.client.create_session(make_brief().to_dict(), "https://meet.google.com/abc-defg-hij", options={"voice": "recall"}))["session_id"]
        offer = {"sdp": OFFER_SDP, "type": "offer", "requestData": {"session_token": session_token(stack.bot)}}
        assert (await stack.raw.post("/api/offer", json=offer)).status_code == 200
        await stack.links[0].handlers["closed"](stack.links[0])
        await asyncio.sleep(0.15)
        assert "restart_audio" not in stack.bot.names() and not stack.service.sessions[sid].audio_connected
        assert await until(lambda: "restart_audio" in stack.bot.names(), 2.0)
        names = stack.bot.names()
        assert names.index("get_bot") < names.index("restart_audio")  # the status is read first
        assert (await stack.client.act(sid, "leave"))["state"] == "ended"
    finally:
        await close_stack(stack)


async def test_a_link_whose_keep_alive_stops_is_ended_and_reconnected(tmp_path, capsys):
    """The bot's side can vanish without a word: in the fourth live test its pings stopped 2 s after it hung up and
    the link lingered for 34 s more (15 Dec 2026)."""
    stack = live_stack(tmp_path, link_silence_s=0.3, audio_wait_s=(0.05, 30.0, 30.0))
    try:
        sid = (await stack.client.create_session(make_brief().to_dict(), "https://meet.google.com/abc-defg-hij", options={"voice": "recall"}))["session_id"]
        session = stack.service.sessions[sid]
        offer = {"sdp": OFFER_SDP, "type": "offer", "requestData": {"session_token": session_token(stack.bot)}}
        assert (await stack.raw.post("/api/offer", json=offer)).status_code == 200
        link = stack.links[0]
        for _ in range(4):
            link.bot_sends("ping: 1")
            await asyncio.sleep(0.1)
        assert session.audio_connected and link.disconnects == 0  # pings a tenth of a second apart keep it up
        assert await until(lambda: link.disconnects == 1 and not session.audio_connected, 2.0)
        assert await until(lambda: "restart_audio" in stack.bot.names())
        assert "the bot's keep-alive pings stopped 0 s ago" in capsys.readouterr().out
        audio = [e for e in (await stack.client.events(sid, 0, 0))["events"] if e["kind"] == "audio" and not e["connected"]]
        assert audio[0]["reason"].startswith("the meeting bot's keep-alive stopped")
        assert (await stack.raw.post("/api/offer", json=offer)).status_code == 200  # the bot's new connection
        assert session.audio_connected and len(stack.paths) == 2 and stack.paths[0].closed
        assert (await stack.client.act(sid, "leave"))["state"] == "ended"
    finally:
        await close_stack(stack)


async def test_a_stopped_service_always_ends_its_process(stack, monkeypatch):
    """A stopped service lingered, deaf to SIGTERM, a quarter of an hour after its server closed (15 Dec 2026)."""
    import subprocess
    import sys

    from horus_voice import app as service_app

    armed: list = []
    monkeypatch.setattr(service_app, "exit_after", armed.append)
    stack.service.server = SimpleNamespace(should_exit=False)
    stack.service.stop()
    assert stack.service.server.should_exit and armed == []  # only a service run by `serve` ends its process
    stack.service.exit_grace_s = 7.0
    response = await stack.raw.post("/control/shutdown", json={}, headers={"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 200 and response.json() == {"stopping": True}
    stack.service.stop()
    assert armed == [7.0]  # armed once
    started = time.monotonic()
    ended = subprocess.run([sys.executable, "-c", "import time\nfrom horus_voice.app import exit_after\nexit_after(0.2)\ntime.sleep(60)"], timeout=30)
    assert ended.returncode == 0 and time.monotonic() - started < 25


async def test_the_end_of_a_meeting_does_not_wait_on_a_stalled_audio_path(stack):
    sid = (await stack.client.create_session(make_brief().to_dict(), "https://meet.google.com/abc-defg-hij"))["session_id"]
    await offer_audio(stack.raw, stack.bot)
    session = stack.service.sessions[sid]
    session.options.audio_close_s = 0.3

    async def stalls() -> None:
        await asyncio.Event().wait()

    stack.paths[sid].close = stalls
    started = time.monotonic()
    left = await asyncio.wait_for(stack.client.act(sid, "leave"), 10)
    assert left["state"] == "ended" and time.monotonic() - started < 5


async def test_hang_up_skips_a_closed_link_and_bounds_any_other():
    from horus_voice.pipeline import hang_up

    class Link:
        def __init__(self, state: str) -> None:
            self.pc = SimpleNamespace(connectionState=state)
            self.calls = 0

        async def disconnect(self) -> None:
            self.calls += 1
            await asyncio.Event().wait()  # a failed peer's teardown can stall like this

    closed = Link("closed")
    await asyncio.wait_for(hang_up(closed, timeout_s=0.2), 2)
    assert closed.calls == 0
    stuck = Link("connecting")
    started = time.monotonic()
    await asyncio.wait_for(hang_up(stuck, timeout_s=0.2), 2)
    assert stuck.calls == 1 and time.monotonic() - started < 1.5


async def test_a_real_webrtc_link_that_never_connects_closes_without_hanging():
    """The library behaviour behind the stalled end of the first live test: pipecat's connect timeout closes
    a link whose peer cannot be reached, and closing it again would then wait forever."""
    aiortc = pytest.importorskip("aiortc")
    from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection

    from horus_voice.pipeline import hang_up

    remote = aiortc.RTCPeerConnection()
    remote.addTransceiver("audio", direction="sendrecv")
    await remote.setLocalDescription(await remote.createOffer())
    offer = re.sub(r"(a=candidate:\S+ \d+ \S+ \d+ )(\S+)( \d+ typ )", r"\g<1>203.0.113.7\g<3>", remote.localDescription.sdp)  # TEST-NET-3: never answers
    await remote.close()
    link = SmallWebRTCConnection(ice_servers=None, connection_timeout_secs=1)
    closed = asyncio.Event()

    @link.event_handler("closed")
    async def _closed(_link) -> None:
        closed.set()

    await link.initialize(sdp=offer, type="offer")
    await asyncio.wait_for(closed.wait(), 15)
    started = time.monotonic()
    await asyncio.wait_for(hang_up(link, timeout_s=3), 6)
    assert time.monotonic() - started < 1.0


# ---------------------------------------------------------------------- the client: fail before joining, with the fix
async def test_ensure_service_says_what_is_missing_and_how_to_fall_back(tmp_path):
    with pytest.raises(VoiceServiceError) as missing:
        await ensure_service(voice_settings(tmp_path), language="ar", start=False)
    text = str(missing.value)
    assert "RECALL_API_KEY" in text and "ANTHROPIC_API_KEY" in text and "configure-voice" in text and "HORUS_MEET_PROVIDER=meetstream" in text
    names = {m["name"] for m in missing.value.missing}
    assert {"RECALL_API_KEY", "ANTHROPIC_API_KEY"} <= names

    keys = {"RECALL_API_KEY": "test-recall", "ANTHROPIC_API_KEY": "test-anthropic", "ELEVENLABS_API_KEY": "test-eleven", "ELEVENLABS_VOICE_ID_AR": "voice-ar", "ELEVENLABS_VOICE_ID_EN": "voice-en"}
    configured = voice_settings(tmp_path, **keys)

    def down(_request):
        raise httpx.ConnectError("refused")

    with pytest.raises(VoiceServiceError, match="not answering"):
        await ensure_service(configured, transport=httpx.MockTransport(down))

    def not_ready(request):
        if request.url.path == "/health":
            return httpx.Response(200, json={"ok": True, "service": "horus-voice"})
        return httpx.Response(200, json={"ready": False, "missing": [{"name": "HORUS_VOICE_PUBLIC_URL", "fix": "start the tunnel"}]})

    with pytest.raises(VoiceServiceError, match="HORUS_VOICE_PUBLIC_URL") as unready:
        await ensure_service(configured, transport=httpx.MockTransport(not_ready))
    assert "meetstream" in str(unready.value)

    def wrong_token(request):
        if request.url.path == "/health":
            return httpx.Response(200, json={"ok": True, "service": "horus-voice"})
        return httpx.Response(401, json={"error": "unauthorised", "message": "bad token"})

    with pytest.raises(VoiceServiceError, match="control token does not match"):
        await ensure_service(configured, transport=httpx.MockTransport(wrong_token))

    def ready(request):
        if request.url.path == "/health":
            return httpx.Response(200, json={"ok": True, "service": "horus-voice"})
        return httpx.Response(200, json={"ready": True, "missing": []})

    client = await ensure_service(configured, transport=httpx.MockTransport(ready))
    await client.aclose()


# ---------------------------------------------------------------------- the realtime pipeline with fake ends
async def test_pipeline_consent_handover_and_answer(tmp_path):
    pytest.importorskip("pipecat")
    from pipecat.frames.frames import TranscriptionFrame

    from horus_voice import pipeline as realtime
    from horus_voice.session import SessionOptions, VoiceSession

    realtime.quiet_logs("ERROR")
    session = VoiceSession(make_brief(), meeting_url="https://meet.google.com/abc-defg-hij", public_url="https://voice.example.org", bot_name="Horus AI", bot=fakes.FakeRecall(), options=SessionOptions(settle_s=0.0, presence_wait_s=0.2, delegation_timeout_s=30.0, consent_reask_s=30.0))
    fk = fakes.framework_fakes()
    transport_in, transport_out = fk.transports(pace=0.02)
    model = fakes.FakeAnthropic(script=[
        fakes.reply("", tool=("record_consent", {"granted": True, "quote": "أيوه موافقة"})),
        fakes.reply("شكرا لحضرتك. إيه أكبر تحدي؟"),
        fakes.reply("ثانية واحدة أراجع النقطة دي.", tool=("hand_over", {"question": "كام شركة سجلت؟", "reason": "needs_facts"})),
    ], default="تمام.")
    settings = voice_settings(tmp_path, ANTHROPIC_API_KEY="test")
    tts = fk.FakeTTS(text_transforms=[("*", realtime.speakable_transform)])
    handle = realtime.build_voice_pipeline(session, settings, transport_in=transport_in, transport_out=transport_out, stt=None, tts=tts, anthropic_client=model, options=realtime.PipelineOptions(turn="timeout", user_speech_timeout_s=0.05, floor_quiet_s=0.05))
    await session.attach_audio(handle)
    await handle.start()
    try:
        await session.join()
        await session.on_audio_connected()

        async def participant(text: str) -> None:
            await transport_in.push_frame(TranscriptionFrame(text=text, user_id="", timestamp=datetime.now(timezone.utc).isoformat()))

        assert await until(lambda: session.state == "awaiting_consent", 5.0)
        assert tts.spoken and tts.spoken[0].startswith("أهلا بحَضْرِتك")  # the disclosure, word for word, with the Egyptian vowels of حضرتك
        await participant("أيوه موافقة")
        assert await until(lambda: session.consent_detected is not None, 5.0)
        assert session.state == "awaiting_consent"  # heard; not recorded yet
        await session.record_consent(True, given_by="STK-0001")
        assert await until(lambda: any("إيه أكبر تحدي" in t for t in tts.spoken), 5.0)
        await participant("كام شركة سجلت؟")
        assert await until(lambda: bool(session.delegations.open()), 5.0)
        assert session.delegations.open()[0].question == "كام شركة سجلت؟"
        result = await session.answer("DLG-1", "سجلت ألف ومتين شركة.")
        assert result["spoken"] is True
        assert await until(lambda: any("ألف ومتين" in t for t in tts.spoken), 5.0)
    finally:
        await session.leave(None)
        await handle.close()
    first = model.calls[0]
    assert first["thinking"] == {"type": "disabled"} and first["output_config"] == {"effort": "low"}
    assert len(first["tools"]) == 7 and first["max_tokens"] == 320
    assert "temperature" not in first and "top_p" not in first  # Haiku 5.5 refuses non-default sampling values
    heard_before = [m for m in first["messages"] if m.get("role") == "user"]
    assert all("أهلا بحضرتك" not in json.dumps(m, ensure_ascii=False) for m in heard_before)
    kinds = [e["kind"] for e in session.events]
    assert "latency" in kinds and "consent_detected" in kinds


async def test_the_pipeline_answers_the_bots_ready_handshake_and_sends_it_no_text(tmp_path):
    """Recall.ai drops the audio link when the agent never answers its RTVI client-ready (the second live
    test, 15 Dec 2026). Horus answers it, and the data channel carries signals only, never words."""
    pytest.importorskip("pipecat")
    from pipecat.frames.frames import InputTransportMessageFrame, TranscriptionFrame
    from pipecat.transports.base_transport import TransportParams

    from horus_voice import pipeline as realtime
    from horus_voice.session import SessionOptions, VoiceSession

    realtime.quiet_logs("ERROR")
    session = VoiceSession(make_brief(), meeting_url="https://meet.google.com/abc-defg-hij", public_url="https://voice.example.org", bot_name="Horus AI", bot=fakes.FakeRecall(), options=SessionOptions(settle_s=0.0, presence_wait_s=0.2, delegation_timeout_s=30.0, consent_reask_s=30.0))
    fk = fakes.framework_fakes()
    wire: list = []

    class DataChannel(fk.FakeOutput):  # what the meeting bot receives besides the audio
        async def send_message(self, frame):
            wire.append(frame.message)

    params = TransportParams(audio_in_enabled=True, audio_out_enabled=True)
    transport_in, transport_out = fk.FakeInput(params), DataChannel(params, pace=0.02)
    model = fakes.FakeAnthropic(script=[fakes.reply("", tool=("record_consent", {"granted": True, "quote": "أيوه موافق"}))], default="تمام.")
    settings = voice_settings(tmp_path, ANTHROPIC_API_KEY="test")
    handle = realtime.build_voice_pipeline(session, settings, transport_in=transport_in, transport_out=transport_out, stt=None, tts=fk.FakeTTS(), anthropic_client=model, options=realtime.PipelineOptions(turn="timeout", user_speech_timeout_s=0.05, floor_quiet_s=0.05))
    await session.attach_audio(handle)
    await handle.start()
    try:
        # the WebRTC input broadcasts the bot's data-channel messages, as SmallWebRTCInputTransport does
        await transport_in.broadcast_frame(InputTransportMessageFrame, message={"label": "rtvi-ai", "type": "client-ready", "id": "r1", "data": {"version": "1.0.0", "about": {"library": "recall"}}})
        assert await until(lambda: any(m.get("type") == "bot-ready" for m in wire), 5.0)
        await session.join()
        await session.on_audio_connected()
        assert await until(lambda: session.state == "awaiting_consent", 5.0)  # the disclosure was spoken
        await transport_in.push_frame(TranscriptionFrame(text="أيوه موافق", user_id="", timestamp=datetime.now(timezone.utc).isoformat()))
        assert await until(lambda: session.consent_detected is not None, 5.0)
    finally:
        await session.leave(None)
        await handle.close()
    kinds = {m.get("type") for m in wire}
    assert {"bot-ready", "bot-started-speaking", "bot-stopped-speaking"} <= kinds
    assert kinds <= {"bot-ready", "bot-started-speaking", "bot-stopped-speaking", "bot-interrupted", "user-started-speaking", "user-stopped-speaking"}  # signals only
    said = json.dumps(wire, ensure_ascii=False)
    assert "أهلا بحضرتك" not in said and "أيوه موافق" not in said  # neither what Horus said nor what it heard


async def test_turn_taking_settings(tmp_path):
    pytest.importorskip("pipecat")
    from horus_voice import pipeline as realtime

    settings = voice_settings(tmp_path, HORUS_VOICE_TURN_MIN_SILENCE_S="0.9", HORUS_VOICE_TURN_MAX_SILENCE_S="0.5")
    options = realtime.options_from_settings(settings)
    assert options.turn == "smart" and options.min_silence_s == 0.9 and options.max_silence_s == 0.9  # the ceiling is never below the floor
    assert voice_settings(tmp_path, HORUS_VOICE_TURN="loud").turn_mode == "smart"
    assert voice_settings(tmp_path, HORUS_VOICE_TURN="silence").turn_mode == "silence"
    assert voice_settings(tmp_path, HORUS_VOICE_TURN_MIN_SILENCE_S="20").turn_min_silence_s == 3.0


async def test_the_fast_tier_builds_the_real_claude_client(tmp_path):
    """The real Anthropic client, built without any request: an SDK that refuses an option fails here, not in a meeting."""
    pytest.importorskip("pipecat")
    from horus_voice import pipeline as realtime

    settings = voice_settings(tmp_path, ANTHROPIC_API_KEY="test-only")
    llm = realtime.make_llm(settings, "system", realtime.options_from_settings(settings))
    assert type(llm).__name__ == "AnthropicLLMService"
    client = getattr(llm, "_client", None)
    if client is not None and hasattr(client, "timeout"):
        assert client.timeout.connect == 5.0 and client.timeout.read == 30.0


# ---------------------------------------------------------------------- the self-test and the founder's live test
async def test_selftest_with_fakes_labels_every_fake(tmp_path):
    pytest.importorskip("pipecat")
    from horus_voice.selftest import run_selftest

    printed: list[str] = []
    results = await run_selftest(voice_settings(tmp_path), language="ar", turns=2, out=printed.append, force_fakes=True)
    text = "\n".join(printed)
    assert text.count("FAKE") >= 4 and "no meeting bot" in text
    assert results["real"] == {"recognition": False, "fast_tier": False, "voice": False}
    assert [t["replied"] for t in results["turns"]] == [True, True]
    assert results["turns"][1]["handed_over"] and results["model_request"]["tools"] == 7
    assert (tmp_path / "voice-home" / "selftest" / "last.json").is_file()


async def test_live_meeting_test_against_a_fake_meeting(stack, tmp_path):
    printed: list[str] = []
    stop = asyncio.Event()

    async def the_room():
        assert await until(lambda: any(name == "create_bot" for name, _ in stack.bot.calls), 5.0)
        assert (await offer_audio(stack.raw, stack.bot)).status_code == 200
        session = next(iter(stack.service.sessions.values()))
        await session.on_participant("join", "p1", "Founder")
        assert await until(lambda: session.state == "awaiting_consent", 5.0)
        await session.on_user_turn("أيوه، تمام")
        await session.detect_consent(True, "أيوه، تمام")
        assert await until(lambda: session.state == "live", 5.0)
        # the tenth live test: printing this event broke the test's own loop and took Horus out of the meeting
        await session.emit("interview_quiet", after="statement", quiet_s=8.3)
        await session.on_line_loss(9.2, 0.4)
        await session.on_line_loss(12.0, 0.0)  # within the minute: not said again
        await session.emit("reply_language", held="I'm waiting for your answer.", language="ar", then="the consent question was asked again")
        await asyncio.sleep(0.5)
        await session.on_user_turn("كام شركة سجلت؟")
        await session.hand_over("كام شركة سجلت؟", "needs_facts")
        assert await until(lambda: not session.delegations.open() and session.delegations.all(), 8.0)
        stop.set()
        return session

    room = asyncio.ensure_future(the_room())
    final = await asyncio.wait_for(meeting_test(stack.client, "https://meet.google.com/abc-defg-hij", language="ar", minutes=2, out=printed.append, poll_s=0.2, answer_after_s=0.1, record_dir=tmp_path / "records", stop=stop), 30)
    session = await room
    text = "\n".join(printed)
    assert final["state"] == "ended" and final["exit_reason"] == "stopped_by_operator"
    assert "consent answer heard" in text and "handed over to the slow tier" in text
    assert "the room was quiet for 8.3 s after Horus's own words" in text and "could not show" not in text
    assert text.count("the internet line here is losing 9% of the meeting audio coming in and 0% of Horus's voice going out") == 1
    assert "This is the line, not Horus." in text and "losing 12%" not in text
    assert "The internet line of the machine Horus runs on" not in text  # the notice for the meeting lead is not shown twice
    assert "Horus began a reply in English; the room did not hear it, and the consent question was asked again" in text
    said = stack.paths[session.id].said()
    # "Founder" states no gender: the closing thanks them with no singular address
    assert lines.line("test_answer", "ar") in said and said[-1] == lines.line("test_closing_neutral", "ar")
    records = list((tmp_path / "records").glob("LIVE-TEST-*.json"))
    assert len(records) == 1 and json.loads(records[0].read_text(encoding="utf-8"))["status"]["state"] == "ended"


async def test_live_meeting_test_presents_the_deck_then_shows_the_closing_card(stack, tmp_path):
    """The founder asked Horus, in the fifth live test, to share its screen and present (15 Dec 2026). The share is
    never stopped mid-meeting: stopping it cut the voice in the seventh."""
    printed: list[str] = []
    stop = asyncio.Event()
    deck = {"html": DECK_HTML, "notes": DECK_NOTES, "title": "Fixture"}

    async def the_room():
        assert await until(lambda: any(name == "create_bot" for name, _ in stack.bot.calls), 5.0)
        assert (await offer_audio(stack.raw, stack.bot)).status_code == 200
        await stack.raw.post(page_path(stack.bot, "voice/log"), json={"events": [{"kind": "connected", "link": 1, "after_s": 0.4, "route": "host to srflx over udp"}]})
        session = next(iter(stack.service.sessions.values()))
        await session.on_participant("join", "p1", "Founder")
        assert await until(lambda: session.state == "awaiting_consent", 5.0)
        await session.on_user_turn("أيوه، تمام")
        await session.detect_consent(True, "أيوه، تمام")
        assert session.brief.mode == "present" and "عرض الشاشة" in session.brief.disclosure_script
        # "Founder" states no gender, so Horus asks the room to introduce itself, and the share waits for it
        assert await until(lambda: any(e["kind"] == "introductions" for e in session.events), 5.0)
        await asyncio.sleep(0.6)
        assert not session.presenter.sharing
        await session.on_user_turn("أنا المهندس يوسف، مدير المشروع")
        assert (await session.note_person(None, "male", "باشمهندس يوسف", "مدير المشروع", True))["status"] == "noted"
        assert await until(lambda: session.presenter.sharing, 5.0)  # the test starts sharing once consent is in
        # the shared page loads the deck and says so; Horus presents once it has
        assert (await stack.raw.post(session.presenter.paths()["shown"], params={"v": str(session.presenter.version)})).status_code == 204
        for _ in range(2):  # the fast tier narrates each slide and moves on by itself
            await session.on_bot_turn("شرح الشريحة")
            await session.goto_slide("next", by="fast")
        assert session.presenter.slide == 3
        await session.on_bot_turn("شرح الشريحة الأخيرة")
        assert await until(lambda: not session.presenter.sharing, 5.0)
        assert session.mode == "interview" and session.presenter.closing()  # back to the conversation, the closing card up
        stop.set()
        return session

    room = asyncio.ensure_future(the_room())
    final = await asyncio.wait_for(meeting_test(stack.client, "https://meet.google.com/abc-defg-hij", language="ar", minutes=2, out=printed.append, poll_s=0.2, record_dir=tmp_path / "records", stop=stop, deck=deck, present_after_s=0.05), 30)
    session = await room
    text = "\n".join(printed)
    assert final["state"] == "ended"
    for line in ("sharing the screen: slide 1 of 3", "the deck is on the bot's screen (", "slide 2 of 3 (moved by Horus)", "slide 3 of 3 (moved by Horus)", "the presentation is over; the shared screen shows the closing card and the conversation goes on", "the bot's page connected the voice (link 1)"):
        assert line in text, line
    assert [name for name in stack.bot.names() if "screenshare" in name] == ["start_screenshare"]  # never stopped: it ends with the bot
    said = stack.paths[session.id].said()
    assert lines.line("present_start", "ar") in said and lines.line("present_stop", "ar") in said
    record = json.loads(next((tmp_path / "records").glob("LIVE-TEST-*.json")).read_text(encoding="utf-8"))
    assert [e["n"] for e in record["events"] if e["kind"] == "slide"] == [1, 2, 3, 3]


def test_the_sample_deck_for_a_presenting_test_is_three_rendered_slides(tmp_path):
    from horus_render.chrome import find_chrome

    if find_chrome() is None:
        pytest.skip("Chrome is not installed (set HORUS_CHROME to its binary)")
    from horus_voice.livetest import SAMPLE_SLIDES, sample_deck
    from horus_voice.presenter import Deck

    deck = sample_deck(tmp_path / "sample", "ar")
    built = Deck.build(deck["html"], deck["notes"], deck["title"])
    assert built.count == SAMPLE_SLIDES == 3 and sorted(built.notes) == [1, 2, 3]
    assert "الفاتورة الإلكترونية" in deck["title"]


async def test_live_test_ends_itself_when_the_audio_never_connects(tmp_path):
    settings = voice_settings(tmp_path, HORUS_VOICE_TRANSPORT="recall")
    bot = fakes.FakeRecall()
    links: list = []

    def connection_factory(_ice):
        links.append(FakeConnection())
        return links[-1]

    async def silent_pipeline(session, _settings, _connection, _messages):
        path = fakes.FakeAudioPath()
        await session.attach_audio(path)
        return path

    service = VoiceService(settings, bot=bot, pipeline_factory=silent_pipeline, connection_factory=connection_factory, control_token=TOKEN)
    transport = httpx.ASGITransport(app=create_app(service))
    client = VoiceClient("http://voice.test", TOKEN, transport=transport)
    raw = httpx.AsyncClient(transport=transport, base_url="http://voice.test")
    printed: list[str] = []

    async def the_room():
        assert await until(lambda: any(name == "create_bot" for name, _ in bot.calls), 5.0)
        await raw.post("/api/offer", json={"sdp": OFFER_SDP, "type": "offer", "requestData": {"session_token": session_token(bot)}})
        await next(iter(service.sessions.values())).on_participant("join", "p1", "Founder")
        await links[0].handlers["closed"](links[0])

    try:
        room = asyncio.ensure_future(the_room())
        final = await asyncio.wait_for(meeting_test(client, "https://meet.google.com/abc-defg-hij", out=printed.append, poll_s=0.2), 20)
        await room
        text = "\n".join(printed)
        assert final["state"] == "ended" and final["exit_reason"] == "audio_failed"
        assert "never connected" in text and "the test ends here" in text
    finally:
        await client.aclose()
        await raw.aclose()
        await service.close()


async def test_live_test_stops_waiting_when_the_end_is_never_confirmed():
    class StuckService:  # asked to leave, it never reports the meeting ended
        def __init__(self) -> None:
            self.left = False

        async def create_session(self, brief, url, bot_name=None, options=None, deck=None):
            return {"session_id": "vs_1", "state": "joining"}

        async def events(self, sid, after, wait_s=0.0):
            await asyncio.sleep(0.05)
            return {"state": "closing" if self.left else "in_call", "events": []}

        async def act(self, sid, verb, **body):
            self.left = self.left or verb == "leave"
            return {"state": "closing"}

        async def status(self, sid):
            return {"state": "closing", "latency": {}}

    stop = asyncio.Event()
    stop.set()
    printed: list[str] = []
    final = await asyncio.wait_for(meeting_test(StuckService(), "https://meet.google.com/abc-defg-hij", out=printed.append, poll_s=0.05, stop=stop, end_wait_s=0.3), 10)
    assert final["state"] == "closing" and any("did not confirm the end" in line for line in printed)


async def test_a_second_control_c_stops_the_live_test_at_once():
    import os
    import signal

    from horus_voice.livetest import install_stop_handler

    stop = asyncio.Event()

    async def waiting_for_the_meeting():
        install_stop_handler(stop)
        try:
            os.kill(os.getpid(), signal.SIGINT)
            await asyncio.sleep(0.2)
            assert stop.is_set()  # the first one asks for a polite close
            os.kill(os.getpid(), signal.SIGINT)
            await asyncio.sleep(5)
            return "kept waiting"
        except asyncio.CancelledError:
            return "stopped"
        finally:
            asyncio.get_running_loop().remove_signal_handler(signal.SIGINT)

    assert await asyncio.wait_for(asyncio.ensure_future(waiting_for_the_meeting()), 10) == "stopped"


def test_check_does_not_advise_the_fallback_that_is_already_in_force(tmp_path, monkeypatch):
    from horus_voice.selftest import run_check

    printed: list = []
    monkeypatch.setenv("HORUS_MEET_PROVIDER", "meetstream")
    assert run_check(voice_settings(tmp_path), out=printed.append) == 2
    assert "stay on the previous path meanwhile (HORUS_MEET_PROVIDER=meetstream)" in printed[-1] and "set HORUS_MEET_PROVIDER" not in printed[-1]
    printed.clear()
    monkeypatch.setenv("HORUS_MEET_PROVIDER", "voice")
    assert run_check(voice_settings(tmp_path), out=printed.append) == 2
    assert "set HORUS_MEET_PROVIDER=meetstream" in printed[-1]


def test_check_connect_tests_each_key_without_showing_it(tmp_path):
    from horus_voice.selftest import run_check

    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, request.url.path))
        if request.url.host.endswith("recall.ai"):
            return httpx.Response(401 if request.headers.get("Authorization") != "test-recall-key" else 200, json={"results": []})
        if request.url.host == "api.anthropic.com":
            return httpx.Response(200, json={"id": "claude-haiku-5-5"})
        if request.url.path == "/v1/user/subscription":
            return httpx.Response(200, json={"tier": "free"})
        if request.url.path.endswith("library-voice"):
            return httpx.Response(200, json={"name": "Library voice", "category": "professional"})
        return httpx.Response(404 if request.url.path.endswith("missing-voice") else 200, json={"name": "Test voice", "category": "premade"})

    keys = {"RECALL_API_KEY": "wrong-recall-key", "RECALL_REGION": "eu-central-1", "ANTHROPIC_API_KEY": "test-anthropic-key", "ELEVENLABS_API_KEY": "test-eleven-key", "ELEVENLABS_VOICE_ID_AR": "voice-ar", "ELEVENLABS_VOICE_ID_EN": "missing-voice"}
    printed: list = []
    code = run_check(voice_settings(tmp_path, **keys), out=printed.append, connect=True, transport=httpx.MockTransport(handler))
    text = "\n".join(printed)
    assert code == 3 and "refused in region eu-central-1" in text and "free plan" in text and "not found for this account" in text
    assert "found (Test voice)" in text and "claude-haiku-5-5 is available" in text
    printed.clear()
    assert run_check(voice_settings(tmp_path, **{**keys, "RECALL_API_KEY": "test-recall-key", "ELEVENLABS_VOICE_ID_EN": "library-voice"}), out=printed.append, connect=True, transport=httpx.MockTransport(handler)) == 3
    assert "needs a paid ElevenLabs plan" in "\n".join(printed)
    assert not any(value in text for value in keys.values() if value.startswith(("wrong", "test")))
    assert ("eu-central-1.recall.ai", "/api/v1/bot/") in seen and ("api.anthropic.com", "/v1/models/claude-haiku-5-5") in seen
    printed.clear()
    good = {**keys, "RECALL_API_KEY": "test-recall-key", "ELEVENLABS_VOICE_ID_EN": "voice-en"}
    assert run_check(voice_settings(tmp_path, **good), out=printed.append, connect=True, transport=httpx.MockTransport(handler)) == 0


def test_verify_key_checks_one_pasted_key_and_never_shows_it(tmp_path):
    from horus_voice.selftest import verify_key

    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if request.url.host.endswith("recall.ai"):
            given = request.headers.get("Authorization")
            if given == "malformed-recall-key-0001":
                return httpx.Response(400, text="<html>Bad Request</html>")
            if given == "unreachable-recall-key-01":
                raise httpx.ConnectError("no route")
            return httpx.Response(200 if given == "good-recall-key-123456" else 401, json={"results": []})
        if request.url.host == "api.anthropic.com":
            return httpx.Response(200 if request.headers.get("x-api-key") == "sk-ant-good-key-123456" else 401, json={"id": "claude-haiku-5-5"})
        return httpx.Response(200 if request.headers.get("xi-api-key") == "sk_good_eleven_key_1234" else 401, json={"tier": "starter"})

    settings = voice_settings(tmp_path, RECALL_REGION="eu-central-1", RECALL_API_KEY="the-saved-recall-key", ANTHROPIC_API_KEY="sk-ant-saved", ELEVENLABS_API_KEY="sk_saved")
    transport = httpx.MockTransport(handler)
    code, words = verify_key(settings, "recall", "good-recall-key-123456\n", transport=transport)
    assert code == 0 and words == "Recall.ai key accepted in region eu-central-1"
    assert seen == ["eu-central-1.recall.ai"]  # only the pasted key's service is asked, with the pasted key alone
    code, words = verify_key(settings, "recall", "wrong-recall-key-1234", transport=transport)
    assert code == 3 and "refused in region eu-central-1" in words and "21 characters" in words
    assert verify_key(settings, "recall", "malformed-recall-key-0001", transport=transport)[0] == 3
    code, words = verify_key(settings, "recall", "unreachable-recall-key-01", transport=transport)
    assert code == 4 and "could not be reached" in words
    code, words = verify_key(settings, "anthropic", "sk-ant-good-key-123456", transport=transport)
    assert code == 0 and "claude-haiku-5-5 is available" in words
    code, words = verify_key(settings, "anthropic", "1234567890abcdefgh", transport=transport)
    assert code == 3 and "start with sk-ant-" in words
    code, words = verify_key(settings, "elevenlabs", "sk_good_eleven_key_1234", transport=transport)
    assert code == 0 and "plan starter" in words
    seen.clear()
    code, words = verify_key(settings, "elevenlabs", "\x1b[A\x1b[Bsk_good_eleven_key_1234", transport=transport)
    assert code == 3 and "arrow-key" in words and seen == []  # never sent: the arrow keys are caught first
    assert verify_key(settings, "elevenlabs", "   ", transport=transport) == (3, "nothing was pasted")
    for value in ("good-recall-key-123456", "wrong-recall-key-1234", "sk-ant-good-key-123456", "sk_good_eleven_key_1234"):
        for service in ("recall", "anthropic", "elevenlabs"):
            assert value not in verify_key(settings, service, value, transport=transport)[1]


def test_check_connect_asks_a_slow_service_once_more(tmp_path):
    from horus_voice.selftest import connect_checks

    calls: list[str] = []

    def slow_once(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/v1/user/subscription":
            if calls.count("/v1/user/subscription") == 1:
                raise httpx.ReadTimeout("slow once", request=request)
            return httpx.Response(200, json={"tier": "starter"})
        return httpx.Response(200, json={"name": "Test voice", "category": "premade"})

    settings = voice_settings(tmp_path, ELEVENLABS_API_KEY="test-eleven-key", ELEVENLABS_VOICE_ID_AR="voice-ar")
    results = connect_checks(settings, transport=httpx.MockTransport(slow_once))
    assert ("ElevenLabs key", True, "accepted; plan starter") in results and ("Arabic voice", True, "found (Test voice)") in results
    assert calls.count("/v1/user/subscription") == 2

    def down(request: httpx.Request) -> httpx.Response:
        calls.append("down")
        raise httpx.ReadTimeout("slow", request=request)

    calls.clear()
    assert connect_checks(settings, transport=httpx.MockTransport(down)) == [("ElevenLabs key", False, "could not be reached (ReadTimeout); check the internet connection")]
    assert calls == ["down", "down"]  # asked twice, then reported


def test_selftest_joins_a_line_heard_in_pieces():
    from horus_voice.selftest import heard_since

    transcript = [{"text": "earlier", "is_bot": False}, {"text": "أنا شايف إن أكبر مشكلة", "is_bot": False}, {"text": "تمام", "is_bot": True}, {"text": " خصوصا في الأول. ", "is_bot": False}]
    assert heard_since(transcript, 1) == "أنا شايف إن أكبر مشكلة خصوصا في الأول."
    assert heard_since(transcript, 4) is None and heard_since([{"text": "", "is_bot": False}], 0) is None


def test_ensure_voice_adds_a_library_voice_once(tmp_path):
    from horus_voice.selftest import ensure_voice

    posted = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.headers.get("xi-api-key") != "sk_eleven_paid":
            return httpx.Response(401, json={"detail": {"status": "invalid_api_key"}})
        if path == "/v1/voices/in-account-voice":
            return httpx.Response(200, json={"name": "Abdullah - Professional"})
        if path.startswith("/v1/voices/") and request.method == "GET":
            return httpx.Response(400, json={"detail": {"status": "voice_not_found"}})
        if path == "/v1/shared-voices":
            assert request.url.params["search"] in ("Hazem", "unknown-voice-id")
            return httpx.Response(200, json={"voices": [{"voice_id": "EGYKu1CV0vikeTYK5zoc", "public_owner_id": "owner-1", "name": "Hazem - Polished"}, {"voice_id": "other", "public_owner_id": "owner-2", "name": "Hazel"}]})
        if path.startswith("/v1/voices/add/") and request.method == "POST":
            posted.append((path, json.loads(request.content)))
            if request.url.path.endswith("/refused-voice"):
                return httpx.Response(403, json={"detail": {"message": "This voice cannot be added on your plan"}})
            return httpx.Response(200, json={"voice_id": "EGYKu1CV0vikeTYK5zoc"})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    settings = voice_settings(tmp_path, ELEVENLABS_API_KEY="sk_eleven_paid")
    assert ensure_voice(settings, "in-account-voice", transport=transport) == (0, "Abdullah - Professional is in your ElevenLabs voices", "in-account-voice")
    assert posted == []
    code, words, kept = ensure_voice(settings, "EGYKu1CV0vikeTYK5zoc", transport=transport)
    assert code == 0 and "Hazem - Polished was added" in words and kept == "EGYKu1CV0vikeTYK5zoc"
    assert posted == [("/v1/voices/add/owner-1/EGYKu1CV0vikeTYK5zoc", {"new_name": "Hazem - Polished"})]
    code, words, _ = ensure_voice(settings, "unknown-voice-id", transport=transport)
    assert code == 3 and "neither in your ElevenLabs voices nor in the voice library" in words
    assert ensure_voice(voice_settings(tmp_path, ELEVENLABS_API_KEY="sk_wrong"), "in-account-voice", transport=transport)[0] == 3
    assert ensure_voice(voice_settings(tmp_path), "in-account-voice", transport=transport)[0] == 4
    code, words, _ = ensure_voice(voice_settings(tmp_path, ELEVENLABS_API_KEY="\x1b[Ask_eleven_paid"), "EGYKu1CV0vikeTYK5zoc", transport=transport)
    assert code == 3 and "arrow-key" in words and len(posted) == 1  # a garbled key is named, never taken for a missing voice
    garbled = httpx.MockTransport(lambda request: httpx.Response(400, text="<html>Error 400 (Bad Request)</html>"))
    code, words, _ = ensure_voice(settings, "EGYKu1CV0vikeTYK5zoc", transport=garbled)
    assert code == 3 and "could not read the key" in words


def test_verify_key_and_add_voice_commands(tmp_path, monkeypatch, capsys):
    import io

    from horus_voice import __main__ as cli

    prepared = voice_settings(tmp_path)  # made before load is replaced, which voice_settings itself calls
    monkeypatch.setattr(cli.VoiceSettings, "load", classmethod(lambda cls, *a, **k: prepared))
    monkeypatch.setattr("sys.stdin", io.StringIO("not-an-anthropic-key-at-all\n"))
    assert cli.main(["verify-key", "anthropic"]) == 3
    assert "start with sk-ant-" in capsys.readouterr().out
    assert cli.main(["add-voice", "ocqVw6LVSdCxCra4XhMH"]) == 4
    out = capsys.readouterr().out
    assert "no ElevenLabs key yet" in out and "VOICE_ID=" not in out


async def test_the_pipeline_reminds_the_fast_tier_of_the_meeting_language(tmp_path):
    """The ninth live test: one English sentence in an Arabic meeting made the fast tier answer in English. Through the
    real pipeline, the reminder reaches the model right after those words, and Arabic words get none."""
    pytest.importorskip("pipecat")
    from pipecat.frames.frames import TranscriptionFrame

    from horus_voice import pipeline as realtime
    from horus_voice.session import SessionOptions, VoiceSession

    realtime.quiet_logs("ERROR")
    session = VoiceSession(make_brief(), meeting_url="https://meet.google.com/abc-defg-hij", public_url="https://voice.example.org", bot_name="Horus AI", bot=fakes.FakeRecall(), options=SessionOptions(settle_s=0.0, presence_wait_s=0.2, delegation_timeout_s=30.0, consent_reask_s=30.0))
    fk = fakes.framework_fakes()
    transport_in, transport_out = fk.transports(pace=0.02)
    model = fakes.FakeAnthropic(script=[fakes.reply("", tool=("record_consent", {"granted": True, "quote": "أيوه موافق"}))], default="تمام.")
    settings = voice_settings(tmp_path, ANTHROPIC_API_KEY="test")
    tts = fk.FakeTTS(text_transforms=[("*", realtime.speakable_transform)])
    handle = realtime.build_voice_pipeline(session, settings, transport_in=transport_in, transport_out=transport_out, stt=None, tts=tts, anthropic_client=model, options=realtime.PipelineOptions(turn="timeout", user_speech_timeout_s=0.05, floor_quiet_s=0.05))
    await session.attach_audio(handle)
    await handle.start()
    try:
        await session.join()
        await session.on_audio_connected()

        async def participant(text: str) -> None:
            await transport_in.push_frame(TranscriptionFrame(text=text, user_id="", timestamp=datetime.now(timezone.utc).isoformat()))

        assert await until(lambda: session.state == "awaiting_consent", 5.0)
        await participant("أيوه موافق")
        assert await until(lambda: session.consent_detected is not None, 5.0)
        await session.record_consent(True, given_by="STK-0001")
        calls = len(model.calls)
        await participant("والله يمكن الـ benchmarking وأبحاث السوق")
        assert await until(lambda: len(model.calls) > calls and "benchmarking" in model.last_user_text(), 5.0)
        assert "not a request for English" not in model.last_user_text()  # Arabic with an English term: no reminder
        calls = len(model.calls)
        await participant("You can go ahead, go ahead ask.")
        assert await until(lambda: len(model.calls) > calls and "go ahead ask" in json.dumps(model.calls[-1]["messages"], ensure_ascii=False), 5.0)
        last = json.dumps(model.calls[-1]["messages"][-1], ensure_ascii=False)
        assert "go ahead ask" in last and "not a request for English" in last  # the reminder is read right after the words
        assert last.index("go ahead ask") < last.index("not a request for English")
        assert [e["heard"] for e in session.events if e["kind"] == "language_kept"] == ["en"]
        assert all("not a request" not in turn["text"] for turn in session.transcript)  # the record keeps the words only
    finally:
        await session.leave(None)
        await handle.close()
