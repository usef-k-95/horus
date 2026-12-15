"""The horus-meet tools on the voice path, driven as the interviewer drives them, against an in-process
voice service with a fake meeting bot and a fake audio path, and the real engagement state (no network)."""

import asyncio
import json
from types import SimpleNamespace

import pytest

import httpx

from horus_state.service import Service
from horus_voice import lines
from horus_voice.client import VoiceClient
from test_voice_service import TOKEN, build_stack, offer_audio
from test_voice_session import write_fixture_deck, until

MEETING_URL = "https://meet.google.com/abc-defg-hij"


def _json(result: str) -> dict:
    return json.loads(result)


def _plan(**overrides) -> dict:
    plan = {
        "objectives": ["Understand the barriers to implementation"],
        "question_guide": [{"id": "Q1", "question": "إيه أكبر تحدي في تطبيق اللائحة؟", "priority": 1}, {"id": "Q2", "question": "مين أكتر جهة متأثرة؟", "priority": 2}],
        "disclosure_script_id": "horus.disclosure.interview",
        "attribution_rule": "background",
    }
    plan.update(overrides)
    return plan


@pytest.fixture
def engagement(tmp_path, monkeypatch):
    root = tmp_path / "engagement"
    root.mkdir()
    svc = Service(root, actor="principal", session_id="voice-test")
    svc.init_engagement("TST-2026-001", "Test engagement", {"entity": "Ministry of Testing", "country": "EGY"}, supervisors=["sup"])
    supervisor = Service(root, actor="supervisor:sup", session_id="voice-test")
    supervisor.set_autonomy("default")
    stk = svc.create("stakeholders", {"name": "Head of the registrations department", "category": "industry_association", "engagement": {"priority": 1, "format": "interview"}})

    def meeting(conduct_mode: str | None = None, **plan_overrides) -> dict:
        record = {
            "kind": "interview", "title": "Interview: registrations department", "purpose": "Barriers to implementation", "platform": "meet", "join_url": MEETING_URL,
            "participants": [{"stakeholder": stk["id"], "role": "stakeholder", "name": "Head of the registrations department"}],
            "plan": _plan(**plan_overrides),
        }
        if conduct_mode:
            record["conduct_mode"] = conduct_mode
        return svc.create("meetings", record)

    voice_dir = tmp_path / "voice"
    voice_dir.mkdir()
    stack = build_stack(voice_dir)
    monkeypatch.setenv("HORUS_WORKSPACE", str(root))
    monkeypatch.setenv("HORUS_MEET_PROVIDER", "voice")
    from horus_meet import server

    server._sessions.clear()
    server._settings = None
    server._voice_overrides.clear()
    # finish() closes the client it was given, as it does with the one ensure_service makes per meeting
    server._voice_overrides.update({"client": VoiceClient("http://voice.test", TOKEN, transport=httpx.ASGITransport(app=stack.app)), "settings": stack.settings})
    yield SimpleNamespace(svc=svc, supervisor=supervisor, stk=stk, meeting=meeting, root=root, stack=stack, server=server)
    server._sessions.clear()
    server._voice_overrides.clear()


async def _close(env) -> None:
    await env.stack.client.aclose()
    await env.stack.raw.aclose()
    await env.stack.service.close()


async def _join(env, mid: str):
    """Join as the interviewer does, while the bot's page connects the voice."""
    joining = asyncio.ensure_future(env.server.join(mid, MEETING_URL, grace_s=30))
    assert await until(lambda: any(name == "create_bot" for name, _ in env.stack.bot.calls) or joining.done(), 5.0)
    if joining.done():
        return _json(joining.result()), None
    offer = await offer_audio(env.stack.raw, env.stack.bot)
    assert offer.status_code == 200
    joined = _json(await asyncio.wait_for(joining, 20))
    return joined, next(iter(env.stack.service.sessions.values()))


async def test_interview_on_the_voice_path(engagement):
    env = engagement
    mid = env.meeting()["id"]
    try:
        before = _json(await env.server.brief(mid, facts=[{"id": "F1", "text": "المشروع بدأ في أكتوبر"}], hand_over=["Registration numbers"], purpose_spoken="دراسة رسوم التسجيل اللي بنعملها لصالح الوزارة"))
        assert before["live"] is False and before["facts"] == 1
        joined, session = await _join(env, mid)
        assert joined["state"] == "joined" and joined["provider"] == "voice" and joined["language"] == "ar"
        rec = env.svc.get("meetings", mid)
        assert rec["status"] == "joining" and rec["bot"]["provider"] == "voice" and rec["bot"]["admitted_at"]
        assert [f.text for f in session.brief.facts] == ["المشروع بدأ في أكتوبر"] and "Registration numbers" in session.brief.hand_over
        audio = env.stack.paths[session.id]

        # the disclosure is spoken by itself once somebody is in the room, word for word from the plan
        await session.on_participant("join", "p1", "Head of the registrations department")
        disclosed = _json(await env.server.disclose(mid, "a different script is not used"))
        assert disclosed["state"] == "disclosed" and disclosed["automatic"] is True
        # nothing states how to address the head of department, so the disclosure says no singular address
        assert audio.said()[0].startswith("أهلا وسهلا") and "وكيل ذكاء اصطناعي" in audio.said()[0] and "حضرتك" not in audio.said()[0]
        assert "جزء من دراسة رسوم التسجيل اللي بنعملها لصالح الوزارة." in audio.said()[0]
        assert await until(lambda: (env.svc.get("meetings", mid).get("disclosure") or {}).get("text"), 3.0)

        # consent: heard by the fast tier, written to state first, and only then does the interview start
        await session.on_user_turn("أيوه، مفيش مشكلة")
        await session.detect_consent(True, "أيوه، مفيش مشكلة")
        assert await until(lambda: session.state == "live", 5.0)
        rec = env.svc.get("meetings", mid)
        assert rec["status"] == "in_progress" and rec["consent"]["ai_participant"] is True and rec["consent"]["given_by"] == env.stk["id"]
        heard = _json(await env.server.listen(mid, 5))
        assert [t["text"] for t in heard["turns"]] == ["أيوه، مفيش مشكلة"]
        assert any(n.get("code") == "consent_recorded" for n in heard["notices"])

        # a hand-over: listen returns at once, the answer is spoken word for word
        await session.on_user_turn("كام شركة سجلت لحد دلوقتي؟")
        await session.hand_over("كام شركة سجلت لحد دلوقتي؟", "needs_facts")
        woke = _json(await env.server.listen(mid, 30))
        assert woke["delegations"][0]["id"] == "DLG-1" and woke["delegations"][0]["reason"] == "needs_facts"
        spoken = _json(await env.server.answer(mid, "DLG-1", "سجلت ألف ومتين شركة لحد دلوقتي."))
        assert spoken["spoken"] is True and audio.said()[-1] == "سجلت ألف ومتين شركة لحد دلوقتي."
        assert _json(await env.server.delegations(mid))["delegations"] == []

        # briefing during the meeting reaches the fast tier at once
        live = _json(await env.server.brief(mid, note="Ask about cost next.", facts=[{"id": "F2", "text": "التكلفة متوسطها خمسين ألف جنيه"}]))
        assert live["live"] is True and "F2" in live["facts_added"]
        assert "guidance from the team: Ask about cost next." in audio.noted()

        # the team says how to address them, and the voice holds to it from the next sentence
        fixed = _json(await env.server.brief(mid, address={env.stk["id"]: {"address": "الدكتور سامح", "gender": "male"}}))
        assert fixed["live"] is True and fixed["people"] == 1
        assert "address as a man" in audio.noted() and "الدكتور سامح" in audio.noted() and "the Horus team" in audio.noted()
        assert session.spoken_form("شكرا لحضرتك") == "شكرا لحَضْرِتَك"
        told = _json(await env.server.listen(mid, 3))
        assert any(p["by"] == "backstage" and p["gender"] == "male" and p["address"] == "الدكتور سامح" for p in told["addressing"])
        asked = heard["introductions"] + woke["introductions"] + told["introductions"]
        assert asked == ["Head of the registrations department"]  # once, after consent: nothing stated how to address them

        # the Supervisor's whisper and pause arrive through the console's control files
        controls = env.root / "meetings" / mid / "live" / "controls"
        (controls / "1-whisper.json").write_text(json.dumps({"kind": "whisper", "text": "Ask for the survey", "by": "supervisor:sup"}), encoding="utf-8")
        (controls / "2-pause.json").write_text(json.dumps({"kind": "pause", "by": "supervisor:sup"}), encoding="utf-8")
        assert await until(lambda: session.paused and "From the Supervisor: Ask for the survey" in audio.noted(), 5.0)
        got = _json(await env.server.listen(mid, 5))
        assert [c["kind"] for c in got["controls"]] == ["whisper", "pause"]
        (controls / "3-resume.json").write_text(json.dumps({"kind": "resume", "by": "supervisor:sup"}), encoding="utf-8")
        assert await until(lambda: not session.paused, 5.0)

        marked = _json(await env.server.mark(mid, "document_promised", "member survey"))
        assert marked["label"] == "document_promised"
        assert await until(lambda: any(m["label"] == "document_promised" for m in (env.svc.get("meetings", mid).get("live") or {}).get("marks", [])), 3.0)
        status = _json(await env.server.status(mid))
        assert status["provider"] == "voice" and status["state"] == "live" and status["consent"]["granted"] is True
        moved = _json(await env.server.mode(mid, language="en"))
        assert moved["language"] == "en"
        assert "error" in _json(await env.server.mode(mid))

        left = _json(await env.server.leave(mid, "شكرا لحضرتك، كده خلصنا."))
        assert left["state"] == "left" and audio.said()[-1] == "شكرا لحضرتك، كده خلصنا."
        rec = env.svc.get("meetings", mid)
        assert rec["held_at"] and rec["bot"]["left_at"] and rec["transcript"]["provider"] == "voice"
        transcript = env.root / rec["transcript"]["path"]
        rows = [json.loads(line) for line in transcript.read_text(encoding="utf-8").splitlines()]
        assert [r["text"] for r in rows][:2] == ["أيوه، مفيش مشكلة", "كام شركة سجلت لحد دلوقتي؟"]
        record = json.loads((env.root / "meetings" / mid / "voice-session.json").read_text(encoding="utf-8"))
        assert record["consent"]["granted"] is True and record["delegations"][0]["status"] == "spoken"
        assert (env.root / "meetings" / mid / "live" / "report.md").is_file()
        assert _json(await env.server.leave(mid))["state"] == "not_live"
    finally:
        await _close(env)


async def test_presenting_on_the_voice_path(engagement):
    env = engagement
    mid = env.meeting()["id"]
    write_fixture_deck(env.root / "deliverables" / "DLV-0001")
    try:
        joined, session = await _join(env, mid)
        assert joined["state"] == "joined"
        early = _json(await env.server.present(mid, "start", deck="deliverables/DLV-0001/deck.html"))
        assert "not possible before" in early["message"] and not any(name == "start_screenshare" for name, _ in env.stack.bot.calls)  # nothing is shown before consent
        await session.on_participant("join", "p1", "Head of the registrations department")
        assert await until(lambda: session.state == "awaiting_consent", 5.0)
        await session.on_user_turn("تمام")
        await session.detect_consent(True, "تمام")
        assert await until(lambda: session.state == "live", 5.0)
        outside = _json(await env.server.present(mid, "start", deck="../voice/empty.env"))
        assert "inside the engagement folder" in outside["message"]
        shown = _json(await env.server.present(mid, "start", deck="deliverables/DLV-0001"))
        assert shown["sharing"] is True and shown["deck"]["slides_with_notes"] == 3
        assert any(name == "start_screenshare" for name, _ in env.stack.bot.calls)
        audio = env.stack.paths[session.id]
        assert "رحب بالحضور" in audio.noted()
        moved = _json(await env.server.present(mid, "goto", slide=2))
        assert moved["slide"] == 2 and moved["notes"] == "اشرح الوضع المرجعي في جملتين."
        assert "error" in _json(await env.server.present(mid, "goto"))
        stopped = _json(await env.server.present(mid, "stop"))
        assert stopped["sharing"] is False
        listened = _json(await env.server.mode(mid, mode="listen"))
        assert listened["mode"] == "listen" and audio.replies is False
        await env.server.leave(mid, None)
        record = json.loads((env.root / "meetings" / mid / "voice-session.json").read_text(encoding="utf-8"))
        assert record["deck"] == "deliverables/DLV-0001/deck.html"
    finally:
        await _close(env)


async def test_refusal_on_the_voice_path(engagement):
    env = engagement
    mid = env.meeting()["id"]
    try:
        joined, session = await _join(env, mid)
        await session.on_participant("join", "p1", "Head of the registrations department")
        assert await until(lambda: session.state == "awaiting_consent", 5.0)
        await session.on_user_turn("لا، مش موافق على التسجيل")
        await session.detect_consent(False, "لا، مش موافق على التسجيل")
        assert await until(lambda: session.state == "declined", 5.0)
        audio = env.stack.paths[session.id]
        assert audio.said()[-1] == lines.line("consent_declined_neutral", "ar") and audio.hearing is False  # no gender stated
        rec = env.svc.get("meetings", mid)
        assert rec["status"] == "joining" and rec["consent"]["ai_participant"] is False and rec["consent"]["objections"]
        left = _json(await env.server.leave(mid, None, exit_reason="consent_declined"))
        assert left["state"] == "left"
    finally:
        await _close(env)


async def test_nothing_is_sent_without_a_plan_fit_to_speak_from(engagement):
    env = engagement
    try:
        no_script = env.meeting(disclosure_script_id=None)["id"]
        refused = _json(await env.server.join(no_script, MEETING_URL, grace_s=5))
        assert refused["error"] == "VoiceJoinError" and "disclosure" in refused["message"]
        english = env.meeting(disclosure_script_id=None, disclosure_script="Hello, I am Horus, an AI agent and not a person. This conversation is recorded and transcribed. Is that all right with you?")["id"]
        refused = _json(await env.server.join(english, MEETING_URL, grace_s=5))
        assert "not written in Arabic" in refused["message"]
        assert env.stack.bot.calls == []
        assert env.svc.get("meetings", no_script)["status"] != "joining"
    finally:
        await _close(env)


async def test_supervised_profile_needs_the_plan_approved(engagement):
    env = engagement
    env.supervisor.set_autonomy("supervised")
    mid = env.meeting()["id"]
    try:
        refused = _json(await env.server.join(mid, MEETING_URL, grace_s=5))
        assert refused["error"] == "RuleViolation" and "approved approval" in refused["message"]
        assert env.stack.bot.calls == []  # the gate holds before any bot is sent
        approval = env.svc.request_approval({"collection": "meetings", "id": mid}, "interview_plan", "Interview plan")
        env.supervisor.decide_approval(approval["id"], "approved")
        joined, session = await _join(env, mid)
        assert joined["state"] == "joined"
        await env.server.leave(mid, None)
    finally:
        await _close(env)


async def test_unconfigured_voice_path_fails_before_joining_with_the_fix(engagement, tmp_path):
    env = engagement
    mid = env.meeting()["id"]
    try:
        env.server._voice_overrides.pop("client")
        empty = tmp_path / "unconfigured.env"
        empty.write_text("", encoding="utf-8")
        from horus_voice.config import VoiceSettings

        env.server._voice_overrides["settings"] = VoiceSettings.load(env_path=empty, environ={"HORUS_VOICE_HOME": str(tmp_path / "home")})
        refused = _json(await env.server.join(mid, MEETING_URL, grace_s=5))
        assert refused["error"] == "VoiceJoinError"
        assert "RECALL_API_KEY" in refused["message"] and "configure-voice" in refused["message"] and "HORUS_MEET_PROVIDER=meetstream" in refused["message"]
        assert env.svc.get("meetings", mid)["status"] != "joining"  # state is untouched
        assert "error" in _json(await env.server.delegations(mid))  # the slow-tier tools need a live voice meeting
    finally:
        await _close(env)


async def test_co_led_meeting_starts_in_listen_mode(engagement):
    env = engagement
    mid = env.meeting(conduct_mode="principal_co_led")["id"]
    try:
        joined, session = await _join(env, mid)
        assert joined["mode"] == "listen" and env.svc.get("meetings", mid)["conduct_mode"] == "principal_co_led"
        await session.on_participant("join", "p1", "Head of the registrations department")
        assert await until(lambda: session.state == "awaiting_consent", 5.0)
        await session.on_user_turn("موافقين")
        await session.detect_consent(True, "موافقين")
        assert await until(lambda: session.state == "live", 5.0)
        audio = env.stack.paths[session.id]
        assert audio.said()[-1] == lines.line("listen_only_notice", "ar") and audio.replies is False
        invited = _json(await env.server.say(mid, "الرقم ده من تقرير الوزارة السنة اللي فاتت."))
        assert invited["spoken"] is True and audio.said()[-1] == "الرقم ده من تقرير الوزارة السنة اللي فاتت."
        await env.server.leave(mid, None)
    finally:
        await _close(env)


async def test_a_no_show_is_not_recorded_as_held(engagement):
    env = engagement
    mid = env.meeting()["id"]
    try:
        joined, session = await _join(env, mid)
        assert joined["state"] == "joined" and session.disclosed_at is None
        left = _json(await env.server.leave(mid, None, exit_reason="no_show"))
        assert left["state"] == "left"
        record = env.svc.get("meetings", mid)
        assert record["bot"]["exit_reason"] == "no_show" and record.get("held_at") is None
        assert env.stack.paths[session.id].said() == []
    finally:
        await _close(env)


def test_waiting_limits_follow_the_planned_start():
    from datetime import datetime, timezone

    from horus_meet.voice import wait_limit_s

    now = datetime(2026, 12, 13, 9, 52, tzinfo=timezone.utc)
    assert wait_limit_s({"scheduled_at": "2026-12-13T10:00:00+00:00"}, now) == 23 * 60  # eight minutes early: until a quarter past
    assert wait_limit_s({"scheduled_at": "2026-12-13T09:30:00Z"}, now) == 300  # long after the start: five minutes more
    assert wait_limit_s({"scheduled_at": "2026-12-13T14:00:00+00:00"}, now) == 2700
    assert wait_limit_s({}, now) == 900


async def test_join_returns_while_horus_waits_to_be_admitted(engagement, monkeypatch):
    from horus_meet import voice as meet_voice

    env = engagement
    monkeypatch.setattr(meet_voice, "JOIN_WAIT_S", 0.5)
    mid = env.meeting()["id"]
    try:
        joining = asyncio.ensure_future(env.server.join(mid, MEETING_URL, grace_s=30))
        assert await until(lambda: any(name == "create_bot" for name, _ in env.stack.bot.calls), 5.0)
        session = next(iter(env.stack.service.sessions.values()))
        await session.on_bot_status("waiting_room", "in_waiting_room")
        waiting = _json(await asyncio.wait_for(joining, 10))
        assert waiting["state"] == "waiting_room" and "listen" in waiting["next"]
        offer = await offer_audio(env.stack.raw, env.stack.bot)
        assert offer.status_code == 200
        await session.on_bot_status("in_call", "in_call_not_recording")
        heard = _json(await env.server.listen(mid, max_wait_s=5))
        assert any(n.get("code") == "admitted" for n in heard["notices"]) and heard["state"] in meet_voice.IN_MEETING
        assert env.svc.get("meetings", mid)["bot"]["admitted_at"]
        await env.server.leave(mid, None)
    finally:
        await _close(env)
