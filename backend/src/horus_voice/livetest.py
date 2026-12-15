"""`horus-voice meeting-test`: the founder's first live run, outside any engagement.

It sends the bot into a meeting the founder hosts, with a labelled test brief: Horus discloses that it
is an AI agent, asks for consent, holds a short exchange in the meeting language, answers one hand-over
the way the slow tier would, closes, and prints the delay of every reply. In an engagement the consent
answer is written to the engagement state before Horus may go on; here there is no engagement, so this
driver records it with the service directly and says so on screen. With a deck (`--present`), Horus
also shares the screen once consent is recorded, presents the slides, ends the presentation (the shared
screen turns to a closing card, and stays up until Horus leaves) and goes on talking.

The transcript of the test is kept in the voice home folder (live-tests/), never in the repository.
"""

from __future__ import annotations

import asyncio
import re
import json
import signal
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from . import lines
from .brief import Fact, MeetingBrief, Person, Question
from .client import VoiceClient, VoiceServiceError

Out = Callable[[str], None]
AUDIO_FAILED = ("audio_never_connected", "audio_not_restored", "pipeline_failed")  # Horus cannot hear or speak

QUESTIONS = {
    "ar": (
        "ممكن حضرتك تعرفني بنفسك وبطبيعة شغلك في جملتين؟",
        "إيه أكتر حاجة بتاخد وقت في شغلك اليومي؟",
        "لو فيه فكرة واحدة تسهل الحاجة دي، تبقى إيه؟",
    ),
    "en": (
        "Could you introduce yourself and your work in a couple of sentences?",
        "What takes the most time in your working day?",
        "If one idea could make that easier, what would it be?",
    ),
}


def _test_purpose(ar: bool, present: bool) -> str:
    if ar:
        return "اختبار تقني لصوت حورس وعرض الشاشة" if present else "اختبار تقني لصوت حورس"
    return "a technical test of the Horus voice and screen sharing" if present else "a technical test of the Horus voice"


def test_brief(language: str = "ar", present: bool = False) -> MeetingBrief:
    """The labelled brief of the live test. `present`: Horus opens by presenting (mode present), then asks."""
    ar = language == "ar"
    key = "ar" if ar else "en"
    return MeetingBrief(
        meeting_id="LIVE-TEST-" + datetime.now().strftime("%Y%m%d-%H%M%S"),
        title="Horus live voice test",
        kind="interview",
        language=key,
        spoken_variety="ar-EG" if ar else "en",
        purpose="اختبار قصير لصوت حورس في اجتماع حقيقي" if ar else "a short test of the Horus voice in a real meeting",
        questions=[Question(id=f"Q{i + 1}", text=text, priority=1 if i < 2 else 2) for i, text in enumerate(QUESTIONS[key])],
        disclosure_script=lines.disclosure(key, purpose=_test_purpose(ar, present)),
        disclosure_script_neutral=lines.disclosure(key, purpose=_test_purpose(ar, present), neutral=True),
        mode="present" if present else "interview",
        facts=[Fact(id="F1", text="ده اختبار تقني قصير لصوت حورس، ومش جزء من أي دراسة." if ar else "This is a short technical test of the Horus voice, not part of any study.")],
        hand_over=["Any number, date, name or fact that is not in this brief."],
        participants=[Person(name="مشارك في الاختبار" if ar else "Test participant", role="stakeholder")],
        time_budget_min=5,
    )


SAMPLE_SLIDES = 3  # the cover, the executive summary and the agenda of the renderer's example deck


def sample_deck(folder: Path, language: str = "ar") -> dict:
    """The first slides of the deliverables engine's example deck (fictional, every figure marked
    illustrative), rendered into `folder` for a presenting test. Returns the deck for create_session."""
    import yaml

    import horus_render
    from horus_render.engine import render_deck

    lang = "en" if language.lower().startswith("en") else "ar"
    spec = yaml.safe_load((Path(horus_render.__file__).parent / "examples" / f"deck-{lang}.yaml").read_text(encoding="utf-8"))
    spec["slides"] = list(spec["slides"])[:SAMPLE_SLIDES]
    result = render_deck(spec, folder)
    if not result.ok:
        raise RuntimeError("the sample deck did not pass the deliverables checks: " + "; ".join(str(e) for e in result.errors[:3]))
    return {
        "html": Path(result.outputs["html"]).read_text(encoding="utf-8"),
        "notes": Path(result.outputs["notes"]).read_text(encoding="utf-8"),
        "title": str((spec.get("meta") or {}).get("title") or "Sample deck"),
    }


def _seconds(value: Optional[float]) -> str:
    return f"{value / 1000:.2f} s" if value is not None else "n/a"


async def line_check(count: int = 25, interval_s: float = 0.2) -> Optional[dict]:
    """Packets lost on the way to the internet and to the router, measured with ping side by side in about five
    seconds. None where ping cannot run. Loss to the internet with none to the router is the line, not the Wi-Fi."""

    async def lost(host: str) -> Optional[float]:
        try:
            proc = await asyncio.create_subprocess_exec("ping", "-c", str(count), "-i", str(interval_s), "-q", host, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            text = (await asyncio.wait_for(proc.communicate(), timeout=count * interval_s + 10))[0].decode(errors="replace")
        except Exception:
            return None
        found = re.search(r"([\d.]+)% packet loss", text)
        return float(found.group(1)) if found else None

    router = None
    try:
        proc = await asyncio.create_subprocess_exec("route", "-n", "get", "default", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        found = re.search(r"gateway:\s*(\S+)", (await asyncio.wait_for(proc.communicate(), timeout=5))[0].decode(errors="replace"))
        router = found.group(1) if found else None
    except Exception:
        pass
    internet, local = await asyncio.gather(lost("1.1.1.1"), lost(router) if router else asyncio.sleep(0, result=None))
    if internet is None:
        return None
    return {"internet": internet, "router": local}


def line_advice(check: Optional[dict]) -> list[str]:
    """What the test says about the line before Horus goes in."""
    if not check:
        return []
    internet, router = check["internet"], check.get("router")
    where = " (none to the router, so the Wi-Fi is fine: it is the line itself)" if router == 0 and internet > 0 else ""
    said = [f"Your internet line right now: {internet:.0f}% of packets lost{where}."]
    if internet >= 3:
        said.append("  ! At this level Horus's voice breaks up and it may mishear you. Restarting the router often clears it; or join the meeting from your phone on mobile data, so that what you hear does not depend on this line.")
    return said


async def meeting_test(client: VoiceClient, url: str, *, language: str = "ar", minutes: float = 4.0, bot_name: Optional[str] = None, out: Out = print, poll_s: float = 10.0, answer_after_s: float = 2.0, record_dir: Optional[Path] = None, stop: Optional[asyncio.Event] = None, end_wait_s: float = 60.0, deck: Optional[dict] = None, present_after_s: float = 2.0, present_limit_s: float = 240.0, last_slide_wait_s: float = 45.0) -> dict:
    """Run the live test against a voice service. Returns the session's final status. With `deck`, Horus
    presents it once consent is recorded: the fast tier narrates each slide and moves on itself; the test ends
    the presentation after Horus has spoken over the last slide (or `last_slide_wait_s` after it appeared, or
    `present_limit_s` after sharing began), and the exchange goes on."""
    lang = "en" if language.lower().startswith("en") else "ar"
    brief = test_brief(lang, present=deck is not None)
    stop = stop or asyncio.Event()
    status = await client.create_session(brief.to_dict(), url, bot_name=bot_name, options={"waiting_room_timeout_s": 300}, deck=deck)
    sid = str(status["session_id"])
    out("Horus is on its way into the meeting. Admit it when it asks to join.")
    seen = 0  # the last event read
    live_since: Optional[float] = None
    answered: set[str] = set()
    tasks: list[asyncio.Task] = []
    record: list[dict] = []
    leaving = False
    left_at: Optional[float] = None  # when the service answered the request to leave
    state = str(status.get("state") or "joining")
    presenting = {"asked": False, "since": None, "last_shown": None, "spoke_on_last": False, "stopping": False, "done": False}

    async def present_start() -> None:
        await asyncio.sleep(present_after_s)
        try:
            await client.act(sid, "present", action="start", slide=1, timeout=60.0)
        except VoiceServiceError as exc:
            presenting["done"] = True
            out(f"  ! sharing the screen failed: {exc}")

    async def present_stop(why: str) -> None:
        if presenting["stopping"] or presenting["done"]:
            return
        presenting["stopping"] = True
        try:
            await client.act(sid, "present", action="stop", timeout=60.0)
        except VoiceServiceError as exc:
            out(f"  ! ending the presentation failed ({why}): {exc}")

    async def answer(delegation_id: str) -> None:
        await asyncio.sleep(answer_after_s)
        try:
            await client.act(sid, "answer", id=delegation_id, text=lines.line("test_answer", lang))
        except VoiceServiceError as exc:
            out(f"  ! the test answer could not be spoken: {exc}")

    async def leave(reason: str) -> None:
        nonlocal leaving, left_at
        if leaving:
            return
        leaving = True
        out("Closing the test.")
        try:
            await client.act(sid, "leave", closing_text=lines.line("test_closing", lang), reason=reason, timeout=150.0)
        except VoiceServiceError as exc:
            out(f"  ! leaving failed: {exc}")
        left_at = time.monotonic()

    try:
        while state not in ("ended", "failed"):
            if stop.is_set() and not leaving:
                await leave("stopped_by_operator")
            if live_since is not None and time.monotonic() - live_since > minutes * 60 and not leaving:
                await leave("test_time_limit")
            if presenting["since"] is not None and not presenting["stopping"] and not presenting["done"] and not leaving:
                now = time.monotonic()
                if presenting["spoke_on_last"]:
                    tasks.append(asyncio.ensure_future(present_stop("the last slide was presented")))
                elif presenting["last_shown"] is not None and now - presenting["last_shown"] > last_slide_wait_s:
                    tasks.append(asyncio.ensure_future(present_stop("the last slide has been up for a while")))
                elif now - presenting["since"] > present_limit_s:
                    tasks.append(asyncio.ensure_future(present_stop("the presentation took too long")))
            if left_at is not None and time.monotonic() - left_at > end_wait_s:
                out("  ! the voice service did not confirm the end of the meeting; the bot was asked to leave. Check the meeting.")
                break
            data = await client.events(sid, seen, wait_s=poll_s)
            state = str(data.get("state") or state)
            for event in data.get("events") or []:
                seen = max(seen, int(event.get("seq") or 0))
                kind = event.get("kind")
                if kind in ("turn", "latency", "consent", "delegation", "notice", "status", "ended", "page", "present_quiet", "interview_quiet", "language_kept", "reply_language", "line", "deck_shown", "addressee", "introductions", "bot"):
                    record.append(event)
                try:
                    if kind == "status":
                        label = {"joining": "joining the meeting", "waiting_room": "waiting to be admitted", "in_call": "in the meeting", "disclosing": "speaking the disclosure", "awaiting_consent": "waiting for the answer to the consent question", "live": "consent recorded; the exchange has started", "declined": "consent refused; Horus is leaving", "ended": "left the meeting", "failed": "could not join"}.get(str(event.get("state")), str(event.get("state")))
                        detail = f" ({event['detail']})" if event.get("detail") and event.get("state") in ("failed", "ended") else ""
                        out(f"[{event.get('t', 0):6.1f} s] {label}{detail}")
                        if event.get("state") == "live":
                            live_since = time.monotonic()
                            if deck is not None and not presenting["asked"]:
                                presenting["asked"] = True
                                tasks.append(asyncio.ensure_future(present_start()))
                    elif kind == "slide":
                        record.append(event)
                        count = event.get("count") or "?"
                        if event.get("sharing") and presenting["since"] is None:
                            presenting["since"] = time.monotonic()
                            out(f"[{event.get('t', 0):6.1f} s] sharing the screen: slide {event.get('n')} of {count}")
                        elif event.get("sharing"):
                            out(f"[{event.get('t', 0):6.1f} s] slide {event.get('n')} of {count}" + (" (moved by Horus)" if event.get("by") == "fast" else ""))
                        else:
                            presenting["done"] = True
                            out(f"[{event.get('t', 0):6.1f} s] the presentation is over; the shared screen shows the closing card and the conversation goes on")
                        if event.get("sharing") and event.get("n") == event.get("count") and presenting["last_shown"] is None:
                            presenting["last_shown"] = time.monotonic()
                    elif kind == "page" and event.get("what") in ("connected", "lost", "connect_failed", "connect_timeout", "meeting_audio_failed", "playback_blocked", "horus_audio_stalled", "horus_audio_missing"):
                        what = str(event.get("what"))
                        if what == "connected":
                            outage = event.get("outage_s")
                            out(f"[{event.get('t', 0):6.1f} s] the bot's page connected the voice (link {event.get('link')}" + (f", after {outage} s without it" if outage and event.get("link") not in (1, "1") else "") + ")")
                        else:
                            out(f"[{event.get('t', 0):6.1f} s] the bot's page: {what.replace('_', ' ')} (link {event.get('link')}" + (f", {event.get('why') or event.get('error')}" if event.get("why") or event.get("error") else "") + ")")
                    elif kind == "present_quiet":
                        out(f"[{event.get('t', 0):6.1f} s] the room was quiet for {event.get('quiet_s')} s on slide {event.get('n')}; Horus was told to go on")
                    elif kind == "line":
                        out(f"[{event.get('t', 0):6.1f} s] the internet line here is losing {event.get('coming_lost'):.0f}% of the meeting audio coming in and {event.get('going_lost'):.0f}% of Horus's voice going out: voices may break up for you, and Horus may mishear. This is the line, not Horus.")
                    elif kind == "deck_shown":
                        if event.get("shown"):
                            out(f"[{event.get('t', 0):6.1f} s] the deck is on the bot's screen ({event.get('after_s')} s after the share began); Horus presents it now")
                        else:
                            out(f"[{event.get('t', 0):6.1f} s] the bot's screen did not report the deck within {event.get('after_s')} s; Horus presents anyway")
                    elif kind == "reply_language":
                        other = {"ar": "English", "en": "Arabic"}.get(str(event.get("language")), "the other language")
                        out(f"[{event.get('t', 0):6.1f} s] Horus began a reply in {other}; the room did not hear it, and {event.get('then')}")
                    elif kind == "language_kept":
                        heard_in = "English" if event.get("heard") == "en" else "Arabic"
                        kept = "Arabic" if event.get("kept") == "ar" else "English"
                        out(f"[{event.get('t', 0):6.1f} s] you spoke {heard_in}; Horus was reminded to answer in {kept}")
                    elif kind == "addressee" and event.get("by") in ("join", "fast", "backstage"):
                        who = event.get("name") or event.get("shown") or "a participant"
                        how = {"male": "as a man", "female": "as a woman"}.get(str(event.get("gender")), None)
                        basis = {"name": "the first name you joined under", "title": "the title in the name you joined under", "plan": "the meeting plan", "own words": "your own words", "backstage": "the Horus team"}.get(str(event.get("basis")), "")
                        if how:
                            out(f"[{event.get('t', 0):6.1f} s] Horus addresses {who} {how}" + (f", as {event.get('address')}" if event.get("address") else "") + (f" (from {basis})" if basis else ""))
                        else:
                            out(f"[{event.get('t', 0):6.1f} s] {who}: nothing states how to address them yet, so Horus speaks without singular address")
                    elif kind == "introductions":
                        out(f"[{event.get('t', 0):6.1f} s] Horus asked for a short introduction, because nothing stated how to address " + ", ".join(str(n) for n in event.get("unknown") or []))
                    elif kind == "interview_quiet":
                        quiet_after = {"statement": "Horus's own words", "question": "Horus's question", "participant": "your words"}.get(str(event.get("after")), "the last words")
                        out(f"[{event.get('t', 0):6.1f} s] the room was quiet for {event.get('quiet_s')} s after {quiet_after}; Horus was told to go on")
                    elif kind == "consent_detected":
                        out(f"  consent answer heard: \"{event.get('quote')}\". This test records it directly; in an engagement it is written to the engagement state first.")
                        try:
                            await client.act(sid, "consent", granted=bool(event.get("granted")), quote=event.get("quote"))
                        except VoiceServiceError as exc:
                            out(f"  ! consent could not be recorded: {exc}")
                    elif kind == "audio":
                        record.append(event)
                        if event.get("connected") is False and event.get("up_s") is not None:
                            out(f"[{event.get('t', 0):6.1f} s] the voice link dropped after {event.get('up_s'):.0f} s" + (f" ({event.get('reason')})" if event.get("reason") else ""))
                        elif event.get("connected") and any(e.get("kind") == "audio" and e.get("connected") is False for e in record[:-1]):
                            out(f"[{event.get('t', 0):6.1f} s] the voice link is back")
                    elif kind == "turn":
                        who = "Horus" if event.get("is_bot") else (event.get("speaker") or "Participant")
                        cut = "  (cut off when the voice dropped)" if event.get("audio_dropped") else "  (interrupted)" if event.get("interrupted") else ""
                        out(f"  {who}: {event.get('text')}{cut}")
                        if event.get("is_bot") and presenting["last_shown"] is not None and not presenting["stopping"]:
                            presenting["spoke_on_last"] = True  # Horus has said its piece over the last slide
                    elif kind == "latency":
                        out(f"      delay after you stopped: first audio {_seconds(event.get('first_audio_ms'))} (transcript {_seconds(event.get('transcript_ms'))}, first word {_seconds(event.get('first_token_ms'))})")
                    elif kind == "delegation" and event.get("status") == "pending" and str(event.get("id")) not in answered:
                        answered.add(str(event.get("id")))
                        out(f"  handed over to the slow tier: {event.get('question')} (this test answers it in {answer_after_s:.0f} s)")
                        tasks.append(asyncio.ensure_future(answer(str(event.get("id")))))
                    elif kind == "agenda" and str(event.get("to") or "").lower() == "close":
                        tasks.append(asyncio.ensure_future(leave("completed")))
                    elif kind == "notice" and event.get("code") in ("line_loss", "reply_language"):
                        pass  # already shown by its own line above, in the founder's words
                    elif kind == "notice":
                        out(f"  ! {event.get('message')}")
                        if event.get("code") in AUDIO_FAILED and not leaving:
                            out("Horus cannot hear or speak in this meeting, so the test ends here.")
                            tasks.append(asyncio.ensure_future(leave("audio_failed")))
                except Exception as exc:  # the test's own printout must never end the meeting (the tenth live test, 15 Dec 2026)
                    out(f"  ! (the test could not show a {kind} event: {exc})")
    finally:
        for task in tasks:
            task.cancel()
        if state not in ("ended", "failed") and not leaving:
            try:
                await client.act(sid, "leave", reason="test_interrupted", timeout=30.0)
            except VoiceServiceError:
                pass
    final = await client.status(sid)
    summary = final.get("latency") or {}
    out("")
    out("Delay after the participant stopped speaking, over the whole test:")
    for name, label in (("first_audio_ms", "first audio from Horus"), ("first_token_ms", "first word from the fast tier"), ("transcript_ms", "final transcript"), ("llm_ttfb_ms", "model, first token"), ("tts_ttfb_ms", "voice, first audio")):
        stats = summary.get(name) or {}
        if stats:
            out(f"  {label:32} median {stats['median'] / 1000:.2f} s, slowest {stats['p95'] / 1000:.2f} s ({stats['n']} replies)")
        else:
            out(f"  {label:32} not measured")
    if record_dir is not None:
        record_dir.mkdir(parents=True, exist_ok=True)
        path = record_dir / f"{brief.meeting_id}.json"
        path.write_text(json.dumps({"status": final, "events": record}, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        out(f"The record of this test is in {path}")
    return final


def install_stop_handler(stop: asyncio.Event) -> None:
    """Control+C closes the test politely instead of leaving the bot in the meeting; a second Control+C
    stops waiting at once."""
    loop = asyncio.get_running_loop()
    main = asyncio.current_task()

    def on_sigint() -> None:
        if stop.is_set() and main is not None:
            main.cancel()
        stop.set()

    try:
        loop.add_signal_handler(signal.SIGINT, on_sigint)
    except (NotImplementedError, RuntimeError):
        pass
