"""MCP server for live meetings (ARCHITECTURE.md §5.5). Launched by the plugin's .mcp.json:
    horus-meet-mcp --workspace <engagement folder>

Three providers, chosen by HORUS_MEET_PROVIDER:
- voice (default): a realtime voice service holds the conversation (the fast tier) and the interviewer
  agent is the slow tier: it briefs, monitors through `listen`, answers hand-overs and writes the records.
- meetstream (fallback): the interviewer speaks every line itself with `say`, as before.
- mock: no network, for tests and evals.
The same tool names work on every provider. Supervisor controls arrive through the run folder's controls
channel (`horus meet whisper|pause|leave`). Horus never changes provider during a meeting."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Optional

from mcp.server.mcpserver import MCPServer

from .adapters.base import BotAdapter, TTSAdapter
from .bridge import StateBridge
from .config import Settings
from .models import ControlKind
from .session import MeetingSession
from .spike import DISCLOSURE_CHAT

mcp = MCPServer(
    "horus-meet",
    instructions=(
        "Live meetings for Horus. On the voice path (default) a fast spoken tier holds the conversation and you are the slow tier: "
        "call brief before joining, then join, then loop listen. Answer every hand-over that listen returns with answer, at once and in the "
        "meeting language. Use say only for words that must come from you verbatim. The disclosure is spoken and consent is recorded "
        "automatically; check both in what listen returns. Close with leave. On the fallback path (meetstream) call join, disclose, "
        "consent, then loop listen and say, then leave. Honour controls returned by listen (whisper, pause, resume, takeover, leave) immediately."
    ),
)

_sessions: dict[str, dict[str, Any]] = {}
_ingress = None
_settings: Optional[Settings] = None
_voice_overrides: dict[str, Any] = {}  # tests place a ready `client` and `settings` here


def settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings.load()
    return _settings


def workspace() -> Path:
    return Path(os.environ.get("HORUS_WORKSPACE") or os.getcwd())


def _ok(payload: Any) -> str:
    return json.dumps(payload, default=str, ensure_ascii=False)


def _err(exc: Exception) -> str:
    return json.dumps({"error": type(exc).__name__, "message": str(exc)})


def _entry(meeting_id: str) -> dict[str, Any]:
    try:
        return _sessions[meeting_id]
    except KeyError as exc:
        raise KeyError(f"no live session for {meeting_id}; call join first") from exc


def _provider() -> str:
    return os.environ.get("HORUS_MEET_PROVIDER") or os.environ.get("EVAL_HORUS_MEET_PROVIDER") or settings().provider


def _voice(meeting_id: str):
    """The live voice meeting, or None when this meeting runs on another provider."""
    return _entry(meeting_id).get("voice")


def _voice_only(meeting_id: str):
    entry = _sessions.get(meeting_id)
    if entry is None:
        raise KeyError(f"no live session for {meeting_id}; call join first")
    if entry.get("voice") is None:
        raise RuntimeError("this tool works on the voice path only. On the fallback path the interviewer speaks every line itself: use listen and say.")
    return entry["voice"]


def _recorded_conduct_mode(meeting_id: str) -> str:
    try:
        bridge = StateBridge(workspace(), meeting_id)
        return str((bridge.meeting().get("conduct_mode") if bridge.enabled else None) or "interviewer")
    except Exception:
        return "interviewer"


async def _release_port_from_voice_service(port: int) -> None:
    """The fallback path listens on the same local port as a local voice service. When the Supervisor has
    switched provider, ask an idle voice service to stop so the port is free. It refuses while a meeting is live."""
    try:
        from horus_voice.client import VoiceClient
        from horus_voice.config import VoiceSettings

        vs = VoiceSettings.load()
        token = vs.resolve_control_token(create=False)
        if not (vs.service_is_local and vs.port == port and token):
            return
        client = VoiceClient(vs.service_url, token, timeout=5.0)
        try:
            if await client.health():
                await client.shutdown()
                for _ in range(40):
                    if not await client.health():
                        break
                    await asyncio.sleep(0.25)
        finally:
            await client.aclose()
    except Exception:
        return


async def _build(meeting_id: str, chat_text: Optional[str]) -> tuple[BotAdapter, TTSAdapter, Optional[object]]:
    global _ingress
    cfg = settings()
    provider = os.environ.get("HORUS_MEET_PROVIDER") or os.environ.get("EVAL_HORUS_MEET_PROVIDER") or cfg.provider
    if provider == "mock":
        from .adapters.mock import MockBotAdapter, MockParticipant, MockTTS
        from .models import Speaker

        lines = json.loads(os.environ.get("HORUS_MEET_MOCK_LINES") or "[]") or ["Yes, that's fine.", "Cost is the main obstacle.", "Start with firms already filing online. Goodbye."]
        scale = float(os.environ.get("HORUS_MEET_MOCK_SCALE") or os.environ.get("EVAL_HORUS_MEET_MOCK_SCALE") or "1.0")
        return MockBotAdapter(MockParticipant(Speaker(id="p1", name=os.environ.get("HORUS_MEET_MOCK_NAME", "Participant")), lines), time_scale=scale), MockTTS(time_scale=scale), None
    from .adapters.elevenlabs import ElevenLabsTTS

    if provider == "meetstream":
        from .adapters.meetstream import Ingress, MeetStreamBotAdapter

        missing = cfg.missing_for_real_run("meetstream")
        if missing:
            raise RuntimeError("not configured: " + ", ".join(missing))
        if _ingress is None:
            await _release_port_from_voice_service(cfg.local_port)
            _ingress = Ingress(port=cfg.local_port)
        tts = ElevenLabsTTS(cfg.elevenlabs_api_key, cfg.elevenlabs_voice_id, model_id=cfg.elevenlabs_model_id, output_format=cfg.elevenlabs_output_format)
        bot = MeetStreamBotAdapter(cfg.meetstream_api_key, _ingress, cfg.public_base_url, api_base=cfg.meetstream_api_base, transcript_preset=cfg.transcript_preset, bot_message=chat_text or DISCLOSURE_CHAT, custom_attributes={"meeting_id": meeting_id})
        return bot, tts, _ingress
    if provider == "recall":
        from .adapters.recall import RecallBotAdapter

        tts = ElevenLabsTTS(cfg.elevenlabs_api_key, cfg.elevenlabs_voice_id, model_id=cfg.elevenlabs_model_id, output_format="mp3_44100_128")
        placeholder = await tts.synthesize("Hello.")
        bot = RecallBotAdapter(cfg.recall_api_key, cfg.recall_region, cfg.public_ws_url, local_ws_port=cfg.local_ws_port, placeholder_clip=placeholder)
        return bot, tts, None
    raise RuntimeError(f"unknown provider {provider!r}")


@mcp.tool()
async def join(meeting_id: str, meeting_url: str, display_name: Optional[str] = None, platform: str = "meet", grace_s: Optional[int] = None, chat_text: Optional[str] = None, conduct_mode: Optional[str] = None) -> str:
    """Dispatch the Horus bot into a meeting and wait for admission. Fails before dispatch when the engagement state says the meeting plan is not approved or has no disclosure script, and on the voice path when the voice service is not ready (the message says how to fix it or how to use the fallback path). conduct_mode defaults to the meeting record's; principal_co_led and human start Horus in listen mode. grace_s (how long to wait to be admitted) defaults to fifteen minutes after the planned start; on the voice path the bot also leaves by itself if nobody has joined by then, and join returns state waiting_room after eight minutes if Horus is still waiting (loop listen: it reports admitted, or ended)."""
    try:
        conduct_mode = conduct_mode or _recorded_conduct_mode(meeting_id)
        if meeting_id in _sessions:
            live = _sessions[meeting_id]
            return _ok({"state": live["voice"].state if live.get("voice") else live["session"].state.value, "note": "already joined"})
        if _provider() == "voice":
            from .voice import IN_MEETING, join_voice

            meeting, _status = await join_voice(meeting_id, meeting_url, workspace(), conduct_mode=conduct_mode, display_name=display_name, grace_s=grace_s, client=_voice_overrides.get("client"), settings=_voice_overrides.get("settings"))
            if meeting.ended or meeting.service_lost:
                detail = meeting.exit_reason or "not admitted in time"
                await meeting.finish(None, "not_admitted")
                return _ok({"state": "not_admitted", "detail": detail, "run_dir": str(meeting.run_dir)})
            _sessions[meeting_id] = {"voice": meeting, "bridge": meeting.bridge}
            if meeting.state not in IN_MEETING:
                return _ok({"state": "waiting_room", "provider": "voice", "voice_state": meeting.state, "session_id": meeting.session_id, "run_dir": str(meeting.run_dir), "language": meeting.language, "mode": meeting.mode, "next": "Horus is still waiting to be admitted; the bot keeps waiting until fifteen minutes after the planned start. Loop listen: it returns with the notice admitted once Horus is let in, or reports ended with outcome not_admitted."})
            return _ok({"state": "joined", "provider": "voice", "voice_state": meeting.state, "session_id": meeting.session_id, "bot_id": meeting.bot_id, "run_dir": str(meeting.run_dir), "language": meeting.language, "mode": meeting.mode, "next": "The disclosure is spoken from the approved plan as soon as someone is in the room, and the answer to it is recorded in state. Loop listen; answer hand-overs with answer."})
        bridge = StateBridge(workspace(), meeting_id)
        bridge.check_can_join(conduct_mode)  # raises on rules 21 and 22
        bot, tts, ingress = await _build(meeting_id, chat_text)
        run_dir = workspace() / "meetings" / meeting_id / "live"
        session = MeetingSession(meeting_id, bot, tts, run_dir, platform=platform, bot_name=display_name or settings().bot_name)
        _sessions[meeting_id] = {"session": session, "bot": bot, "bridge": bridge, "ingress": ingress}
        admitted = await session.start(meeting_url, int(grace_s or 300))
        bridge.on_bot_created(getattr(bot, "name", "unknown"), getattr(bot, "bot_id", "") or "", session.report.bot_name)
        if not admitted:
            await session.leave(None)
            _sessions.pop(meeting_id, None)
            return _ok({"state": "not_admitted", "run_dir": str(run_dir)})
        bridge.on_admitted()
        return _ok({"state": session.state.value, "bot_id": getattr(bot, "bot_id", None), "run_dir": str(run_dir), "admission_s": session.report.admission_s})
    except Exception as exc:
        return _err(exc)


@mcp.tool()
async def disclose(meeting_id: str, script: str, chat_text: Optional[str] = None, script_id: Optional[str] = None) -> str:
    """Speak the disclosure script and post the short chat version. Do this within the first minute. On the voice path the disclosure is spoken automatically, word for word from the approved plan; this call waits until it has been spoken."""
    try:
        e = _entry(meeting_id)
        v = e.get("voice")
        if v is not None:
            after = ("awaiting_consent", "live", "declined", "closing")
            if v.state == "in_call":
                try:
                    await v.client.act(v.session_id, "disclose")
                except Exception:
                    pass  # it is already being spoken, or the room is still empty
            done = await v.wait_until(lambda: v.state in after or v.ended, 90.0)
            return _ok({"state": "disclosed" if done and not v.ended else v.state, "voice_state": v.state, "automatic": True, "note": "The words spoken are the disclosure script of the approved plan; a different script argument is not used."})
        await e["session"].disclose(script, chat_text or DISCLOSURE_CHAT)
        e["bridge"].on_disclosed(script, script_id)
        return _ok({"state": e["session"].state.value})
    except Exception as exc:
        return _err(exc)


@mcp.tool()
async def consent(meeting_id: str, granted: bool, given_by: Optional[str] = None, attribution_rule: str = "background", recording: bool = True, text: Optional[str] = None) -> str:
    """Record the participant's consent decision (given_by is a stakeholder id). When granted is false, say goodbye and call leave. On the voice path the fast tier records a clear answer by itself; call this only to correct it or when listen reports that consent is still open."""
    try:
        e = _entry(meeting_id)
        v = e.get("voice")
        if v is not None:
            await v.record_consent(granted, given_by, attribution_rule, recording, text)
            await v.wait_until(lambda: v.state in ("live", "declined") or v.ended, 5.0)
            return _ok({"state": v.state, "granted": granted})
        s: MeetingSession = e["session"]
        from .models import Speaker, Turn

        turn = Turn(speaker=Speaker(id=given_by or "unknown"), text=text or ("consent given" if granted else "declined"), start=0, end=0, last_final_received_at=s.clock(), completed_at=s.clock(), utterances=1)
        s.record_consent(turn, granted)
        e["bridge"].on_consent(granted, given_by, attribution_rule, recording, text)
        return _ok({"state": s.state.value, "granted": granted})
    except Exception as exc:
        return _err(exc)


@mcp.tool()
async def listen(meeting_id: str, max_wait_s: float = 45.0) -> str:
    """Wait until the participant finishes a turn or a Supervisor control arrives. Returns turns (text, speaker, provisional), controls and whether the meeting ended. On the voice path it returns the new turns of both sides, the hand-overs waiting for an answer (delegations), notices, chat, controls, how the voice addresses each person and from what source (addressing; correct a wrong one with brief(address=...)) and the people it asked to introduce themselves (introductions); it returns at once when a hand-over, a control or a problem arrives, and otherwise lets turns gather for about twenty seconds."""
    try:
        e = _entry(meeting_id)
        v = e.get("voice")
        if v is not None:
            return _ok(await v.listen(max_wait_s))
        result = await e["session"].listen(max_wait_s)
        for c in result.controls:
            e["bridge"].on_intervention(c.kind.value, c.text, c.by)
        return _ok({"turns": [{"speaker": t.speaker.name or t.speaker.id, "speaker_id": t.speaker.id, "text": t.text, "provisional": t.provisional, "completed_at": round(t.completed_at, 2)} for t in result.turns], "controls": [{"kind": c.kind.value, "text": c.text, "by": c.by} for c in result.controls], "silence": result.silence, "ended": result.ended, "elapsed_s": round(result.elapsed_s, 1), "state": e["session"].state.value})
    except Exception as exc:
        return _err(exc)


@mcp.tool()
async def say(meeting_id: str, text: str) -> str:
    """Speak to the meeting. Keep it to one or two sentences; participants cannot interrupt long passages gracefully. On the voice path the words are spoken exactly as written at the next natural pause, in the meeting language; the fast tier keeps the conversation going, so use it only for words that must come from you."""
    try:
        e = _entry(meeting_id)
        v = e.get("voice")
        if v is not None:
            result = await v.client.act(v.session_id, "say", text=text)
            return _ok({"spoke": result.get("text") or text, "spoken": bool(result.get("spoken"))})
        await e["session"].say(text)
        return _ok({"spoke": text, "speaking_until": round(e["session"].speaking_until, 2)})
    except Exception as exc:
        return _err(exc)


@mcp.tool()
async def chat(meeting_id: str, text: str) -> str:
    """Post a message in the meeting chat (links, the disclosure text, a summary)."""
    try:
        e = _entry(meeting_id)
        v = e.get("voice")
        if v is not None:
            result = await v.client.act(v.session_id, "chat", text=text)
            return _ok({"posted": text if result.get("posted") else None})
        await e["bot"].send_chat(text)
        e["session"]._log("chat", text=text)
        return _ok({"posted": text})
    except Exception as exc:
        return _err(exc)


@mcp.tool()
async def mark(meeting_id: str, label: str, note: Optional[str] = None) -> str:
    """Timestamp a labelled moment: consent_given, off_record_start, off_record_end, document_promised, document_shared, directive, decision, referral."""
    try:
        e = _entry(meeting_id)
        v = e.get("voice")
        if v is not None:
            await v.client.act(v.session_id, "mark", label=label, note=note)  # the service times it; the mirror writes it to state
            return _ok({"label": label, "at": round(float((await v.client.status(v.session_id)).get("elapsed_s") or 0.0), 2)})
        at = e["session"].clock()
        e["session"]._log("mark", label=label, note=note)
        e["bridge"].on_mark(label, at, note)
        return _ok({"label": label, "at": round(at, 2)})
    except Exception as exc:
        return _err(exc)


@mcp.tool()
async def status(meeting_id: str) -> str:
    """Current state, elapsed time, turns so far, latency statistics."""
    try:
        e = _entry(meeting_id)
        v = e.get("voice")
        if v is not None:
            remote = await v.client.status(v.session_id)
            return _ok({"state": remote.get("state"), "provider": "voice", "mode": remote.get("mode"), "language": remote.get("language"), "elapsed_s": remote.get("elapsed_s"), "disclosed": remote.get("disclosed"), "consent": remote.get("consent"), "paused": remote.get("paused"), "audio_connected": remote.get("audio_connected"), "transcript_utterances": len(v.turns), "open_delegations": v.open_delegations(), "presenter": remote.get("presenter"), "participants": remote.get("participants"), "summary": remote.get("latency")})
        s: MeetingSession = e["session"]
        return _ok({"state": s.state.value, "elapsed_s": round(s.clock(), 1), "turns_timed": len(s.report.turns), "transcript_utterances": len(s.transcript), "summary": s.report.summary()})
    except Exception as exc:
        return _err(exc)


@mcp.tool()
async def transcript(meeting_id: str, since: int = 0) -> str:
    """Final transcript utterances captured so far, starting at index `since`."""
    try:
        e = _entry(meeting_id)
        v = e.get("voice")
        if v is not None:
            rows = v.turns[since:]
            return _ok({"from": since, "count": len(rows), "utterances": [{"i": since + i, "speaker": t.get("speaker"), "is_horus": bool(t.get("is_bot")), "text": t.get("text"), "start": t.get("start"), "end": t.get("end")} for i, t in enumerate(rows)]})
        items = e["session"].transcript[since:]
        return _ok({"from": since, "count": len(items), "utterances": [{"i": since + i, "speaker": u.speaker.name or u.speaker.id, "text": u.text, "start": round(u.start, 1), "end": round(u.end, 1)} for i, u in enumerate(items)]})
    except Exception as exc:
        return _err(exc)


@mcp.tool()
async def leave(meeting_id: str, closing_text: Optional[str] = None, exit_reason: str = "completed") -> str:
    """Say the closing text, leave the meeting, archive the transcript and write the meeting facts to state. On the voice path, without closing_text Horus says the plan's closing line or the standard one."""
    try:
        e = _sessions.pop(meeting_id, None)
        if e is None:
            return _ok({"state": "not_live"})
        if e.get("voice") is not None:
            return _ok(await e["voice"].finish(closing_text, exit_reason))
        s: MeetingSession = e["session"]
        await s.leave(closing_text)
        summary = s.report.summary()
        coverage = {"asked": len(s.report.turns), "total": len(s.report.turns), "skipped": []}
        latency = {k: v for k, v in summary.items() if k.endswith("_ms_median") or k.endswith("_ms_p95")}
        transcript_path = str((s.run_dir / "transcript.jsonl").relative_to(workspace())) if (s.run_dir / "transcript.jsonl").exists() else None
        e["bridge"].on_left(transcript_path, len(s.transcript), coverage, {k: (v or 0) for k, v in latency.items()}, exit_reason, getattr(e["bot"], "name", "unknown"))
        post = None
        if hasattr(e["bot"], "fetch_post_call"):
            try:
                post = await e["bot"].fetch_post_call()
                (s.run_dir / "post_call.json").write_text(json.dumps(post, default=str, indent=2), encoding="utf-8")
            except Exception as exc:  # post-call data is a bonus, never a blocker
                post = {"error": str(exc)}
        s.write_report()
        return _ok({"state": s.state.value, "outcome": s.report.outcome, "report": str(s.run_dir / "report.md"), "transcript": transcript_path, "post_call": "post_call.json" if post else None})
    except Exception as exc:
        return _err(exc)


# ---- the slow tier's tools (voice path) ----------------------------------------------------
@mcp.tool()
async def brief(meeting_id: str, note: Optional[str] = None, facts: Optional[list] = None, hand_over: Optional[list] = None, respond: bool = False, mode: Optional[str] = None, language: Optional[str] = None, closing_line: Optional[str] = None, address: Optional[dict] = None, purpose_spoken: Optional[str] = None) -> str:
    """Brief the fast tier. Before join: saved with the meeting and built into its instructions (facts it may state, topics it must always hand over, starting mode interview, present or listen, language ar or en, how to address each person (`address`: by stakeholder id or by the name they will join under, either the form of address alone or {"address": "الدكتورة منى", "gender": "female"}, the gender only as a source states it), a closing line, and purpose_spoken: the phrase the standard disclosure says Horus is there for, in the meeting language, naming the study and the client). During the meeting: note, facts and address reach it at once as a backstage note (address corrects how a person in the room is addressed, at once); respond=true makes it speak to the note at the next pause. Facts are short sentences in the meeting language, each one something Horus may say as stated; give each an id."""
    try:
        from .voice import merge_extra, read_extra, write_extra

        entry = _sessions.get(meeting_id)
        if entry is not None and entry.get("voice") is None:
            raise RuntimeError("this tool works on the voice path only. On the fallback path the interviewer speaks every line itself: use listen and say.")
        if entry is None and _provider() != "voice":
            raise RuntimeError("this tool works on the voice path only (HORUS_MEET_PROVIDER=voice).")
        clean_facts = [{"text": f} if isinstance(f, str) else dict(f) for f in (facts or [])]
        extra = merge_extra(read_extra(workspace(), meeting_id), note=note, facts=clean_facts, hand_over=hand_over, mode=mode if entry is None else None, language=language if entry is None else None, closing_line=closing_line, address=address, purpose_spoken=purpose_spoken if entry is None else None)
        path = write_extra(workspace(), meeting_id, extra)
        if entry is None:
            return _ok({"saved": str(path.relative_to(workspace())), "facts": len(extra.get("facts") or []), "live": False, "next": "join builds these into the fast tier's instructions"})
        v = entry["voice"]
        people = [{"name": key, **(value if isinstance(value, dict) else {"address": value})} for key, value in (address or {}).items()] or None
        sent = await v.client.act(v.session_id, "note", note=note, facts=[f for f in extra.get("facts") or [] if f.get("text") in {c.get("text") for c in clean_facts}], respond=respond, people=people)
        return _ok({"saved": str(path.relative_to(workspace())), "live": True, **sent})
    except Exception as exc:
        return _err(exc)


@mcp.tool()
async def delegations(meeting_id: str) -> str:
    """The questions the fast tier has handed over that still need an answer, oldest first (voice path). listen returns the same list; use this to re-check without waiting."""
    try:
        v = _voice_only(meeting_id)
        return _ok({"delegations": v.open_delegations(), "state": v.state})
    except Exception as exc:
        return _err(exc)


@mcp.tool()
async def answer(meeting_id: str, delegation_id: str, text: str) -> str:
    """Answer a hand-over (voice path). The text is spoken word for word at the next natural pause, so write it as speech in the meeting language: one to three short sentences, numbers in words, no lists, nothing that is not supported by the evidence. If you cannot answer from the record, say so plainly and say what will follow in writing."""
    try:
        v = _voice_only(meeting_id)
        return _ok(await v.client.act(v.session_id, "answer", id=delegation_id, text=text))
    except Exception as exc:
        return _err(exc)


@mcp.tool()
async def present(meeting_id: str, action: str = "start", deck: Optional[str] = None, slide: Optional[int] = None) -> str:
    """Present a deck on the shared screen (voice path). action=start shares the screen and the fast tier narrates from the slide notes: give deck, the path inside the engagement folder of the presenting deck (deck.html with deck.notes.json beside it), the first time. action=goto moves to slide. action=stop says the presentation is complete, ends the screen share and turns the voice to the discussion (interview mode). Consent must be recorded first."""
    try:
        v = _voice_only(meeting_id)
        if action not in ("start", "stop", "goto"):
            raise ValueError("action must be start, stop or goto")
        loaded = None
        if deck:
            loaded = await v.load_deck(deck)
        if action == "start" and not v.deck_loaded:
            raise ValueError("give the deck path the first time: deck='deliverables/<id>/deck.html'")
        if action == "goto" and slide is None:
            raise ValueError("goto needs the slide number")
        result = await v.client.act(v.session_id, "present", action=action, slide=slide)
        return _ok({**result, **({"deck": loaded} if loaded else {})})
    except Exception as exc:
        return _err(exc)


@mcp.tool()
async def mode(meeting_id: str, mode: Optional[str] = None, language: Optional[str] = None) -> str:
    """Change how Horus takes part (voice path). mode: interview (asks the planned questions), present (narrates the deck on screen) or listen (hears and records, never speaks unless you call say). language: ar or en, when the room has switched language; the voice, the recognition and the fast tier follow."""
    try:
        v = _voice_only(meeting_id)
        if not mode and not language:
            raise ValueError("give mode, language or both")
        return _ok(await v.client.act(v.session_id, "mode", mode=mode, language=language))
    except Exception as exc:
        return _err(exc)


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(prog="horus-meet-mcp")
    parser.add_argument("--workspace", default=os.environ.get("HORUS_WORKSPACE") or os.getcwd())
    parser.add_argument("--transport", default="stdio", choices=["stdio", "sse", "streamable-http"])
    args = parser.parse_args(argv)
    os.environ["HORUS_WORKSPACE"] = str(Path(args.workspace).resolve())
    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
