"""The meeting bot's own page (voice "page", 15 Dec 2026) and the fixes made with it to four faults of the seventh
live test: a sound that cut Horus off and made it ask the founder to repeat, a slide left in silence, a summary
spoken over the next slide, and a tool's name spoken aloud."""

import asyncio
import json
import re
import time
from types import SimpleNamespace

import pytest

from horus_voice import botpage, fakes, lines, prompt
from horus_voice.config import voice_transport
from horus_voice.presenter import OBSIDIAN, Deck
from horus_voice.textguard import speakable
from test_voice_service import voice_settings
from test_voice_session import DECK_NOTES, joined_and_disclosed, make_session, until, write_fixture_deck


# ---------------------------------------------------------------------- the page
def test_the_embedded_fonts_hold_every_word_the_bot_pages_show():
    """The tile's words are set in subsets of the brand fonts, so the bot's browser needs no font of its own. A word
    changed without rebuilding them (brand/tools/build_voice_fonts.py) fails here."""
    from fontTools.ttLib import TTFont

    for name, spec in botpage.FONTS.items():
        font = TTFont(str(botpage.ASSETS / spec["file"]))
        cmap = font.getBestCmap()
        missing = sorted({ch for ch in botpage.font_text(name) if ord(ch) not in cmap})
        assert missing == [], (name, missing)
        assert font.flavor == "woff2" and (botpage.ASSETS / spec["file"]).stat().st_size < 20_000
        assert "GSUB" in font if "arabic" in name else True  # the joining forms travel with the Arabic subset
    faces = botpage.font_faces()
    assert faces.count("@font-face") == 2 and "font/woff2;base64," in faces


def test_the_voice_page_is_the_brand_tile_with_its_own_voice_client():
    page = botpage.voice_page("ar", [{"urls": "stun:stun.l.google.com:19302"}, {"urls": "turn:relay.example.org", "username": "u", "credential": "c", "extra": "dropped"}])
    assert page.startswith("<!doctype html>") and 'lang="ar" dir="rtl"' in page and OBSIDIAN in page
    for words in botpage.TILE_TEXT["ar"].values():
        if words != botpage.TILE_TEXT["ar"]["discussion"]:
            assert words in page
    assert "<svg" in page and "horus-lockup" not in page  # the lockup itself, inline
    config = json.loads(re.search(r'<script type="application/json" id="horus-config">(.*?)</script>', page).group(1))
    assert config == {"ice": [{"urls": "stun:stun.l.google.com:19302"}, {"urls": "turn:relay.example.org", "username": "u", "credential": "c"}]}
    script = botpage.voice_script()
    for needed in ('fetch("voice/offer"', '"voice/log"', '"rtvi-ai"', '"client-ready"', '"ping"', "peerLeft", "getUserMedia", "status === 410", "replaceTrack"):
        assert needed in script, needed
    assert "http://" not in script and "https://" not in script  # nothing from anywhere else: the page talks only to its own origin
    assert "status === 404" not in script  # the tunnel answers 404 while it is down: only the service's 410 ends the page
    assert "failures <= 10" in script and ": 5000;" in script  # it never gives up, it slows down
    assert '"meeting_audio_slow"' in script and "replaceTrack" in script  # a slow microphone does not hold the link back
    english = botpage.voice_page("en")
    assert 'lang="en" dir="ltr"' in english and "AI agent" in english and "Recording" in english


def test_config_cannot_close_its_script_element():
    page = botpage.voice_page("ar", [{"urls": "stun:x</script><script>alert(1)</script>"}])
    assert "</script><script>alert(1)" not in page and "<\\/script>" in page


def test_the_voice_transport_setting(tmp_path):
    assert voice_settings(tmp_path).voice_transport == "page"
    assert voice_settings(tmp_path, HORUS_VOICE_TRANSPORT="recall").voice_transport == "recall"
    assert voice_settings(tmp_path, HORUS_VOICE_TRANSPORT="anything").voice_transport == "page"
    assert voice_transport("Pipecat") == "recall" and voice_transport(None) == "page"
    assert voice_settings(tmp_path).describe()["HORUS_VOICE_TRANSPORT"].startswith("page")


def test_what_the_page_reports_is_cleaned_before_the_log():
    from horus_voice.app import page_value

    assert page_value("NotAllowedError: <b>denied</b>\n10.1.2.3") == "NotAllowedError: bdenied/b10.1.2.3"
    assert page_value(True) is True and page_value(10**12) == 10**9 and page_value(0.123456) == 0.12 and page_value(float("nan")) is None
    assert len(page_value("x" * 500)) == 80


async def test_a_replaced_links_pipeline_that_never_started_is_not_a_failure():
    """The page replaces a link that does not come up in time; its pipeline then never starts, and that must not read
    as Horus being unable to hear or speak (the live test ends the meeting on pipeline_failed)."""
    from horus_voice.app import watch_pipeline_start

    class NeverStarts(fakes.FakeAudioPath):
        def __init__(self) -> None:
            super().__init__()
            self.closed = False

        async def wait_started(self) -> None:
            await asyncio.sleep(0.05)
            raise RuntimeError("the audio pipeline did not start within 25 seconds")

        async def close(self) -> None:
            self.closed = True

    session = make_session()
    first = NeverStarts()
    await session.attach_audio(first)
    watching = asyncio.ensure_future(watch_pipeline_start(session, first))
    await session.attach_audio(fakes.FakeAudioPath())  # the page opened a new link
    await watching
    assert first.closed and not [e for e in session.events if e.get("code") == "pipeline_failed"]
    alone = NeverStarts()
    await session.attach_audio(alone)
    await watch_pipeline_start(session, alone)  # still the meeting's only voice: a real failure
    assert [e["message"] for e in session.events if e.get("code") == "pipeline_failed"] == ["The audio pipeline did not start: the audio pipeline did not start within 25 seconds"]


# ---------------------------------------------------------------------- what reaches the voice
def test_a_tools_name_is_never_spoken():
    assert speakable("تمام، mark_for_record هسجل ده.") == "تمام، هسجل ده."
    assert speakable("call change_slide now") == "call now"
    assert speakable("Q3 and A2 stay; so do e-invoicing and 2026.") == "Q3 and A2 stay; so do e-invoicing and 2026."
    for tool in prompt.TOOLS:
        assert tool["name"] not in speakable(f"قبل {tool['name']} وبعد")
    system = prompt.system_prompt(make_session().brief)
    assert "never write the name of a tool" in system and "Never repeat or summarise what you have already said" in system
    assert "Never summarise a slide you have already presented" in system


def test_the_closing_line_no_longer_announces_a_stop():
    assert "هوقف" not in lines.line("present_stop", "ar") and "الأسئلة والنقاش" in lines.line("present_stop", "ar")
    assert "stop sharing" not in lines.line("present_stop", "en")


# ---------------------------------------------------------------------- turn taking
def test_a_turn_starts_on_words_and_an_empty_one_is_not_answered_with_a_request_to_repeat():
    pytest.importorskip("pipecat")
    from pipecat.turns.user_start import MinWordsUserTurnStartStrategy

    from horus_voice import pipeline as realtime

    for turn in ("timeout", "silence"):
        params = realtime._user_params(realtime.PipelineOptions(turn=turn))
        start = params.user_turn_strategies.start
        assert len(start) == 1 and isinstance(start[0], MinWordsUserTurnStartStrategy) and start[0]._min_words == 2
        assert params.empty_user_turn.interrupted_prompt == prompt.EMPTY_TURN_PROMPT and params.empty_user_turn.idle_prompt is None
    assert "do not ask anyone to repeat" in prompt.EMPTY_TURN_PROMPT and prompt.EMPTY_TURN_PROMPT.startswith("<backstage>")


def test_quiet_is_measured_from_the_last_word_either_way():
    pytest.importorskip("pipecat")
    from horus_voice.pipeline import _State

    st = _State()
    st.last_user_stop = st.last_bot_stop = st.last_llm_end = time.monotonic() - 5.0
    assert 4.9 < st.quiet_for() < 6.0
    st.bot_speaking = True
    assert st.quiet_for() == 0.0
    st.bot_speaking, st.reply_pending_at = False, time.monotonic()
    assert st.quiet_for() == 0.0  # words written and not heard yet
    st.reply_pending_at = time.monotonic() - 10.0
    assert st.quiet_for() > 4.9


# ---------------------------------------------------------------------- the slide changes after its words
def _slide_tool(st, moved: list):
    from horus_voice.pipeline import VoicePipeline

    handle = object.__new__(VoicePipeline)
    handle._st, handle._closed = st, False

    async def goto_slide(to, by="backstage", narrate=True):
        moved.append((to, by, st.bot_speaking, time.monotonic()))
        return {"slide": 2, "count": 3, "moved": True, "notes": "brief", "last": False}

    handle.session = SimpleNamespace(goto_slide=goto_slide)
    results: list = []

    async def result_callback(result, properties=None):
        results.append((result, properties.run_llm if properties else None))

    return handle, results, SimpleNamespace(arguments={"to": "next"}, result_callback=result_callback)


async def test_a_slide_changes_once_the_words_before_it_have_been_heard():
    pytest.importorskip("pipecat")
    from horus_voice.pipeline import _State

    st = _State()
    st.replies, st.response_text, st.response_starts = True, True, st.bot_starts
    moved: list = []
    handle, results, params = _slide_tool(st, moved)
    call = asyncio.ensure_future(handle.tool_change_slide(params))
    await asyncio.sleep(0.15)
    assert moved == []  # the words are not out yet
    st.bot_speaking, st.bot_starts = True, st.bot_starts + 1
    await asyncio.sleep(0.3)
    assert moved == []  # still being spoken
    stopped = time.monotonic()
    st.bot_speaking = False
    await asyncio.wait_for(call, 5)
    assert len(moved) == 1 and moved[0][:3] == ("next", "fast", False) and moved[0][3] - stopped >= 0.35
    assert results[0][0]["slide"] == "2 of 3" and results[0][1] is True


async def test_a_slide_does_not_change_when_its_words_are_cut_off():
    pytest.importorskip("pipecat")
    from horus_voice.pipeline import _State

    st = _State()
    st.replies, st.response_text, st.response_starts, st.response_cuts = True, True, st.bot_starts, st.interruptions
    moved: list = []
    handle, results, params = _slide_tool(st, moved)
    call = asyncio.ensure_future(handle.tool_change_slide(params))
    await asyncio.sleep(0.05)
    st.bot_speaking, st.bot_starts = True, st.bot_starts + 1
    await asyncio.sleep(0.05)
    st.interruptions += 1  # a participant asks a question
    st.bot_speaking = False
    await asyncio.wait_for(call, 5)
    assert moved == [] and "interrupted" in results[0][0]["error"] and results[0][1] is False


async def test_a_silent_slide_change_is_not_held_back():
    pytest.importorskip("pipecat")
    from horus_voice.pipeline import _State

    st = _State()
    st.replies, st.response_text = True, False
    moved: list = []
    handle, _results, params = _slide_tool(st, moved)
    started = time.monotonic()
    await asyncio.wait_for(handle.tool_change_slide(params), 5)
    assert len(moved) == 1 and moved[0][3] - started < 0.2


# ---------------------------------------------------------------------- never a silent room while presenting
async def test_a_quiet_room_over_a_slide_is_told_to_go_on(tmp_path):
    session = make_session(present_quiet_s=0.3)
    audio = await joined_and_disclosed(session)
    deck = Deck.from_files(write_fixture_deck(tmp_path / "deliverables" / "DLV-0001"))
    await session.load_deck(deck.html, json.loads(DECK_NOTES), "Fixture")
    await session.on_user_turn("تمام")
    await session.record_consent(True)
    await session.present_start()
    before = len(audio.notes)
    audio.quiet_s = 0.1
    await asyncio.sleep(1.3)
    assert len(audio.notes) == before  # talk goes on: nothing to say
    audio.quiet_s = 5.0
    assert await until(lambda: any("quiet for 5 seconds on slide 1 of 3" in n["text"] for n in audio.notes[before:]), 3.0)
    nudges = [n for n in audio.notes if "quiet for" in n["text"]]
    assert len(nudges) == 1 and nudges[0]["run"] is True and "change_slide" in nudges[0]["text"]
    await asyncio.sleep(1.5)
    assert len([n for n in audio.notes if "quiet for" in n["text"]]) == 1  # once per slide and quiet spell
    await session.goto_slide(3, narrate=False)
    audio.quiet_s = 6.0
    assert await until(lambda: any("on the last slide" in n["text"] for n in audio.notes), 3.0)
    assert any(e["kind"] == "present_quiet" for e in session.events)
    await session.present_stop()
    count = len(audio.notes)
    audio.quiet_s = 30.0
    await asyncio.sleep(1.3)
    assert not any("presenting:" in n["text"] for n in audio.notes[count:])  # the presentation is over: its watch has stopped
    await session.leave(None)


async def test_no_nudge_while_a_hand_over_waits_for_its_answer(tmp_path):
    session = make_session(present_quiet_s=0.2, delegation_timeout_s=30.0)
    audio = await joined_and_disclosed(session)
    deck = Deck.from_files(write_fixture_deck(tmp_path / "deliverables" / "DLV-0001"))
    await session.load_deck(deck.html, json.loads(DECK_NOTES), "Fixture")
    await session.on_user_turn("تمام")
    await session.record_consent(True)
    await session.present_start()
    await session.hand_over("كام شركة سجلت؟", "needs_facts")
    audio.quiet_s = 10.0
    await asyncio.sleep(1.5)
    assert not any("quiet for" in n["text"] for n in audio.notes)
    await session.leave(None)


# ---------------------------------------------------------------------- never a silent room while interviewing
async def test_an_interview_left_quiet_is_told_to_go_on():
    """The eighth live test: Horus thanked the founder for an answer and said nothing more for 2 min 24 s."""
    session = make_session(interview_quiet_s=0.3, answer_wait_s=0.6, reply_wait_s=0.45)
    audio = await joined_and_disclosed(session)
    await session.on_user_turn("تمام")
    await session.record_consent(True)
    assert session.mode == "interview"
    before = len(audio.notes)
    await session.on_bot_turn("تمام، فهمت. مقارنة السياسات مع الدول الأخرى بتاخد وقت كبير. شكرا لحضرتك على التوضيح.")
    audio.quiet_s = 0.1
    await asyncio.sleep(1.3)
    assert len(audio.notes) == before  # not quiet for long enough
    audio.quiet_s = 9.0
    assert await until(lambda: any("which asked nothing" in n["text"] for n in audio.notes[before:]), 3.0)
    nudge = [n for n in audio.notes if "which asked nothing" in n["text"]]
    assert len(nudge) == 1 and nudge[0]["run"] is True and "move_agenda" in nudge[0]["text"]
    await asyncio.sleep(1.5)
    assert len([n for n in audio.notes if "interview:" in n["text"]]) == 1  # once for each last turn
    await session.on_bot_turn("لو فيه فكرة واحدة تسهل الحاجة دي، تبقى إيه؟")  # Horus goes on; nobody answers
    assert await until(lambda: any("nobody has answered your question" in n["text"] for n in audio.notes), 3.0)
    await session.on_bot_turn("حضرتك سامعني؟")  # a third time without anyone speaking: the slow tier is told instead
    assert await until(lambda: any(e.get("code") == "room_silent" for e in session.events), 3.0)
    assert len([n for n in audio.notes if "interview:" in n["text"]]) == 2
    await session.on_user_turn("آسف، كنت بعيد عن الميكروفون.")  # someone speaks: the count starts again
    assert await until(lambda: any("since the participant last spoke" in n["text"] for n in audio.notes), 3.0)
    assert [e["after"] for e in session.events if e["kind"] == "interview_quiet"] == ["statement", "question", "participant"]
    await session.move_agenda("close", covered="Q2")  # backstage closes from here: the voice asks nothing new
    count = len(audio.notes)
    await session.on_bot_turn("شكرا لحضرتك على وقتك.")
    await asyncio.sleep(1.5)
    assert not any("interview:" in n["text"] for n in audio.notes[count:])
    session.agenda_at = None
    await session.set_mode("listen")
    count = len(audio.notes)
    await session.on_bot_turn("تمام.")
    await asyncio.sleep(1.5)
    assert not any("interview:" in n["text"] for n in audio.notes[count:])  # listening: Horus stays silent
    await session.leave(None)


async def test_no_interview_prompt_while_a_hand_over_waits_or_before_consent():
    session = make_session(interview_quiet_s=0.2, reply_wait_s=0.2, delegation_timeout_s=30.0)
    audio = await joined_and_disclosed(session)
    audio.quiet_s = 10.0
    await session.on_user_turn("ممكن سؤال الأول؟")
    await asyncio.sleep(1.4)
    assert not any("interview:" in n["text"] for n in audio.notes)  # consent is still being asked
    await session.record_consent(True)
    await session.hand_over("كام شركة سجلت؟", "needs_facts")
    await session.on_bot_turn("ثواني أتأكد من الرقم ده.")
    await asyncio.sleep(1.5)
    assert not any("interview:" in n["text"] for n in audio.notes)
    await session.leave(None)


async def test_the_screen_share_is_announced_once(tmp_path):
    """The eighth live test: the fast tier, told to say the presentation was coming, announced the share, and the
    share then announced itself."""
    session = make_session()
    session.mode = "present"  # a presentation meeting: consent first, then the share
    audio = await joined_and_disclosed(session)
    deck = Deck.from_files(write_fixture_deck(tmp_path / "deliverables" / "DLV-0001"))
    await session.load_deck(deck.html, json.loads(DECK_NOTES), "Fixture")
    await session.on_user_turn("تمام")
    await session.record_consent(True)
    told = " ".join(n["text"] for n in audio.notes)
    assert "backstage shares the screen and announces it" in told and "coming up on screen" not in told
    await session.present_start()
    assert [x["text"] for x in audio.spoken].count(lines.line("present_start", "ar")) == 1
    assert "never announce the share" in prompt.system_prompt(session.brief)
    await session.leave(None)


# ---------------------------------------------------------------------- the meeting keeps its language
def test_which_script_a_participants_words_are_in():
    from horus_voice.textguard import script_of

    assert script_of("You can go ahead, go ahead ask.") == "en"
    assert script_of("Let's continue in Arabic, let's go.") == "en"
    assert script_of("والله يمكن الـ benchmarking وأبحاث السوق.") is None  # Arabic with an English term in it
    assert script_of("أيوه، موافق") == "ar"
    assert script_of("OK") is None and script_of("تمام") is None and script_of("") is None


async def test_english_words_in_an_arabic_meeting_get_a_reminder():
    """The ninth live test: one English sentence made the fast tier answer in English and ask which language to use."""
    from pipecat.processors.aggregators.llm_context import LLMContext

    from horus_voice.pipeline import remind_language
    from horus_voice.textguard import backstage

    session = make_session()
    assert session.language == "ar"
    context = LLMContext(messages=[{"role": "user", "content": "[Youssef Kassem] You can go ahead, go ahead ask."}])
    assert await remind_language(session, context) == "en"
    note = context.messages[-1]["content"]
    assert note.startswith("<backstage>") and "not a request for English" in note and "do not ask which language" in note
    assert await remind_language(session, context) is None and len(context.messages) == 2  # never twice for one turn
    assert [e["heard"] for e in session.events if e["kind"] == "language_kept"] == ["en"]
    for words in ("[Youssef Kassem] تمام، مظبوط.", "والله يمكن الـ benchmarking وأبحاث السوق.", "OK"):
        context = LLMContext(messages=[{"role": "user", "content": words}])
        assert await remind_language(session, context) is None and len(context.messages) == 1, words
    for message in ({"role": "user", "content": backstage("interview: go on with the next question.")}, {"role": "developer", "content": "Go on."}, {"role": "assistant", "content": "Sure, go ahead."}):
        context = LLMContext(messages=[message])
        assert await remind_language(session, context) is None  # not the participant's words
    context = LLMContext(messages=[{"role": "user", "content": [{"type": "text", "text": "Could you say that again please?"}]}])
    assert await remind_language(session, context) == "en"  # words given as content parts
    session.marks.append({"label": "language_switch", "note": "asked for English", "t": 1.0, "by": "fast"})
    context = LLMContext(messages=[{"role": "user", "content": "Can we continue in English please?"}])
    assert await remind_language(session, context) is None  # a switch is on the record: from here it is the fast tier's call
    session.marks.clear()
    session.language = "en"
    context = LLMContext(messages=[{"role": "user", "content": "أيوه، موافق على كده"}])
    assert await remind_language(session, context) == "ar" and "not a request for Arabic" in context.messages[-1]["content"]


async def test_the_closing_line_alone_thanks_and_says_goodbye():
    """The eighth and ninth live tests: the fast tier thanked the participant with its last words, and the closing
    line thanked them again."""
    session = make_session()
    system = prompt.system_prompt(session.brief)
    assert "never thank them for their time or say goodbye yourself" in system
    assert "not a request for English" in system and "never ask which language to use" in system
    agenda = next(tool for tool in prompt.TOOLS if tool["name"] == "move_agenda")
    assert "do not thank them or say goodbye" in agenda["description"]
    result = await session.move_agenda("close", covered="Q3")
    assert "Do not thank them or say goodbye yourself" in result["next"]


# ---------------------------------------------------------------------- what the disclosure asks, and the dialect
def test_the_disclosure_says_what_can_be_asked_and_asks_one_clear_question():
    """After the eighth and ninth live tests: without vowels «بطلب من حضرتك» reads as «بَطلُب من حضرتك», "I am
    asking you", and «ده مناسب لحضرتك؟» named nothing."""
    for group in (False, True):
        ar = lines.disclosure("ar", group=group)
        assert "بطلب" not in ar and "ده مناسب" not in ar
        assert "كلمة واحدة من" in ar and "نوقف التسجيل" in ar and "نشيل أي كلام من المحضر" in ar
        assert ar.endswith("؟") and "إننا نسجل" in ar.rsplit(".", 1)[-1]  # the question names the recording
        en = lines.disclosure("en", group=group)
        assert "if you ask" not in en and "just say so and we will" in en and en.endswith("continue on that basis?")
        assert en.rsplit(".", 1)[-1].strip().startswith("May we record this")
    for rule in ("background", "not_for_attribution", "on_record"):
        text = lines.disclosure("ar", attribution_rule=rule)
        assert "هتقوله" not in text and "بتمثلها" not in text  # no verb that is masculine in writing
    assert "ده مناسب" not in lines.line("late_joiner", "ar") and "إننا نكمل" in lines.line("late_joiner", "ar")


def test_the_fast_tier_stays_in_egyptian_arabic():
    system = prompt.system_prompt(make_session().brief)
    assert "never another dialect" in system
    for word in ("شو", "هيك", "زين", "الحين", "كذا", "هل", "سوف", "الآن"):
        assert word in system, word
    assert "retell them in Egyptian sentences, never read them out" in system
