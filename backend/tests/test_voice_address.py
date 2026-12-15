"""How Horus addresses each person: as a man or as a woman, and with which title. After the eighth and ninth live
tests the founder heard Horus address them as a man in one sentence and as a woman in the next (15 Dec 2026): the
texts were the same for both, and the voice picked the vowel. Horus now takes a person's gender only from what states
it (their own words, the Horus team, the meeting plan, the title or the first name they joined under), writes the
vowel for the voice, and speaks without singular address while nothing states it."""

import json
from datetime import datetime, timezone

import pytest

from horus_voice import fakes, lines, prompt
from horus_voice.address import Roster, from_shown_name, has_address, mark_address, match_person
from horus_voice.brief import MeetingBrief, Person
from horus_voice.session import SessionOptions, VoiceSession
from horus_voice.speakers import SpeakerTimeline
from horus_voice.textguard import speakable
from test_voice_session import make_brief, until

FATHA, KASRA = "َ", "ِ"


# ---------------------------------------------------------------------- names, titles and the plan
def test_a_joining_name_states_a_gender_only_when_nothing_doubts_it():
    assert from_shown_name("Youssef Kassem") == ("male", "name")
    assert from_shown_name("Mona Ahmed") == ("female", "name")
    assert from_shown_name("الدكتورة منى أحمد") == ("female", "title")
    assert from_shown_name("Mrs Nour") == ("female", "title")  # the title says it; the name alone could not
    assert from_shown_name("عبد الرحمن علي") == ("male", "name") and from_shown_name("Abdelrahman") == ("male", "name")
    for doubtful in ("Nour Hassan", "Dr. Nour", "Alaa Mohamed", "Rana Sanaullah", "Ola Nordmann", "iPhone", "Guest", "", None, "المهندس منى"):
        assert from_shown_name(doubtful) == (None, None), doubtful
    assert from_shown_name("علاء") == ("male", "name") and from_shown_name("آلاء") == ("female", "name")  # the Arabic spelling tells them apart


def test_joining_names_find_their_planned_attendee():
    people = [Person(name="منى أحمد", gender="female", address="الدكتورة منى"), Person(name="أحمد فتحي"), Person(name="منى خليل", role="observer")]
    assert match_person("Mona Ahmed", people).name == "منى أحمد"  # across scripts
    assert match_person("د. منى أحمد", people).name == "منى أحمد"
    assert match_person("Ahmed Fathy", people).name == "أحمد فتحي"
    assert match_person("Mona", people) is None  # two planned Monas
    assert match_person("منى سالم", people) is None  # the same first name with another family name
    assert match_person("iPhone", people) is None


def test_the_plan_carries_each_persons_gender_and_form_of_address():
    meeting = {
        "id": "MTG-0009", "kind": "interview", "purpose": "نفهم تجربة الإدارة",
        "plan": {"disclosure_script_id": "horus.disclosure.interview", "attribution_rule": "background"},
        "participants": [{"stakeholder": "STK-1", "role": "stakeholder"}, {"stakeholder": "STK-2", "role": "observer"}, {"name": "كريم سالم", "role": "observer", "gender": "male", "form_of_address": "أستاذ كريم"}],
    }
    stakeholders = {"STK-1": {"name": "منى أحمد", "title": "مديرة إدارة السياسات", "gender": "female", "form_of_address": "الدكتورة منى"}, "STK-2": {"name": "أحمد فتحي", "gender": "unknown"}}
    brief = MeetingBrief.from_meeting(meeting, {"primary": "ar"}, extra={"address": {"STK-2": {"address": "باشمهندس أحمد", "gender": "male"}}}, stakeholders=stakeholders)
    people = {p.name: p for p in brief.participants}
    assert (people["منى أحمد"].gender, people["منى أحمد"].address) == ("female", "الدكتورة منى")
    assert (people["أحمد فتحي"].gender, people["أحمد فتحي"].address) == ("male", "باشمهندس أحمد")  # the slow tier's brief
    assert (people["كريم سالم"].gender, people["كريم سالم"].address) == ("male", "أستاذ كريم")
    assert "حضرتك" in brief.disclosure_script and brief.disclosure_script_neutral and not has_address(brief.disclosure_script_neutral)


def test_state_records_take_a_stated_gender_and_a_form_of_address():
    from pydantic import ValidationError

    from horus_state.models.records import Participant, Stakeholder

    assert {"gender", "form_of_address"} <= set(Stakeholder.model_fields)
    assert Participant(name="منى أحمد", gender="female", form_of_address="الدكتورة منى").gender == "female"
    with pytest.raises(ValidationError):
        Participant(name="منى أحمد", gender="unknown")  # not known is left empty, never written as a value


# ---------------------------------------------------------------------- the vowel the voice says
def test_the_vowel_of_address_is_written_for_the_voice():
    text = "شكرا لحضرتك على وقتك. رأيك وشغلك مهمين، وبعد إذنك نكمل مع حضرتك. هشارك الشاشة، وكذلك هناك ملاحظات."
    her = mark_address(text, "female")
    for word in ("لحضرت", "وقت", "رأي", "وشغل", "إذن", " حضرت"):
        assert f"{word}{KASRA}ك" in her, word
    assert "هشارك" in her and "كذلك" in her and "هناك" in her  # a ك that is not "you" is left alone
    assert mark_address(text, "male").count(FATHA) == her.count(KASRA) == 6
    assert mark_address(text, None) == text
    assert speakable(her) == her and mark_address(her, "male") == her  # kept through cleaning, never marked twice
    assert speakable("حضرتُكَ") == "حضرتك"  # every other vowel mark still goes


def test_the_neutral_lines_have_no_singular_address():
    for _lang, key, text in lines.all_spoken("ar"):
        if key.endswith("_neutral"):
            assert not has_address(text) and "حضرتك" not in text, key
    for rule in ("background", "not_for_attribution", "on_record"):
        neutral = lines.disclosure("ar", attribution_rule=rule, neutral=True)
        assert not has_address(neutral) and "وكيل ذكاء اصطناعي" in neutral and "ومش إنسان" in neutral, rule
    assert lines.disclosure("ar", neutral=True).endswith(lines.line("consent_request_neutral", "ar"))
    for key in ("ack", "handover_timeout", "late_answer_bridge", "technical_hold"):  # said to whoever asked: no singular address
        entry = lines.LINES["ar"][key]
        for text in entry if isinstance(entry, list) else [entry]:
            assert not has_address(text), key


# ---------------------------------------------------------------------- the people in the room
def roster(*joins, people=()):
    speakers = SpeakerTimeline(bot_name="Horus AI")
    r = Roster(list(people), speakers)
    for pid, name in joins:
        speakers.join(pid, name)
        r.join(pid, name)
    return r


def test_who_a_sentence_is_said_to():
    people = [Person(name="منى أحمد", gender="female", address="الدكتورة منى"), Person(name="أحمد فتحي", gender="male", address="باشمهندس أحمد")]
    r = roster(("p1", "Mona Ahmed"), ("p2", "Ahmed Fathy"), people=people)
    assert r.gender_for("يا باشمهندس أحمد، رأي حضرتك إيه؟", "p1") == "male"  # named: him, though she spoke last
    assert r.gender_for("وحضرتك شايف إيه في النقطة دي؟", "p1") == "male"  # the same response: still him
    r.heard_someone()
    assert r.gender_for("حضرتك قلتي إيه؟", "p1") == "female"  # nobody named: the one who spoke last
    assert r.gender_for("الدكتورة منى قالت إن الشغل كتير، وحضرتك؟", "p2") == "male"  # a mention is not turning to her
    r.heard_someone()
    assert r.gender_for("دكتورة منى، حضرتك موافقة؟", "p2") == "female"
    assert roster(("p1", "Youssef Kassem")).gender_for("شكرا لحضرتك", None) == "male"  # one person in the room
    assert roster(("p1", "Nour Hassan")).gender_for("شكرا لحضرتك", None) is None


def test_own_words_settle_it_and_the_plan_waits_for_its_person():
    r = roster(("p1", "iPhone"), people=[Person(name="منى أحمد", stakeholder="STK-0007")])
    assert r.unknown() and r.gender_for("حضرتك", None) is None
    e, _ = r.update("منى أحمد", "female", "الدكتورة منى", basis="own words", speaker="p1", about_self=True)
    assert e.pid == "p1" and e.gender == "female" and e.person.name == "منى أحمد" and not r.unknown()
    by_name = roster(("p1", "Youssef Kassem"))
    by_name.update(None, "female", basis="own words", speaker="p1")  # their own words beat a first name
    by_name.update(None, "male", basis="name", speaker="p1")  # and a first name never overrides them
    assert by_name.entry("p1").gender == "female" and by_name.entry("p1").basis == "own words"
    later = roster(("p1", "Youssef Kassem"), people=[Person(name="منى أحمد", stakeholder="STK-0007")])
    e, person = later.update("STK-0007", "female", "الدكتورة منى", basis="backstage")
    assert e is None and person.gender == "female"  # not here yet
    later.speakers.join("p2", "Mona A.")
    joined = later.join("p2", "Mona A.")
    assert joined.person is person and joined.gender == "female" and joined.basis == "plan" and joined.form == "الدكتورة منى"


# ---------------------------------------------------------------------- the session
def session_for(brief: MeetingBrief, **options) -> VoiceSession:
    opts = SessionOptions(settle_s=0.0, presence_wait_s=0.05, consent_reask_s=30.0, decline_leave_s=30.0, delegation_timeout_s=5.0)
    for name, value in options.items():
        setattr(opts, name, value)
    return VoiceSession(brief, meeting_url="https://meet.google.com/abc-defg-hij", public_url="https://voice.example.org", bot_name="Horus AI", bot=fakes.FakeRecall(), options=opts)


async def join_as(session: VoiceSession, *people: tuple[str, str]) -> fakes.FakeAudioPath:
    audio = fakes.FakeAudioPath()
    await session.join()
    await session.attach_audio(audio)
    for pid, name in people:
        await session.on_participant("join", pid, name)
    await session.on_audio_connected()
    assert await until(lambda: session.state == "awaiting_consent")
    return audio


def last_note(audio: fakes.FakeAudioPath, marker: str) -> str:
    return [n["text"] for n in audio.notes if marker in n["text"]][-1]


def test_the_voice_hears_the_egyptian_reading_of_hadritak_and_horus():
    from horus_voice.address import egyptian_reading

    # the founder, after the tenth live test: حَضْرِتك (ḥaḍritak), never the formal ḥaḍratak; حُورُس (Ḥūrus), never Ḥawras
    assert egyptian_reading("شكرا لحضرتك، وبحضرتَك، ومع حضرتِك") == "شكرا لحَضْرِتك، وبحَضْرِتَك، ومع حَضْرِتِك"
    assert egyptian_reading("أنا حورس، ولحورس رأي. يا حورس؟") == "أنا حُورُس، ولحُورُس رأي. يا حُورُس؟"
    assert egyptian_reading("حضرتكم وحضرته وحضراتكم وحورسي") == "حضرتكم وحضرته وحضراتكم وحورسي"  # other words alone
    assert egyptian_reading(egyptian_reading("حضرتك حورس")) == egyptian_reading("حضرتك حورس")


def test_the_record_of_what_horus_said_keeps_its_words_when_the_voice_gets_vowels():
    from pipecat.utils.context.word_completion_tracker import WordCompletionTracker

    from horus_voice import pipeline as realtime
    from horus_voice.address import egyptian_reading

    assert realtime.keep_spoken_record_in_step()
    written = lines.disclosure("ar", purpose="اختبار تقني لصوت حورس وعرض الشاشة")
    sent = egyptian_reading(mark_address(speakable(written), "male"))
    assert sent.count(FATHA) > 8 and "حُورُس" in sent  # the voice gets the vowels
    tracker = WordCompletionTracker(sent, llm_text=written, user_facing_text=written)
    record = []
    for word in sent.split():
        done = tracker.add_word_and_check_complete(word)
        record.append(tracker.get_llm_consumed(True))
        if done:
            break
    # the tenth live test recorded «حضرتك. ق», «بل م», «ا ن»: one letter further out for every vowel
    assert " ".join(piece for piece in record if piece) == " ".join(written.split())


def test_a_title_comes_only_from_what_was_said():
    from horus_voice.address import unsaid_titles

    # the tenth live test: «أستاذ يوسف» noted as the founder's own words, though they had given no title
    assert unsaid_titles("أستاذ يوسف", "Yes, let's do it and let's continue in Arabic.") == ["أستاذ"]
    assert unsaid_titles("الدكتورة منى", "أنا منى أحمد") == ["الدكتورة"]
    assert unsaid_titles("باشمهندس يوسف", "أنا المهندس يوسف، مدير المشروع") == []  # the spoken form of المهندس
    assert unsaid_titles("سيادة اللواء سامي", "أنا اللواء سامي، مساعد الوزير") == []  # protocol follows from the rank
    assert unsaid_titles("الدكتورة منى", "أنا الدكتورة منى") == [] and unsaid_titles("يوسف", "") == []


async def test_an_invented_title_is_not_recorded_as_their_own_words():
    session = session_for(make_brief(participants=[], **standard_scripts()))
    audio = await join_as(session, ("p1", "Youssef Kassem"))
    await session.on_user_turn("Yes, let's do it and let's continue in Arabic.")
    result = await session.note_person(None, "male", "أستاذ يوسف", None, True)
    # not recorded as his own words; in speech the form for anyone whose title is not known still applies
    assert result["status"] == "noted" and "not recorded as their own words" in result["not noted"] and "أستاذ or أستاذة with the first name" in result["not noted"]
    assert session.roster.entry("p1").form is None
    assert (await session.note_person(None, None, "أستاذ يوسف", None, True))["status"] == "not noted"
    await session.on_user_turn("أنا الدكتور يوسف قاسم")
    result = await session.note_person(None, "male", "الدكتور يوسف", None, True)
    assert "not noted" not in result and session.roster.entry("p1").form == "الدكتور يوسف"
    assert audio is not None
    await session.leave(None)


def standard_scripts(**more) -> dict:
    return {"disclosure_script": lines.disclosure("ar"), "disclosure_script_neutral": lines.disclosure("ar", neutral=True), **more}


async def test_a_known_person_hears_the_standard_lines_with_their_vowel():
    mona = Person(name="منى أحمد", role="stakeholder", stakeholder="STK-0001", gender="female", address="الدكتورة منى")
    session = session_for(make_brief(participants=[mona], **standard_scripts()))
    audio = await join_as(session, ("p1", "Mona Ahmed"))
    assert audio.said()[0] == session.brief.disclosure_script  # the standard disclosure, spoken to her
    spoken = session.spoken_form(audio.said()[0])
    assert "بحَضْرِتِك" in spoken and "لحَضْرِتِك" in spoken and FATHA + "ك" not in spoken and "حُورُس" in spoken
    people = last_note(audio, "people in the room now")
    assert "منى أحمد" in people and "address as a woman" in people and "الدكتورة منى" in people and "the meeting plan" in people
    await session.on_user_turn("أيوه موافقة")
    await session.record_consent(True)
    assert not any(e["kind"] == "introductions" for e in session.events)  # nothing to ask
    await session.leave(None)
    assert audio.said()[-1] == lines.line("closing_interview", "ar")


async def test_an_unknown_person_hears_no_singular_address_and_is_asked_who_they_are():
    session = session_for(make_brief(participants=[], **standard_scripts()))
    audio = await join_as(session, ("p1", "Nour Hassan"))  # a first name given to both
    assert audio.said()[0] == session.brief.disclosure_script_neutral
    assert "gender not known" in last_note(audio, "people in the room now")
    await session.on_user_turn("تمام")
    await session.record_consent(True)
    step = last_note(audio, "consent: recorded")
    assert lines.line("intro_request", "ar") in step and "note_person" in step
    assert [e["unknown"] for e in session.events if e["kind"] == "introductions"] == [["Nour Hassan"]]
    await session.on_user_turn("أنا نور حسن، مديرة إدارة السياسات")
    result = await session.note_person(None, "female", "أستاذة نور", "مديرة إدارة السياسات", True)
    assert result["status"] == "noted" and "address as a woman" in result["person"] and "their own words" in result["person"]
    assert "أستاذة" in result["not noted"] and session.roster.entry("p1").form is None  # she gave no title
    assert session.spoken_form("شكرا لحضرتك") == "شكرا لحَضْرِتِك"
    await session.leave(None)
    assert audio.said()[-1] == lines.line("closing_interview", "ar")  # known now: thanked with the standard line


async def test_the_team_backstage_corrects_how_a_person_is_addressed():
    session = session_for(make_brief())  # "Dr. Example", STK-0001, states no gender
    audio = await join_as(session, ("p1", "Dr. Example"))
    assert session.spoken_form("شكرا لحضرتك") == "شكرا لحَضْرِتك"  # no vowel of address while it is not known
    result = await session.brief_fast_tier(people=[{"name": "STK-0001", "gender": "male", "address": "الدكتور أحمد"}])
    assert result["people"] == 1
    people = last_note(audio, "people in the room now")
    assert "address as a man" in people and "الدكتور أحمد" in people and "the Horus team" in people
    assert [e["by"] for e in session.events if e["kind"] == "addressee"][-1] == "backstage"
    assert session.spoken_form("شكرا لحضرتك") == "شكرا لحَضْرِتَك"
    await session.leave(None)


async def test_a_group_with_someone_unknown_introduces_itself_and_is_asked_again_as_a_group():
    mona = Person(name="منى أحمد", role="stakeholder", gender="female", address="الدكتورة منى")
    session = session_for(make_brief(group=True, participants=[mona], disclosure_script=lines.disclosure("ar", group=True)), consent_reask_s=0.05)
    audio = await join_as(session, ("p1", "Mona Ahmed"), ("p2", "Samsung Galaxy"))
    assert await until(lambda: lines.line("consent_reask_meeting", "ar") in audio.said())  # never «لحضرتك» to a room
    await session.on_user_turn("موافقين")
    await session.record_consent(True)
    assert lines.line("intro_request_meeting", "ar") in last_note(audio, "consent: recorded")
    t = session.clock()  # the meeting says who is talking: the second microphone
    await session.on_participant("speech_on", "p2", "Samsung Galaxy", at_wall=session.created_wall + t)
    await session.on_participant("speech_off", "p2", "Samsung Galaxy", at_wall=session.created_wall + t + 1.0)
    await session.on_user_turn("أنا اللواء سامي، مساعد الوزير", started=t, ended=t + 1.0)
    result = await session.note_person("سامي", "male", "سيادة اللواء سامي", "مساعد الوزير", False)
    assert result["status"] == "not noted"  # nobody here is called that, and it was not said to be the speaker
    result = await session.note_person("سامي", "male", "سيادة اللواء سامي", "مساعد الوزير", True)
    assert result["status"] == "noted" and session.roster.entry("p2").form == "سيادة اللواء سامي"
    assert session.spoken_form("يا سيادة اللواء، رأي حضرتك إيه؟") == "يا سيادة اللواء، رأي حَضْرِتَك إيه؟"
    await session.leave(None)


async def test_the_fast_tier_is_told_how_to_address_each_person():
    brief = make_brief(participants=[Person(name="منى أحمد", title="مديرة إدارة السياسات", gender="female", address="الدكتورة منى"), Person(name="كريم")])
    text = prompt.system_prompt(brief)
    assert "## Addressing each person" in text and "never guess it" in text and "call note_person" in text
    assert "- منى أحمد; مديرة إدارة السياسات; role: stakeholder; a woman; address as: الدكتورة منى" in text
    assert "- كريم; role: stakeholder; gender not given in the plan" in text
    for words in ("معالي الوزيرة", "حضرتك شايفة", "رأي حضرتك", "تقوليلي", "حضراتكم"):
        assert words in text, words
    assert "Prefer wording that does not depend" not in text
    assert lines.line("consent_reask_meeting", "ar") in prompt.system_prompt(make_brief(group=True))
    assert "Mr or Ms only when backstage gives" in prompt.system_prompt(make_brief("en"))
    assert {t["name"] for t in prompt.TOOLS} >= {"note_person"}


async def test_the_voice_receives_the_vowel_of_address(tmp_path):
    """Through the real pipeline: the disclosure and the fast tier's words reach the voice with her vowel."""
    pytest.importorskip("pipecat")
    from pipecat.frames.frames import TranscriptionFrame

    from horus_voice import pipeline as realtime
    from test_voice_service import voice_settings

    realtime.quiet_logs("ERROR")
    mona = Person(name="منى أحمد", role="stakeholder", stakeholder="STK-0001", gender="female", address="الدكتورة منى")
    session = VoiceSession(make_brief(participants=[mona], **standard_scripts()), meeting_url="https://meet.google.com/abc-defg-hij", public_url="https://voice.example.org", bot_name="Horus AI", bot=fakes.FakeRecall(), options=SessionOptions(settle_s=0.0, presence_wait_s=0.2, delegation_timeout_s=30.0, consent_reask_s=30.0))
    fk = fakes.framework_fakes()
    transport_in, transport_out = fk.transports(pace=0.02)
    model = fakes.FakeAnthropic(script=[fakes.reply("", tool=("record_consent", {"granted": True, "quote": "أيوه موافقة"}))], default="تمام، شكرا لحضرتك.")
    tts = fk.FakeTTS(text_transforms=[("*", realtime.speakable_transform)])
    handle = realtime.build_voice_pipeline(session, voice_settings(tmp_path, ANTHROPIC_API_KEY="test"), transport_in=transport_in, transport_out=transport_out, stt=None, tts=tts, anthropic_client=model, options=realtime.PipelineOptions(turn="timeout", user_speech_timeout_s=0.05, floor_quiet_s=0.05))
    await session.attach_audio(handle)
    await handle.start()
    try:
        await session.join()
        await session.on_participant("join", "p1", "Mona Ahmed")
        await session.on_audio_connected()
        assert await until(lambda: session.state == "awaiting_consent", 5.0)
        assert any("بحَضْرِتِك" in text for text in tts.spoken)  # the disclosure, spoken to her

        async def participant(text: str) -> None:
            await transport_in.push_frame(TranscriptionFrame(text=text, user_id="", timestamp=datetime.now(timezone.utc).isoformat()))

        await participant("أيوه موافقة")
        assert await until(lambda: session.consent_detected is not None, 5.0)
        await session.record_consent(True, given_by="STK-0001")
        await participant("تمام، اتفضل")
        assert await until(lambda: any("شكرا لحَضْرِتِك" in text for text in tts.spoken), 5.0)
        assert not any(FATHA + "ك" in text for text in tts.spoken)  # never the man's vowel to her
        assert "note_person" in json.dumps(model.calls[0]["tools"], ensure_ascii=False)
    finally:
        await session.leave(None)
        await handle.close()


async def test_a_reply_in_english_is_held_back_and_said_again_in_arabic(tmp_path):
    """Through the real pipeline. The tenth live test: «ممتاز» to the consent question, answered in English."""
    pytest.importorskip("pipecat")
    from pipecat.frames.frames import TranscriptionFrame

    from horus_voice import pipeline as realtime
    from test_voice_service import voice_settings

    realtime.quiet_logs("ERROR")
    session = VoiceSession(make_brief(participants=[], **standard_scripts()), meeting_url="https://meet.google.com/abc-defg-hij", public_url="https://voice.example.org", bot_name="Horus AI", bot=fakes.FakeRecall(), options=SessionOptions(settle_s=0.0, presence_wait_s=0.2, delegation_timeout_s=30.0, consent_reask_s=30.0))
    fk = fakes.framework_fakes()
    transport_in, transport_out = fk.transports(pace=0.02)
    english = "I'm waiting for your answer on whether we can record and continue on that basis."
    model = fakes.FakeAnthropic(script=[
        fakes.reply(english),
        fakes.reply("", tool=("record_consent", {"granted": True, "quote": "أيوه موافق"})),
        fakes.reply("Great, let's start with the first question."),
    ], default="تمام، نبدأ بأول سؤال.")
    tts = fk.FakeTTS(text_transforms=[("*", realtime.speakable_transform)])
    handle = realtime.build_voice_pipeline(session, voice_settings(tmp_path, ANTHROPIC_API_KEY="test"), transport_in=transport_in, transport_out=transport_out, stt=None, tts=tts, anthropic_client=model, options=realtime.PipelineOptions(turn="timeout", user_speech_timeout_s=0.05, floor_quiet_s=0.05))
    await session.attach_audio(handle)
    await handle.start()

    async def participant(text: str) -> None:
        await transport_in.push_frame(TranscriptionFrame(text=text, user_id="", timestamp=datetime.now(timezone.utc).isoformat()))

    try:
        await session.join()
        await session.on_participant("join", "p1", "Nour Hassan")
        await session.on_audio_connected()
        assert await until(lambda: session.state == "awaiting_consent", 5.0)
        await participant("ممتاز.")
        reask = lines.line("consent_reask", "ar")
        assert await until(lambda: any(speakable(reask)[:20] in text for text in tts.spoken), 5.0)  # asked again, in Arabic
        await participant("أيوه موافق")
        assert await until(lambda: session.consent_detected is not None, 5.0)
        await session.record_consent(True)
        await participant("تمام")
        assert await until(lambda: any("نبدأ بأول سؤال" in text for text in tts.spoken), 5.0)
        assert not any("waiting" in text or "Great" in text for text in tts.spoken)  # the room heard no English
        def held() -> list:
            return [e["then"] for e in session.events if e["kind"] == "reply_language"]

        assert await until(lambda: len(held()) == 2, 5.0), held()
        assert held() == ["the consent question was asked again", "said again in the meeting language"]
        # the note reaches the fast tier (a participant's turn may reach it first: the note then says not to repeat itself)
        assert await until(lambda: any("your last reply was in English" in json.dumps(c["messages"], ensure_ascii=False) for c in model.calls), 5.0)
    finally:
        await session.leave(None)
        await handle.close()
