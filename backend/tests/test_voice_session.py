"""The voice session without the realtime framework: hand-overs, the gates that mirror the integrity
rules, the meeting-bot payloads and events, and the presenter (no network)."""

import asyncio
import base64
import json
import time
from pathlib import Path

import httpx
import pytest

from horus_voice import fakes, lines, prompt, recall
from horus_voice.brief import MeetingBrief, Person, Question
from horus_voice.delegation import ANSWERED, SPOKEN_LATE, TIMED_OUT, DelegationError, DelegationQueue
from horus_voice.presenter import GOLD, OBSIDIAN, Deck, Presenter, PresenterError, idle_page, mark_svg, screen_page, slide_numbers
from horus_voice.session import GateError, SessionError, SessionOptions, VoiceSession

# A presenting deck per SPEC 4.3 (what horus-render deck writes), reduced to three slides.
DECK_HTML = '<!doctype html>\n<html lang="ar" dir="rtl">\n<head>\n<meta charset="utf-8">\n<title>Fixture deck</title>\n<style>\n  html, body { margin: 0; background: #08090B; color: #F2EEE6; font-family: sans-serif; }\n  .slide { width: 1440px; height: 810px; display: flex; align-items: center; justify-content: center; font-size: 72px; }\n  .present .slide { display: none; }\n  .present .slide.current { display: flex; }\n</style>\n</head>\n<body>\n<section class="slide cover" data-n="1"><h1>عرض تجريبي</h1></section>\n<section class="slide" data-n="2"><h2>الوضع المرجعي</h2></section>\n<section class="slide closing" data-n="3"><h2>البديل الموصى به</h2></section>\n<script>\n  // The presenting contract of SPEC 4.3, reduced to what the tests need.\n  (function () {\n    var slides = Array.prototype.slice.call(document.querySelectorAll("section.slide"));\n    var present = /[?&]present=1/.test(location.search);\n    if (present) document.body.classList.add("present");\n    function goto(n) {\n      n = Math.max(1, Math.min(slides.length, n | 0));\n      slides.forEach(function (s) { s.classList.toggle("current", Number(s.dataset.n) === n); });\n      window.horusDeck.current = n;\n      if (window.parent !== window) window.parent.postMessage({ type: "horus:slide", n: n }, "*");\n    }\n    window.horusDeck = { count: slides.length, current: 1, goto: goto,\n      next: function () { goto(window.horusDeck.current + 1); }, prev: function () { goto(window.horusDeck.current - 1); } };\n    window.addEventListener("hashchange", function () { goto(parseInt(location.hash.slice(1), 10) || 1); });\n    window.addEventListener("message", function (e) { if (e.data && e.data.type === "horus:goto") goto(e.data.n); });\n    goto(parseInt(location.hash.slice(1), 10) || 1);\n  })();\n</script>\n</body>\n</html>\n'
DECK_NOTES = '{\n  "1": "رحب بالحضور وقل إن العرض فيه ثلاث نقاط.",\n  "2": "اشرح الوضع المرجعي في جملتين.",\n  "3": "قدم البديل الموصى به واطلب القرار."\n}\n'


def write_fixture_deck(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "deck.html").write_text(DECK_HTML, encoding="utf-8")
    (folder / "deck.notes.json").write_text(DECK_NOTES, encoding="utf-8")
    return folder / "deck.html"


def make_brief(language: str = "ar", **overrides) -> MeetingBrief:
    data = dict(
        meeting_id="MTG-0003",
        title="Interview",
        kind="interview",
        language=language,
        purpose="نفهم تجربة الإدارة" if language == "ar" else "Understand the department's experience",
        questions=[Question(id="Q1", text="إيه أكبر تحدي؟" if language == "ar" else "What is the biggest challenge?", priority=1)],
        disclosure_script=lines.disclosure(language),
        participants=[Person(name="Dr. Example", role="stakeholder", stakeholder="STK-0001")],
    )
    data.update(overrides)
    return MeetingBrief(**data)


def make_session(bot=None, **options) -> VoiceSession:
    # deck_shown_wait_s: no page loads the deck here, so Horus waits only a moment for it before presenting
    opts = SessionOptions(settle_s=0.0, presence_wait_s=0.05, consent_reask_s=30.0, decline_leave_s=30.0, delegation_timeout_s=5.0, deck_shown_wait_s=0.05)
    for name, value in options.items():
        setattr(opts, name, value)
    return VoiceSession(make_brief(), meeting_url="https://meet.google.com/abc-defg-hij", public_url="https://voice.example.org", bot_name="Horus AI", bot=bot or fakes.FakeRecall(), options=opts)


async def until(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        await asyncio.sleep(0.01)
    return predicate()


async def joined_and_disclosed(session: VoiceSession) -> fakes.FakeAudioPath:
    audio = fakes.FakeAudioPath()
    await session.join()
    await session.attach_audio(audio)
    await session.on_audio_connected()
    await session.on_participant("join", "p1", "Dr. Example")
    assert await until(lambda: session.state == "awaiting_consent")
    return audio


# ---------------------------------------------------------------------- hand-overs
async def test_delegation_times_out_then_late_answer_is_flagged():
    timed_out = []

    async def on_timeout(d):
        timed_out.append(d.id)

    queue = DelegationQueue(timeout_s=0.05, on_timeout=on_timeout)
    d, created = await queue.create("How many firms have registered?", "needs_facts", asked_by="Dr. Example")
    again, created_again = await queue.create("how many firms have registered")
    assert created and not created_again and again.id == d.id  # the same question is not handed over twice
    assert await until(lambda: d.status == TIMED_OUT)
    assert timed_out == [d.id] and [x.id for x in queue.open()] == [d.id]  # still open for the record
    answered = await queue.answer(d.id, "Twelve hundred firms.")
    assert answered.status == ANSWERED and answered.late is True
    assert (await queue.mark_spoken(d.id)).status == SPOKEN_LATE
    with pytest.raises(DelegationError):
        await queue.answer(d.id, "again")
    with pytest.raises(DelegationError):
        await queue.create("   ")
    await queue.close()


async def test_answer_in_time_is_not_late_and_cancels_the_timer():
    fired = []

    async def on_timeout(d):
        fired.append(d.id)

    queue = DelegationQueue(timeout_s=0.1, on_timeout=on_timeout)
    d, _ = await queue.create("Which law applies?")
    await queue.answer(d.id, "The 2020 law.")
    await asyncio.sleep(0.2)
    assert fired == [] and d.late is False and queue.open() == []
    with pytest.raises(DelegationError, match="no hand-over"):
        queue.get("DLG-99")
    await queue.close()


# ---------------------------------------------------------------------- gates
async def test_session_refuses_a_brief_without_disclosure():
    from horus_voice.brief import BriefError

    with pytest.raises(BriefError):
        VoiceSession(make_brief(disclosure_script=""), meeting_url="https://meet.google.com/x", public_url="https://v.example.org", bot_name="Horus AI")


async def test_hearing_stays_closed_until_the_disclosure_and_nothing_runs_before_consent():
    session = make_session()
    audio = fakes.FakeAudioPath()
    await session.join()
    await session.attach_audio(audio)
    assert audio.hearing is False and audio.replies is False  # nothing is transcribed before Horus says what it is
    with pytest.raises(GateError):
        await session.record_consent(True)
    with pytest.raises(GateError):
        await session.say("hello")
    await session.on_audio_connected()
    await session.on_participant("join", "p1", "Dr. Example")
    assert await until(lambda: session.state == "awaiting_consent")
    assert audio.said()[0] == session.brief.disclosure_script
    assert audio.spoken[0]["interruptible"] is False  # the disclosure is spoken whole
    assert audio.hearing is True
    with pytest.raises(GateError, match="rule 22"):
        await session.set_mode("present")
    with pytest.raises(GateError, match="rule 22"):
        await session.present_start()
    detected = await session.detect_consent(True, "ok")
    assert detected["accepted"] is False  # nobody has answered yet
    await session.on_user_turn("أيوه، مفيش مشكلة")
    assert (await session.detect_consent(True, "أيوه، مفيش مشكلة"))["accepted"] is True
    assert session.state == "awaiting_consent"  # heard, but not recorded until the engagement side confirms
    await session.record_consent(True, given_by="STK-0001")
    assert session.state == "live" and session.consent_granted()
    assert "consent: recorded. mode: interview." in audio.noted()
    await session.leave(None)


async def test_refusal_stops_hearing_and_says_goodbye():
    session = make_session()
    audio = await joined_and_disclosed(session)
    await session.on_user_turn("لا، مش موافق")
    await session.record_consent(False, given_by="STK-0001", quote="لا، مش موافق")
    assert session.state == "declined"
    assert audio.said()[-1] == lines.line("consent_declined_neutral", "ar")  # "Dr. Example" states no gender
    assert audio.hearing is False and audio.replies is False
    # a reconnecting audio path keeps the refusal
    again = fakes.FakeAudioPath()
    await session.attach_audio(again)
    assert again.hearing is False and again.replies is False
    with pytest.raises(GateError):
        await session.set_mode("interview")
    await session.leave(None, reason="consent_declined")
    assert session.state == "ended"


async def test_hand_over_answer_and_timeout_are_spoken_in_the_meeting_language():
    session = make_session(delegation_timeout_s=0.05)
    audio = await joined_and_disclosed(session)
    await session.on_user_turn("موافق")
    await session.record_consent(True)
    await session.on_user_turn("كام شركة سجلت؟")
    told = await session.hand_over("كام شركة سجلت؟", "needs_facts", spoke_ack=False)
    assert told["status"] == "handed over" and told["id"] == "DLG-1"
    assert await until(lambda: lines.line("handover_timeout", "ar") in audio.said())
    assert audio.said()[-2] in lines.LINES["ar"]["ack"]  # the room heard that Horus is checking
    result = await session.answer("DLG-1", "سجلت ألف ومتين شركة لحد دلوقتي.")
    assert result["late"] is True and result["spoken"] is True
    assert audio.said()[-1] == lines.line("late_answer_bridge", "ar") + " سجلت ألف ومتين شركة لحد دلوقتي."
    assert session.delegations.open() == []
    kinds = [e["kind"] for e in session.events]
    assert kinds.count("delegation") >= 4  # pending, timed out, answered, spoken
    await session.leave("شكرا لحضرتك.")
    assert audio.said()[-1] == "شكرا لحضرتك."


async def test_pause_language_and_listen_mode():
    session = make_session()
    audio = await joined_and_disclosed(session)
    await session.on_user_turn("ok")
    await session.record_consent(True)
    await session.pause(True)
    assert audio.replies is False and audio.hearing is True  # paused: still listening and recording
    await session.pause(False)
    assert audio.replies is True
    await session.set_language("en")
    assert session.language == "en" and audio.language == "en"
    await session.set_mode("listen")
    assert audio.replies is False and audio.said()[-1] != ""
    with pytest.raises(SessionError):
        await session.set_mode("chat")
    await session.leave(None)


async def test_bot_status_and_participants():
    session = make_session()
    await session.join()
    await session.on_bot_status("waiting_room", "in_waiting_room")
    assert session.state == "waiting_room"
    await session.on_bot_status("in_call", "in_call_recording", updated_at="2026-12-13T10:00:05Z")
    assert session.state == "in_call"
    await session.on_bot_status("waiting_room", "in_waiting_room", updated_at="2026-12-13T10:00:01Z")  # older, delivered late
    assert session.state == "in_call"
    await session.on_participant("join", "p1", "Dr. Example", is_host=True)
    await session.on_participant("chat_message", "p1", "Dr. Example", text="الرابط هنا")
    assert [e for e in session.events if e["kind"] == "chat"][-1]["text"] == "الرابط هنا"
    await session.on_bot_status("ended", "call_ended", sub_code="call_ended_by_host")
    assert session.state == "ended" and session.exit_reason == "call_ended_by_host"


async def test_join_failure_is_reported():
    bot = fakes.FakeRecall(fail_create=recall.RecallError("Recall could not send the meeting bot (HTTP 401)", 401))
    session = make_session(bot=bot)
    with pytest.raises(recall.RecallError):
        await session.join()
    assert session.state == "failed" and session.exit_reason == "bot_not_created"


# ---------------------------------------------------------------------- presenting
async def test_presenting_needs_consent_and_follows_the_deck(tmp_path):
    session = make_session()
    audio = await joined_and_disclosed(session)
    deck_path = write_fixture_deck(tmp_path / "deliverables" / "DLV-0001")
    deck = Deck.from_files(deck_path)
    state = await session.load_deck(deck.html, json.loads(DECK_NOTES), "Fixture")
    assert state["count"] == 3 and state["slide"] == 1
    with pytest.raises(GateError):
        await session.goto_slide(2)
    await session.on_user_turn("تمام")
    await session.record_consent(True)
    started = await session.present_start()
    assert started["sharing"] is True and session.mode == "present"
    call = [c for c in session.bot.calls if c[0] == "start_screenshare"][-1]
    assert call[1] == session.presenter.screen_url("https://voice.example.org")
    assert "slide 1 of 3" in audio.noted() and "رحب بالحضور" in audio.noted()
    moved = await session.goto_slide("next")
    assert moved == {"slide": 2, "count": 3, "moved": True, "notes": "اشرح الوضع المرجعي في جملتين.", "last": False}
    assert (await session.goto_slide(9))["slide"] == 3  # stays inside the deck
    stopped = await session.present_stop()
    assert stopped["sharing"] is False and stopped["screen"] == "closing card" and session.mode == "interview"
    assert lines.line("present_stop", "ar") in audio.said()
    assert "stop_screenshare" not in session.bot.names()  # stopping the share cut the voice in the seventh live test
    again = await session.present_start(2)  # the deck comes back on the same share
    assert again["sharing"] is True and again["screen"] == "deck" and session.bot.names().count("start_screenshare") == 1
    await session.leave(None)
    assert "stop_screenshare" not in session.bot.names() and session.presenter.closing()


async def test_horus_says_it_will_share_then_presents_once_the_deck_is_on_screen(tmp_path):
    """In the tenth live test Horus spoke over the deck's download, the largest upload of a meeting, and its voice
    broke up (15 Dec 2026). It now says it will share, starts the share, and speaks to the first page once the shared
    page reports it on its screen."""
    session = make_session(deck_shown_wait_s=5.0, intro_wait_s=0.2)  # the introductions asked for after consent are not this test
    audio = await joined_and_disclosed(session)
    deck = Deck.from_files(write_fixture_deck(tmp_path / "deliverables" / "DLV-0001"))
    await session.load_deck(deck.html, json.loads(DECK_NOTES), "Fixture")
    await session.on_user_turn("تمام")
    await session.record_consent(True)
    said_when_shared: list[list[str]] = []
    share = session.bot.start_screenshare

    async def start_screenshare(bot_id, url):
        said_when_shared.append(list(audio.said()))
        return await share(bot_id, url)

    session.bot.start_screenshare = start_screenshare
    starting = asyncio.ensure_future(session.present_start())
    assert await until(lambda: bool(said_when_shared) or starting.done(), 5.0)
    assert said_when_shared, starting.exception() if starting.done() else "still starting"
    assert lines.line("present_start", "ar") in said_when_shared[0]  # said before the share began, not over the download
    await asyncio.sleep(0.3)
    assert not starting.done() and "slide 1 of 3" not in audio.noted()  # quiet while the bot loads the deck
    assert session.presenter.mark_shown(session.presenter.version)
    await asyncio.wait_for(starting, 5.0)
    assert "slide 1 of 3" in audio.noted()
    waited = [e for e in session.events if e["kind"] == "deck_shown"]
    assert len(waited) == 1 and waited[0]["shown"] is True and waited[0]["after_s"] >= 0.3
    await session.present_stop()
    began = time.monotonic()
    await session.present_start(2)  # the deck back on the same share after the closing card: on screen already
    assert time.monotonic() - began < 2.0 and [e["shown"] for e in session.events if e["kind"] == "deck_shown"] == [True, True]
    assert said_when_shared == [said_when_shared[0]]  # one share for the meeting


async def test_the_shared_page_says_when_the_deck_is_on_its_screen():
    presenter = Presenter()
    presenter.load(Deck.build(DECK_HTML, json.loads(DECK_NOTES), "Fixture"))
    assert not presenter.shown() and await presenter.wait_shown(0.05) is False
    assert presenter.mark_shown(presenter.version + 1) is False and not presenter.shown()  # not the deck loaded now
    waiting = asyncio.ensure_future(presenter.wait_shown(5.0))
    await asyncio.sleep(0.1)
    assert not waiting.done()
    assert presenter.mark_shown(presenter.version) is True
    assert await asyncio.wait_for(waiting, 1.0) is True and presenter.shown()
    presenter.load(Deck.build(DECK_HTML, json.loads(DECK_NOTES), "Fixture"))  # a new deck: the page loads it again
    assert not presenter.shown()
    page = screen_page("ar")
    assert "fetch('shown?v='+v,{method:'POST'" in page and "if(frame.getAttribute('src'))shown(version);" in page
    assert presenter.paths()["shown"] == presenter.paths()["state"].replace("/state", "/shown")


async def test_the_closing_line_does_not_thank_twice():
    """In the final live test the fast tier thanked the founder in its last reply, and the closing line thanked them
    again straight after (15 Dec 2026)."""
    session = make_session()
    audio = await joined_and_disclosed(session)
    await session.on_user_turn("تمام")
    await session.record_consent(True)
    await session.on_user_turn("آه، أولويات تانية.")
    await session.on_bot_turn("تمام، يعني الوقت اللي بيتوفر يروح لأولويات تانية. شكرا لحضرتك على الكلام.")
    await session.leave(None)
    closing = audio.said()[-1]
    assert not closing.startswith("شكر") and closing.endswith("مع السلامة.")
    # Horus thanked earlier, and the participant spoke since: the closing line thanks them in full
    other = make_session()
    audio = await joined_and_disclosed(other)
    await other.on_user_turn("تمام")
    await other.record_consent(True)
    await other.on_bot_turn("شكرا، وإيه أكتر حاجة بتاخد وقت حضرتك؟")
    await other.on_user_turn("البحث.")
    await other.leave(None)
    assert audio.said()[-1].startswith("شكر")
    assert lines.without_thanks("Thank you very much, that was very helpful. Goodbye.") == "That was very helpful. Goodbye."
    assert lines.without_thanks("شكرا لحضراتكم. هنبعت المحضر النهارده. مع السلامة.") == "هنبعت المحضر النهارده. مع السلامة."
    assert lines.without_thanks("شكرا لحضرتك.") == "شكرا لحضرتك."  # nothing but thanks: kept


def test_deck_contract_and_navigation():
    assert slide_numbers(DECK_HTML) == [1, 2, 3]
    with pytest.raises(PresenterError, match="no slides"):
        Deck.build("<html><body><div>no slides</div></body></html>")
    with pytest.raises(PresenterError, match="numbered 1 to 2"):
        Deck.build('<section class="slide" data-n="1"></section><section class="slide" data-n="3"></section>')
    presenter = Presenter()
    with pytest.raises(PresenterError):
        presenter.goto(1)
    queue = presenter.subscribe()
    presenter.load(Deck.build(DECK_HTML, DECK_NOTES))
    assert presenter.goto("next") == 2 and presenter.goto("السابق") == 1 and presenter.goto("last") == 3 and presenter.goto("slide 2") == 2
    with pytest.raises(PresenterError):
        presenter.resolve("the one with the chart")
    assert presenter.notes_for(3) == "قدم البديل الموصى به واطلب القرار."
    published = [queue.get_nowait() for _ in range(queue.qsize())]
    assert published[-1] == {"loaded": True, "slide": 2, "version": 1, "closing": False}
    assert "notes" not in presenter.page_state()  # the shared page never sees the notes
    paths = presenter.paths()
    assert paths["screen"].startswith("/stage/") and len(presenter.token) >= 32


def test_idle_and_screen_pages_use_the_brand():
    page = idle_page()
    assert OBSIDIAN in page and GOLD in page and mark_svg() in page
    assert OBSIDIAN.upper() == "#08090B" and GOLD.upper() == "#D4AE5A"
    repo_mark = Path(__file__).resolve().parents[2] / "brand" / "assets" / "horus-mark.svg"
    if repo_mark.is_file():
        assert mark_svg() == repo_mark.read_text(encoding="utf-8")[repo_mark.read_text(encoding="utf-8").index("<svg"):].strip()
    screen = screen_page()
    assert "present=1" in screen and "horus:goto" in screen and OBSIDIAN in screen
    assert 'id="closing"' in screen and "أسئلة ونقاش" in screen and "s.closing" in screen  # the closing card, until Horus leaves
    assert "Questions and discussion" in screen_page("en")


# ---------------------------------------------------------------------- the meeting bot
def test_create_bot_body():
    page = recall.create_bot_body(meeting_url="https://meet.google.com/abc-defg-hij", bot_name="Horus AI", public_url="https://voice.example.org/", session_token="tok123", session_id="vs_1", camera_jpeg=b"\xff\xd8tile", camera_url="https://voice.example.org/stage/s1/camera")
    # Horus's page as the bot's camera tile carries the voice; no audio source, so the page gets the meeting's sound
    assert page["output_media"] == {"camera": {"kind": "webpage", "config": {"url": "https://voice.example.org/stage/s1/camera"}}} and "automatic_video_output" not in page
    with pytest.raises(recall.RecallError, match="address"):
        recall.create_bot_body(meeting_url="https://meet.google.com/abc-defg-hij", bot_name="Horus AI", public_url="https://voice.example.org", session_token="t", session_id="vs_3")
    body = recall.create_bot_body(meeting_url="https://meet.google.com/abc-defg-hij", bot_name="Horus AI", public_url="https://voice.example.org/", session_token="tok123", session_id="vs_1", camera_jpeg=b"\xff\xd8tile", chat_text="Horus is an AI agent.", voice="recall")
    audio = body["output_media"]["audio"]
    assert audio == {"kind": "pipecat", "config": {"url": "https://voice.example.org/api/offer", "body": {"session_token": "tok123"}}}
    assert list(body["output_media"]) == ["audio"]  # the voice agent alone: no camera or screenshare source beside it
    assert body["automatic_video_output"] == {"in_call_recording": {"kind": "jpeg", "b64_data": base64.b64encode(b"\xff\xd8tile").decode()}}
    assert "automatic_video_output" not in recall.create_bot_body(meeting_url="https://meet.google.com/abc-defg-hij", bot_name="Horus AI", public_url="https://voice.example.org", session_token="t", session_id="vs_2", voice="recall")
    assert body["recording_config"]["retention"] is None  # Recall keeps nothing
    endpoint = body["recording_config"]["realtime_endpoints"][0]
    assert endpoint["type"] == "websocket" and endpoint["url"] == "wss://voice.example.org/recall/realtime?token=tok123"
    assert set(endpoint["events"]) == set(recall.REALTIME_EVENTS)
    assert body["chat"]["on_bot_join"]["message"] == "Horus is an AI agent."
    assert body["automatic_leave"]["waiting_room_timeout"] == 600 and body["metadata"] == {"horus_session": "vs_1"}
    assert recall.screenshare_body("https://x.example/screen") == {"screenshare": {"kind": "webpage", "config": {"url": "https://x.example/screen"}}}
    assert len(recall.chat_body("x" * 900)["message"]) == recall.CHAT_LIMIT


def test_the_camera_tile_is_the_mark_on_obsidian():
    from io import BytesIO

    from PIL import Image

    from horus_voice.presenter import TILE_SIZE, camera_tile_jpeg

    data = camera_tile_jpeg()
    assert data[:2] == b"\xff\xd8" and len(base64.b64encode(data)) < 1_835_008  # a JPEG within Recall's limit
    tile = Image.open(BytesIO(data)).convert("RGB")
    assert tile.size == TILE_SIZE
    assert all(abs(a - b) <= 6 for a, b in zip(tile.getpixel((8, 8)), (0x08, 0x09, 0x0B)))  # obsidian ground
    width, height = TILE_SIZE

    def gold(pixel) -> bool:
        return all(abs(a - b) <= 24 for a, b in zip(pixel, (0xD4, 0xAE, 0x5A)))

    middle = tile.crop((width // 2 - 120, height // 2 - 120, width // 2 + 120, height // 2 + 120))
    assert sum(1 for pixel in middle.getdata() if gold(pixel)) > 2000  # the mark, in gold, in the middle
    assert not any(gold(tile.getpixel((x, y))) for x in range(0, width, 20) for y in range(0, height, 20) if abs(x - width // 2) > 140 or abs(y - height // 2) > 140)


def test_the_bot_shows_horus_page_and_the_fallback_sends_only_the_voice():
    """Horus's page is the bot's camera tile and its voice. With Recall.ai's own voice client, any picture in the camera
    seemed to make it drop the voice (15 Dec 2026), so it sends the voice alone unless told to show the still tile."""
    page = VoiceSession(make_brief(), meeting_url="https://meet.google.com/abc-defg-hij", public_url="https://voice.example.org", bot_name="Horus AI", bot=fakes.FakeRecall(), options=SessionOptions(camera_tile=True))
    body = page.create_body()
    assert body["output_media"] == {"camera": {"kind": "webpage", "config": {"url": page.presenter.camera_url("https://voice.example.org")}}} and "automatic_video_output" not in body
    plain = VoiceSession(make_brief(), meeting_url="https://meet.google.com/abc-defg-hij", public_url="https://voice.example.org", bot_name="Horus AI", bot=fakes.FakeRecall(), options=SessionOptions(voice="recall"))
    assert "automatic_video_output" not in plain.create_body() and list(plain.create_body()["output_media"]) == ["audio"]
    tiled = VoiceSession(make_brief(), meeting_url="https://meet.google.com/abc-defg-hij", public_url="https://voice.example.org", bot_name="Horus AI", bot=fakes.FakeRecall(), options=SessionOptions(voice="recall", camera_tile=True))
    assert tiled.create_body()["automatic_video_output"]["in_call_recording"]["kind"] == "jpeg"


async def test_a_disclosure_cut_off_by_a_dropped_link_is_not_counted_and_is_said_again():
    """The fourth live test lost the audio 3 s into the disclosure, yet went on to wait for consent as if it had
    been heard (15 Dec 2026). A cut disclosure counts as unspoken and is said again, in full, on the next link."""
    session = make_session()
    first = fakes.FakeAudioPath()

    async def the_link_drops(_text: str) -> None:
        first.while_speaking = None
        await session.on_audio_disconnected("the meeting bot hung up its side of the audio")

    first.while_speaking = the_link_drops
    await session.join()
    await session.attach_audio(first)
    await session.on_audio_connected()
    await session.on_participant("join", "p1", "Dr. Example")
    assert await until(lambda: any(e["kind"] == "notice" and e.get("code") == "disclosure_cut" for e in session.events))
    assert session.state == "in_call" and session.disclosed_at is None and session.consent is None
    assert first.said() == [session.brief.disclosure_script] and not first.replies and not first.hearing
    second = fakes.FakeAudioPath()
    await session.attach_audio(second)
    await session.on_audio_connected()
    assert await until(lambda: session.state == "awaiting_consent")
    assert second.said() == [lines.line("audio_back_restart", "ar"), session.brief.disclosure_script] and second.replies and second.hearing
    assert session.audio_drops == 1 and first.closed
    await session.leave(None)


async def test_when_the_audio_returns_horus_says_it_dropped_and_asks_again():
    """In the fifth live test the voice came back after 6 s and Horus said nothing until the founder asked whether
    it could hear him; his answer to the consent question was lost in the gap (15 Dec 2026)."""
    session = make_session()
    first = await joined_and_disclosed(session)
    await session.on_audio_disconnected("the meeting bot hung up its side of the audio")
    second = fakes.FakeAudioPath()
    await session.attach_audio(second)
    await session.on_audio_connected()
    reask = lines.line("audio_back_short", "ar") + " " + lines.line("consent_reask", "ar")
    assert await until(lambda: second.said() == [reask])
    assert first.said() == [session.brief.disclosure_script]  # the disclosure is not repeated once heard
    assert any("dropped for a few seconds" in n["text"] for n in second.notes)
    await session.record_consent(True)
    assert session.state == "live"
    await session.on_audio_disconnected("the meeting bot's keep-alive stopped 10 s ago")
    third = fakes.FakeAudioPath()
    await session.attach_audio(third)
    await session.on_audio_connected()
    assert await until(lambda: lines.line("audio_back", "ar") in third.said())
    await session.pause(True)
    await session.on_audio_disconnected("the audio connection closed")
    fourth = fakes.FakeAudioPath()
    await session.attach_audio(fourth)
    await session.on_audio_connected()
    await asyncio.sleep(0.1)
    assert fourth.said() == []  # told to keep quiet, it keeps quiet
    await session.leave(None)


async def test_while_the_voice_is_down_the_slide_holds_and_cut_words_are_marked():
    """The sixth live test (15 Dec 2026): with no reconnect left, the dropped pipeline moved a slide and narrated into
    the dead link, and its words went into the transcript as said. When the voice returns mid-presentation, Horus
    says it dropped and presents the slide on screen again."""
    session = make_session()
    audio = await joined_and_disclosed(session)
    await session.load_deck(DECK_HTML, json.loads(DECK_NOTES), "Fixture")
    await session.record_consent(True)
    await session.present_start()
    await session.goto_slide("next", by="fast")
    assert session.presenter.slide == 2
    await session.on_audio_disconnected("the meeting bot hung up its side of the audio")
    assert session.last_link_s is not None and session.last_link_s >= 0
    with pytest.raises(GateError, match="voice is down"):
        await session.goto_slide("next", by="fast")
    assert session.presenter.slide == 2
    cut = await session.on_bot_turn("على الشاشة دلوقتي الشريحة الثانية")
    assert cut["interrupted"] is True and cut["audio_dropped"] is True
    back = fakes.FakeAudioPath()
    await session.attach_audio(back)
    await session.on_audio_connected()
    assert await until(lambda: lines.line("audio_back", "ar") in back.said())
    assert await until(lambda: "slide 2 of 3" in back.noted() and "اشرح الوضع المرجعي" in back.noted())
    assert "still on screen at slide 2 of 3" in back.noted()
    heard = await session.on_bot_turn("نكمل الشريحة الثانية")
    assert heard["interrupted"] is False and "audio_dropped" not in heard
    assert (await session.goto_slide("next", by="fast"))["slide"] == 3  # with the voice back, it moves on again
    await session.leave(None)


async def test_nothing_can_be_marked_before_consent():
    """The sixth live test's fast tier marked the founder's yes as a decision instead of recording the consent,
    then thanked him as if it had (15 Dec 2026). Before consent there is no record to mark."""
    session = make_session()
    await joined_and_disclosed(session)
    refused = await session.mark("decision", "Participant gave clear consent to continue")
    assert refused["status"] == "not marked" and "record_consent" in refused["reason"]
    assert session.marks == []
    await session.record_consent(True)
    assert (await session.mark("decision", "Phase one starts in March"))["status"] == "marked"
    assert [m["label"] for m in session.marks] == ["decision"]
    await session.leave(None)


def test_the_consent_and_mark_tools_point_at_each_other():
    tools = {t["name"]: t["description"] for t in prompt.TOOLS}
    assert "the only way to record that answer" in tools["record_consent"]
    assert "Not for the answer to the consent question" in tools["mark_for_record"]


async def test_reconnecting_the_voice_stops_the_failed_source_then_starts_a_new_one():
    seen: list = []
    stop_fails = [True]

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, json.loads(request.content or b"null")))
        if request.method == "DELETE" and stop_fails[0]:
            return httpx.Response(400, json={"detail": "no audio output to stop"})
        return httpx.Response(200, json={})

    client = recall.RecallClient("key-for-tests", "eu-central-1", transport=httpx.MockTransport(handler))
    try:
        await client.restart_audio("b1", "https://voice.example.org/", "tok")  # a stop that fails does not matter
        stop_fails[0] = False
        await client.restart_audio("b1", "https://voice.example.org", "tok")
    finally:
        await client.aclose()
    start = {"audio": {"kind": "pipecat", "config": {"url": "https://voice.example.org/api/offer", "body": {"session_token": "tok"}}}}
    path = "/api/v1/bot/b1/output_media/"
    assert seen == [("DELETE", path, {"audio": True}), ("POST", path, start)] * 2


async def test_reloading_the_page_replaces_the_bots_camera():
    seen: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, json.loads(request.content or b"null")))
        return httpx.Response(400 if request.method == "DELETE" else 200, json={})

    client = recall.RecallClient("key-for-tests", "eu-central-1", transport=httpx.MockTransport(handler))
    try:
        await client.restart_camera("b1", "https://voice.example.org/stage/s1/camera")  # a stop that fails does not matter
    finally:
        await client.aclose()
    path = "/api/v1/bot/b1/output_media/"
    assert seen == [("DELETE", path, {"camera": True}), ("POST", path, {"camera": {"kind": "webpage", "config": {"url": "https://voice.example.org/stage/s1/camera"}}})]


def test_webhook_signature():
    secret = "whsec_" + base64.b64encode(b"0123456789abcdef0123456789abcdef").decode()
    payload = json.dumps({"event": "bot.in_call_recording", "data": {"data": {"code": "in_call_recording"}, "bot": {"id": "b1"}}})
    now = int(time.time())
    headers = {"webhook-id": "msg_1", "webhook-timestamp": str(now), "webhook-signature": "v1,bad " + recall.sign(secret, "msg_1", now, payload)}
    assert recall.verify_signature(secret, headers, payload.encode())
    assert recall.verify_signature(secret, {k.replace("webhook", "svix"): v for k, v in headers.items()}, payload)
    assert not recall.verify_signature(secret, headers, payload + " ")
    assert not recall.verify_signature(secret, {**headers, "webhook-timestamp": str(now - 3600)}, payload)
    assert not recall.verify_signature("", headers, payload)
    assert not recall.verify_signature(secret, {"webhook-id": "msg_1"}, payload)


def test_status_and_realtime_parsing():
    event = recall.parse_status_webhook({"event": "bot.call_ended", "data": {"data": {"code": "call_ended", "sub_code": "bot_kicked_from_call", "updated_at": "2026-12-13T10:00:00Z"}, "bot": {"id": "b1", "metadata": {"horus_session": "vs_1"}}}})
    assert (event.state, event.bot_id, event.meaning, event.metadata) == ("ended", "b1", "a participant removed Horus from the meeting", {"horus_session": "vs_1"})
    assert recall.parse_status_webhook({"event": "transcript.data"}) is None
    assert recall.parse_status_webhook(b"not json") is None
    latest = recall.status_from_bot({"id": "b1", "status_changes": [{"code": "joining_call"}, {"code": "in_waiting_room", "created_at": "t2"}]})
    assert (latest.state, latest.updated_at) == ("waiting_room", "t2")
    assert recall.status_from_bot({"id": "b1"}) is None
    rt = recall.parse_realtime_event(json.dumps({"event": "participant_events.chat_message", "data": {"data": {"participant": {"id": 7, "name": "Dr. Example", "is_host": True}, "timestamp": {"absolute": "2026-12-13T10:00:00Z"}, "data": {"text": "hello"}}, "bot": {"id": "b1"}}}))
    assert (rt.kind, rt.participant_id, rt.name, rt.is_host, rt.text, rt.bot_id) == ("chat_message", "7", "Dr. Example", True, "hello", "b1")
    assert recall.parse_realtime_event({"event": "bot.done"}) is None


async def test_recall_client_requests_and_errors():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("authorization"), request.content))
        if request.url.path == "/api/v1/bot/" and len(seen) == 1:
            return httpx.Response(507, json={"detail": "no bots"})
        if request.url.path == "/api/v1/bot/":
            return httpx.Response(201, json={"id": "bot-1"})
        if request.url.path.endswith("/leave_call/"):
            return httpx.Response(401, text="Invalid API key test-key-123")
        return httpx.Response(200, json={})

    client = recall.RecallClient("test-key-123", "eu-central-1", transport=httpx.MockTransport(handler))
    assert client.base_url == "https://eu-central-1.recall.ai"
    created = await client.create_bot({"meeting_url": "https://meet.google.com/x"}, backoff_s=0.0)
    assert created == {"id": "bot-1"} and len(seen) == 2  # 507 is retried
    assert seen[1][2] == "test-key-123"
    await client.start_screenshare("bot-1", "https://v.example.org/stage/t/screen")
    assert seen[-1][:2] == ("POST", "/api/v1/bot/bot-1/output_media/")
    await client.stop_screenshare("bot-1")
    assert seen[-1][0] == "DELETE" and json.loads(seen[-1][3]) == {"screenshare": True}
    with pytest.raises(recall.RecallError) as failure:
        await client.leave("bot-1")
    assert failure.value.status == 401 and "RECALL_REGION" in str(failure.value) and "test-key-123" not in (failure.value.detail or "")
    await client.aclose()
    with pytest.raises(recall.RecallError, match="RECALL_REGION"):
        recall.RecallClient("k", "mars-1")
    with pytest.raises(recall.RecallError, match="not set"):
        recall.RecallClient("", "us-west-2")


async def test_disclosure_is_spoken_once_when_two_callers_race():
    session = make_session(presence_wait_s=30.0)
    audio = fakes.FakeAudioPath()
    await session.join()
    await session.attach_audio(audio)
    await session.on_audio_connected()
    first, second = await asyncio.gather(session.disclose(), session.disclose())
    assert sorted([first["already"], second["already"]]) == [False, True]
    assert audio.said() == [session.brief.disclosure_script]
    await session.leave(None)


async def test_late_joiner_is_told_what_horus_is():
    session = make_session()
    await joined_and_disclosed(session)
    await session.on_participant("join", "p2", "Eng. Second")
    notice = [e for e in session.events if e["kind"] == "notice" and e.get("code") == "late_joiner"][-1]
    assert lines.line("late_joiner_neutral", "ar") in notice["message"] and "Eng. Second" in notice["message"]  # no gender stated
    await session.on_participant("join", "p3", "Mona Ahmed")
    notice = [e for e in session.events if e["kind"] == "notice" and e.get("code") == "late_joiner"][-1]
    assert "أهلا بحضرتِك" in notice["message"] and "لحضرتِك" in notice["message"]  # spoken to her, with her vowel
    await session.leave(None)


async def test_leave_without_closing_text_says_the_standard_closing():
    session = make_session()
    audio = await joined_and_disclosed(session)
    await session.on_user_turn("موافق")
    await session.record_consent(True)
    await session.leave(None)
    assert audio.said()[-1] == lines.line("closing_interview_neutral", "ar") and session.state == "ended"  # no gender stated
    quiet = make_session()
    audio = await joined_and_disclosed(quiet)
    await quiet.leave(None, reason="not_admitted")
    assert lines.line("closing_interview", "ar") not in audio.said()


async def test_an_empty_room_is_reported_and_nothing_is_said():
    session = make_session(empty_room_notice_s=(0.2,), empty_room_wait_s=30.0)
    audio = fakes.FakeAudioPath()
    await session.join()
    session.realtime_connected = True
    await session.attach_audio(audio)
    await session.on_audio_connected()
    assert await until(lambda: any(e.get("code") == "empty_room" for e in session.events if e["kind"] == "notice"))
    assert session.disclosed_at is None and audio.said() == []
    await session.leave(None, reason="no_show")
    assert session.state == "ended" and audio.said() == []


async def test_a_bot_that_leaves_because_nobody_came_reports_a_no_show():
    session = make_session()
    await session.join()
    await session.on_bot_status("ended", "call_ended", sub_code="timeout_exceeded_noone_joined", meaning=recall.SUB_CODE_MEANING["timeout_exceeded_noone_joined"])
    assert session.state == "ended" and session.exit_reason == "no_show"
