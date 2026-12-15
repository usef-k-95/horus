"""The voice provider, as the meeting tools see it.

On this path the interviewer agent is the slow tier. A realtime service (horus_voice) holds the
conversation; this module sits between that service and the engagement folder:

- before joining it builds the fast tier's brief from the approved meeting plan in state and refuses to
  go on when the plan, the disclosure script, the language or the service is not in order;
- during the meeting it mirrors the service's events into the meeting folder (transcript in the format
  the rest of Horus reads, events, latency), writes the facts to state through the same bridge as the
  other providers, records consent in state BEFORE the service is allowed to start the interview, and
  passes the Supervisor's controls on;
- it hands the slow tier what it needs through `listen`: new turns and the questions the fast tier
  handed over.

Extra data that has no field in the engagement schema lives in two files of the meeting folder:
`voice-brief.json` (what the slow tier told the fast tier) and `voice-session.json` (how the session went).
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from horus_voice.brief import BriefError, MeetingBrief
from horus_voice.client import VoiceClient, VoiceServiceError, ensure_service, fix_or_fallback
from horus_voice.config import VoiceSettings

from .bridge import StateBridge
from .models import Speaker, Utterance

IN_MEETING = ("in_call", "disclosing", "awaiting_consent", "live", "declined", "closing")
ENDED = ("ended", "failed")
JOIN_WAIT_S = 480.0  # the join tool returns after this long even if Horus is still waiting to be admitted
URGENT_KINDS = ("delegation", "notice", "control", "chat", "ended")


class VoiceJoinError(RuntimeError):
    """The meeting cannot be joined on the voice path. The message says how to fix it."""


def brief_path(workspace: Path, meeting_id: str) -> Path:
    return workspace / "meetings" / meeting_id / "voice-brief.json"


def read_extra(workspace: Path, meeting_id: str) -> dict:
    path = brief_path(workspace, meeting_id)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except ValueError as exc:
        raise VoiceJoinError(f"{path} is not valid JSON: {exc}") from exc


def write_extra(workspace: Path, meeting_id: str, extra: dict) -> Path:
    path = brief_path(workspace, meeting_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(extra, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def merge_extra(extra: dict, *, note: Optional[str] = None, facts: Optional[list] = None, hand_over: Optional[list] = None, mode: Optional[str] = None, language: Optional[str] = None, closing_line: Optional[str] = None, address: Optional[dict] = None, purpose_spoken: Optional[str] = None) -> dict:
    """Add to the voice brief of a meeting without losing what is there."""
    out = dict(extra or {})
    if note:
        out["notes"] = (out.get("notes") + "\n" if out.get("notes") else "") + note.strip()
    if facts:
        known = {f.get("id"): f for f in out.get("facts") or [] if f.get("id")}
        merged = [f for f in out.get("facts") or [] if not f.get("id")]
        for i, fact in enumerate(facts):
            fact = {"text": fact} if isinstance(fact, str) else dict(fact)
            if not str(fact.get("text") or "").strip():
                continue
            fact.setdefault("id", f"F{len(known) + len(merged) + 1}")
            known[fact["id"]] = fact
        out["facts"] = merged + list(known.values())
    if hand_over:
        out["hand_over"] = list(dict.fromkeys([*(out.get("hand_over") or []), *[str(h) for h in hand_over if str(h).strip()]]))
    if mode:
        out["mode"] = mode
    if language:
        out["language"] = language
    if closing_line:
        out["closing_line"] = closing_line
    if address:
        out["address"] = {**(out.get("address") or {}), **address}
    if purpose_spoken and purpose_spoken.strip():
        out["purpose_spoken"] = purpose_spoken.strip()
    return out


def build_brief(bridge: StateBridge, workspace: Path, meeting_id: str) -> MeetingBrief:
    """The fast tier's brief from the meeting record in state. Raises VoiceJoinError when the plan is not
    fit to be spoken from: no record, no disclosure script, or a script in the wrong language."""
    if not bridge.enabled:
        raise VoiceJoinError(
            f"there is no meeting record {meeting_id} in this engagement. On the voice path Horus speaks from the meeting plan in state: "
            "create the meeting with its plan (purpose, questions, disclosure script) first."
        )
    from horus_state.language import arabic_share, engagement_language

    meeting = bridge.meeting()
    extra = read_extra(workspace, meeting_id)
    stakeholders: dict[str, dict] = {}
    for participant in meeting.get("participants") or []:
        sid = participant.get("stakeholder")
        if sid and bridge.svc.store.exists("stakeholders", sid):
            stakeholders[sid] = bridge.svc.store.read("stakeholders", sid)
    try:
        engagement = bridge.svc.store.read("engagement")
    except Exception:
        engagement = {}
    client = engagement.get("client") if isinstance(engagement.get("client"), dict) else {}
    organisation = (client or {}).get("name") or (client or {}).get("organisation")
    try:
        brief = MeetingBrief.from_meeting(meeting, language=engagement_language(bridge.svc), extra=extra, stakeholders=stakeholders, organisation=organisation)
        brief.validate()
    except BriefError as exc:
        raise VoiceJoinError(f"{meeting_id} cannot be joined: {exc}.") from exc
    share = arabic_share(brief.disclosure_script)
    if brief.language == "ar" and share < 0.6:
        raise VoiceJoinError(
            f"{meeting_id} is held in Arabic but its disclosure script is not written in Arabic. Write plan.disclosure_script in educated Egyptian Arabic, "
            "or clear it and set plan.disclosure_script_id to horus.disclosure.interview (or horus.disclosure.meeting) to use the standard one."
        )
    if brief.language == "en" and share > 0.4:
        raise VoiceJoinError(f"{meeting_id} is held in English but its disclosure script is written in Arabic. Write plan.disclosure_script in English, or set the meeting language to Arabic.")
    return brief


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class VoiceMeeting:
    """One live meeting on the voice path."""

    provider = "voice"

    def __init__(self, meeting_id: str, workspace: Path, bridge: StateBridge, client: VoiceClient, brief: MeetingBrief, status: dict, *, bot_name: str = "Horus AI (recording)", poll_wait_s: float = 20.0, control_poll_s: float = 1.0) -> None:
        self.meeting_id = meeting_id
        self.bot_name = bot_name
        self._delegation_seen: dict[str, float] = {}
        self.workspace = workspace
        self.bridge = bridge
        self.client = client
        self.brief = brief
        self.session_id = str(status["session_id"])
        self.folder = workspace / "meetings" / meeting_id
        self.run_dir = self.folder / "live"
        (self.run_dir / "controls").mkdir(parents=True, exist_ok=True)
        self.state = str(status.get("state") or "joining")
        self.mode = str(status.get("mode") or brief.mode)
        self.language = brief.language
        self.bot_id: Optional[str] = status.get("bot_id")
        self.started_at = _now_iso()
        self.started = time.monotonic()
        self.last_seq = 0
        self.turns: list[dict] = []
        self.delegations: dict[str, dict] = {}
        self.latency: list[dict] = []
        self.marks: list[dict] = []
        self.agenda: list[dict] = []
        self.notices: list[dict] = []
        self.covered: list[str] = []
        self.consent: Optional[dict] = None
        self.exit_reason: Optional[str] = None
        self.summary: dict = {}
        self.slide: dict = {}
        self.deck_loaded: Optional[str] = None
        self.service_lost = False
        self._pending: list[dict] = []  # things the slow tier has not been told yet
        self._delivered_turns = 0
        self._first_undelivered_at: Optional[float] = None
        self._admitted = False
        self._leave_requested_at: Optional[float] = None
        self._cond = asyncio.Condition()
        self._poll_wait_s = poll_wait_s
        self._control_poll_s = control_poll_s
        self._tasks: list[asyncio.Task] = []
        self._events_file = self.run_dir / "events.jsonl"
        self._transcript_file = self.run_dir / "transcript.jsonl"
        self._latency_file = self.run_dir / "latency.jsonl"

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        self._tasks = [asyncio.ensure_future(self._mirror()), asyncio.ensure_future(self._watch_controls())]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []

    @property
    def ended(self) -> bool:
        return self.state in ENDED or self.service_lost

    async def _wake(self) -> None:
        async with self._cond:
            self._cond.notify_all()

    async def wait_until(self, predicate, timeout: float) -> bool:
        async with self._cond:
            try:
                await asyncio.wait_for(self._cond.wait_for(predicate), timeout=timeout)
                return True
            except asyncio.TimeoutError:
                return bool(predicate())

    # ------------------------------------------------------------------ mirroring the service
    def _append(self, path: Path, payload: dict) -> None:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")

    async def _mirror(self) -> None:
        failures = 0
        while not self.ended:
            try:
                data = await self.client.events(self.session_id, self.last_seq, wait_s=self._poll_wait_s)
                failures = 0
            except asyncio.CancelledError:
                raise
            except VoiceServiceError as exc:
                failures += 1
                if failures >= 5 or exc.status == 404:
                    self.service_lost = True
                    self._pending.append({"kind": "notice", "level": "error", "code": "voice_service_lost", "message": "The voice service stopped answering. Horus can no longer hear or speak in this meeting. Call leave, then follow up with the participants in writing."})
                    await self._wake()
                    return
                await asyncio.sleep(1.0)
                continue
            for event in data.get("events") or []:
                self.last_seq = max(self.last_seq, int(event.get("seq") or 0))
                try:
                    await self._apply(event)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # one bad event must not stop the record of the meeting
                    self._append(self._events_file, {"kind": "error", "where": "mirror", "error": repr(exc), "event": event.get("kind")})
            await self._wake()

    async def _apply(self, event: dict) -> None:
        kind = event.get("kind")
        self._append(self._events_file, event)
        if kind == "status":
            self.state = str(event.get("state") or self.state)
            if self.state in IN_MEETING and not self._admitted:
                self._admitted = True
                self.bridge.on_admitted()
                self._pending.append({"kind": "notice", "level": "info", "code": "admitted", "message": "Horus is in the meeting. The disclosure is spoken as soon as the first person is there."})
            if self.state in ENDED:
                self.exit_reason = event.get("exit_reason") or event.get("detail") or self.exit_reason
        elif kind == "bot":
            self.bot_id = event.get("bot_id")
            self.bridge.on_bot_created("voice", self.bot_id or "", self.bot_name)
        elif kind == "disclosed":
            self.bridge.on_disclosed(str(event.get("text") or self.brief.disclosure_script), event.get("script_id"))
        elif kind == "consent_detected":
            await self.record_consent(bool(event.get("granted")), text=event.get("quote"), detected=True)
        elif kind == "consent":
            self.consent = {k: event.get(k) for k in ("granted", "by", "quote", "at")}
        elif kind == "turn":
            self.turns.append(event)
            speaker = Speaker(id=str(event.get("speaker_id") or "participant"), name=event.get("speaker"), is_bot=bool(event.get("is_bot")))
            utterance = Utterance(speaker=speaker, text=str(event.get("text") or ""), start=float(event.get("start") or 0.0), end=float(event.get("end") or 0.0), is_final=True, received_at=float(event.get("t") or 0.0))
            with self._transcript_file.open("a", encoding="utf-8") as handle:
                handle.write(utterance.model_dump_json() + "\n")
            if self._first_undelivered_at is None:
                self._first_undelivered_at = time.monotonic()
        elif kind == "delegation":
            known = event.get("id") in self.delegations
            self.delegations[str(event.get("id"))] = event
            self._delegation_seen.setdefault(str(event.get("id")), time.monotonic())
            if not known or event.get("status") == "timed_out":
                self._pending.append({"kind": "delegation", "id": event.get("id")})
        elif kind == "latency":
            self.latency.append({k: v for k, v in event.items() if k not in ("seq", "kind", "at")})
            self._append(self._latency_file, event)
        elif kind == "mark":
            self.marks.append(event)
            self.bridge.on_mark(str(event.get("label") or "other"), float(event.get("t") or 0.0), event.get("note"))
        elif kind == "agenda":
            self.agenda.append(event)
            self.covered = list(event.get("covered_all") or self.covered)
            if str(event.get("to") or "").lower() == "close":
                self._pending.append({"kind": "notice", "level": "info", "code": "ready_to_close", "message": "The fast tier reports that the meeting is ready to close. Close it: thank the participants, say the next steps, then call leave."})
        elif kind == "slide":
            self.slide = {"n": event.get("n"), "count": event.get("count"), "sharing": event.get("sharing")}
        elif kind == "mode":
            self.mode = str(event.get("mode") or self.mode)
        elif kind == "language":
            self.language = str(event.get("language") or self.language)
        elif kind == "notice":
            self.notices.append(event)
            if event.get("level") in ("error", "warning", "info"):
                self._pending.append({"kind": "notice", "level": event.get("level"), "code": event.get("code"), "message": event.get("message")})
        elif kind == "chat":
            if event.get("from") != "Horus":
                self._pending.append({"kind": "chat", "from": event.get("from"), "text": event.get("text")})
        elif kind == "participant":
            self._pending.append({"kind": "participant", "change": event.get("change"), "name": event.get("name")})
        elif kind == "addressee":
            # How the voice addresses a person, and why; a wrong one is corrected with brief(address=...).
            self._pending.append({"kind": "addressee", **{k: event.get(k) for k in ("name", "shown", "said", "gender", "address", "title", "basis", "by")}})
        elif kind == "introductions":
            self._pending.append({"kind": "introductions", "unknown": event.get("unknown")})
        elif kind == "ended":
            self.summary = event.get("summary") or {}
            self.exit_reason = event.get("reason") or self.exit_reason
            self._pending.append({"kind": "ended", "reason": self.exit_reason})

    # ------------------------------------------------------------------ consent: state first, then the service
    def _default_giver(self) -> Optional[str]:
        givers = [p.stakeholder for p in self.brief.participants if p.stakeholder and p.role in ("stakeholder", "client")]
        return givers[0] if len(givers) == 1 else None

    async def record_consent(self, granted: bool, given_by: Optional[str] = None, attribution_rule: Optional[str] = None, recording: bool = True, text: Optional[str] = None, detected: bool = False) -> dict:
        """Write the consent decision to the engagement state, and only when that write has succeeded tell
        the voice service. The service does not start the interview before this (integrity rule 22)."""
        given_by = given_by or self._default_giver()
        try:
            self.bridge.on_consent(granted, given_by, attribution_rule or self.brief.attribution_rule, recording, text, strict=True)
        except Exception as exc:
            message = f"The consent answer could not be recorded in the engagement state ({exc}). Horus will not start the interview. Fix the record, then call consent again."
            self._pending.append({"kind": "notice", "level": "error", "code": "consent_not_recorded", "message": message})
            await self._wake()
            raise
        result = await self.client.act(self.session_id, "consent", granted=granted, given_by=given_by, quote=text)
        if detected:
            self._pending.append({"kind": "notice", "level": "info", "code": "consent_recorded", "message": f"Consent {'given' if granted else 'refused'} and recorded in state" + (f': "{text}"' if text else "") + (". Horus has said goodbye; call leave." if not granted else ".")})
        return result

    # ------------------------------------------------------------------ the Supervisor's controls
    async def _watch_controls(self) -> None:
        folder = self.run_dir / "controls"
        while not self.ended:
            for path in sorted(folder.glob("*.json")):
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                    await self._control(str(payload.get("kind")), payload.get("text"), str(payload.get("by") or "supervisor"))
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self._append(self._events_file, {"kind": "error", "where": "controls", "file": path.name, "error": repr(exc)})
                finally:
                    path.unlink(missing_ok=True)
            if self._leave_requested_at is not None and time.monotonic() - self._leave_requested_at > 25 and not self.ended:
                # The Supervisor said leave and the slow tier has not acted: leave anyway.
                self._leave_requested_at = None
                try:
                    await self.client.act(self.session_id, "leave", reason="supervisor_leave")
                except VoiceServiceError:
                    pass
            await asyncio.sleep(self._control_poll_s)

    async def _control(self, kind: str, text: Optional[str], by: str) -> None:
        self._append(self._events_file, {"kind": "control", "control": kind, "text": text, "by": by, "at": _now_iso()})
        self.bridge.on_intervention(kind, text, by)
        try:
            if kind == "pause":
                await self.client.act(self.session_id, "mode", paused=True)
            elif kind == "resume":
                await self.client.act(self.session_id, "mode", paused=False)
            elif kind == "takeover":
                await self.client.act(self.session_id, "mode", mode="listen")
            elif kind == "whisper" and text:
                await self.client.act(self.session_id, "note", note=f"From the Supervisor: {text}")
            elif kind == "leave":
                self._leave_requested_at = time.monotonic()
        except VoiceServiceError as exc:
            self._pending.append({"kind": "notice", "level": "error", "code": "control_failed", "message": f"The Supervisor's {kind} could not be applied: {exc}"})
        self._pending.append({"kind": "control", "control": kind, "text": text, "by": by})
        await self._wake()

    # ------------------------------------------------------------------ what the slow tier reads
    def open_delegations(self) -> list[dict]:
        now = time.monotonic()
        out = []
        for d in self.delegations.values():
            if d.get("status") in ("pending", "timed_out"):
                seen = self._delegation_seen.get(str(d.get("id")), now)
                out.append({"id": d.get("id"), "question": d.get("question"), "reason": d.get("reason"), "asked_by": d.get("asked_by"), "status": d.get("status"), "room_was_told_it_will_follow": bool(d.get("deferred_at")), "waiting_s": round(max(0.0, now - seen), 1)})
        return out

    def _urgent(self) -> bool:
        return self.ended or any(p["kind"] in URGENT_KINDS for p in self._pending)

    async def listen(self, max_wait_s: float = 45.0, turn_batch_s: float = 20.0) -> dict:
        """New turns and whatever needs the slow tier. Returns at once for a hand-over, a Supervisor control,
        a problem or the end of the meeting; otherwise it lets turns gather for a while so that the slow
        tier reads the conversation in passages instead of waking for every sentence."""
        deadline = time.monotonic() + max(0.0, max_wait_s)

        def ready() -> bool:
            if self._urgent():
                return True
            if len(self.turns) > self._delivered_turns and self._first_undelivered_at is not None:
                return time.monotonic() - self._first_undelivered_at >= turn_batch_s
            return False

        while not ready():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            await self.wait_until(ready, min(remaining, 1.0))
        turns = self.turns[self._delivered_turns :]
        self._delivered_turns = len(self.turns)
        self._first_undelivered_at = None
        pending, self._pending = self._pending, []
        return {
            "turns": [{"i": t.get("i"), "speaker": t.get("speaker"), "speaker_id": t.get("speaker_id"), "is_horus": bool(t.get("is_bot")), "text": t.get("text"), "provisional": False, "completed_at": t.get("end"), "interrupted": bool(t.get("interrupted"))} for t in turns],
            "delegations": self.open_delegations(),
            "controls": [{"kind": p["control"], "text": p.get("text"), "by": p.get("by")} for p in pending if p["kind"] == "control"],
            "notices": [{k: v for k, v in p.items() if k != "kind"} for p in pending if p["kind"] == "notice"],
            "chat": [{"from": p.get("from"), "text": p.get("text")} for p in pending if p["kind"] == "chat"],
            "participants": [{"change": p.get("change"), "name": p.get("name")} for p in pending if p["kind"] == "participant"],
            "addressing": [{k: v for k, v in p.items() if k != "kind"} for p in pending if p["kind"] == "addressee"],
            "introductions": [name for p in pending if p["kind"] == "introductions" for name in p.get("unknown") or []],
            "silence": not turns,
            "ended": self.ended,
            **({"outcome": self.exit_reason} if self.ended else {}),
            "now": _now_iso(),
            "elapsed_s": round(time.monotonic() - self.started, 1),
            "state": self.state,
            "mode": self.mode,
            "language": self.language,
            "slide": self.slide or None,
        }

    # ------------------------------------------------------------------ presenting
    def resolve_deck(self, deck: str) -> tuple[Path, Optional[Path]]:
        """A deck path given by the slow tier: inside the engagement folder, a deck.html with its notes beside it."""
        path = Path(deck)
        path = (self.workspace / path).resolve() if not path.is_absolute() else path.resolve()
        if path.is_dir():
            path = path / "deck.html"
        root = self.workspace.resolve()
        if root not in path.parents:
            raise ValueError("the deck must be a file inside the engagement folder")
        if not path.is_file():
            raise ValueError(f"deck not found: {path}. Render the presenting deck first (deck.html with deck.notes.json beside it)")
        notes = path.with_name("deck.notes.json")
        return path, notes if notes.is_file() else None

    async def load_deck(self, deck: str) -> dict:
        path, notes_path = self.resolve_deck(deck)
        notes = json.loads(notes_path.read_text(encoding="utf-8")) if notes_path else None
        result = await self.client.act(self.session_id, "deck", html=path.read_text(encoding="utf-8"), notes=notes, title=path.parent.name)
        self.deck_loaded = str(path.relative_to(self.workspace.resolve()))
        return {**result, "deck": self.deck_loaded, "slides_with_notes": len(notes or {})}

    # ------------------------------------------------------------------ the end
    def coverage(self) -> dict:
        ids = [q.id for q in self.brief.questions]
        covered = [q for q in ids if q in self.covered]
        return {"asked": len(covered), "total": len(ids), "skipped": [q for q in ids if q not in covered]}

    def latency_numbers(self) -> dict:
        out: dict[str, float] = {}
        for name in ("transcript_ms", "first_token_ms", "first_audio_ms", "llm_ttfb_ms", "tts_ttfb_ms"):
            stats = (self.summary or {}).get(name) or {}
            for stat in ("median", "p95"):
                if stats.get(stat) is not None:
                    out[f"{name}_{stat}"] = float(stats[stat])
        if (self.summary or {}).get("turns") is not None:
            out["replies_timed"] = float(self.summary["turns"])
        return out

    def write_report(self) -> Path:
        record = {
            "meeting_id": self.meeting_id,
            "provider": "voice",
            "session_id": self.session_id,
            "bot_id": self.bot_id,
            "language": self.language,
            "mode": self.mode,
            "started_at": self.started_at,
            "ended_at": _now_iso(),
            "exit_reason": self.exit_reason,
            "consent": self.consent,
            "turns": len(self.turns),
            "coverage": self.coverage(),
            "latency_summary": self.summary,
            "latency_samples": self.latency,
            "delegations": list(self.delegations.values()),
            "marks": [{k: m.get(k) for k in ("label", "note", "t", "by")} for m in self.marks],
            "agenda": [{k: a.get(k) for k in ("to", "covered", "note", "t")} for a in self.agenda],
            "notices": [{k: n.get(k) for k in ("code", "level", "message", "t")} for n in self.notices],
            "deck": self.deck_loaded,
        }
        (self.folder / "voice-session.json").write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        (self.run_dir / "report.json").write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")

        def stat(name: str) -> str:
            s = (self.summary or {}).get(name) or {}
            return f"median {s['median'] / 1000:.2f} s, 95th percentile {s['p95'] / 1000:.2f} s ({s['n']} replies)" if s else "not measured"

        answered = [d for d in self.delegations.values() if d.get("status") in ("spoken", "spoken_late")]
        lines = [
            f"# Meeting report: {self.meeting_id}",
            "",
            f"Path: voice. Language: {self.language}. Outcome: {self.exit_reason or self.state}. Turns: {len(self.turns)}.",
            f"Consent: {'given' if (self.consent or {}).get('granted') else 'refused' if self.consent else 'not recorded'}.",
            "",
            "## Delay after the speaker stopped",
            f"- First audio from Horus: {stat('first_audio_ms')}",
            f"- First word from the fast tier: {stat('first_token_ms')}",
            f"- Final transcript: {stat('transcript_ms')}",
            "",
            "## Hand-overs to the slow tier",
            f"{len(self.delegations)} handed over, {len(answered)} answered in the meeting, {sum(1 for d in self.delegations.values() if d.get('late'))} answered after the room was told the answer would follow.",
            "",
            f"Questions covered: {self.coverage()['asked']} of {self.coverage()['total']}. Marks: {len(self.marks)}. Problems reported: {sum(1 for n in self.notices if n.get('level') == 'error')}.",
        ]
        path = self.run_dir / "report.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    async def finish(self, closing_text: Optional[str], exit_reason: str) -> dict:
        """Close the meeting on the service, wait for the record to be complete, write state and the report."""
        if not self.ended:
            try:
                await self.client.act(self.session_id, "leave", closing_text=closing_text, reason=exit_reason, timeout=150.0)
            except VoiceServiceError as exc:
                self._pending.append({"kind": "notice", "level": "error", "code": "leave_failed", "message": str(exc)})
        await self.wait_until(lambda: self.state in ENDED or self.service_lost, 20.0)
        await self.stop()
        reported = self.exit_reason
        if self.state != "ended":
            exit_reason = reported or exit_reason
        elif exit_reason == "completed" and reported in ("no_show", "not_admitted"):
            exit_reason = reported  # the bot left on its own because nobody came or nobody let it in
        self.exit_reason = self.exit_reason or exit_reason
        transcript_path = str(self._transcript_file.relative_to(self.workspace)) if self._transcript_file.exists() else None
        self.bridge.on_left(transcript_path, len(self.turns), self.coverage(), self.latency_numbers(), exit_reason, "voice", language=self.language)
        report = self.write_report()
        await self.client.aclose()
        return {"state": "left" if self.state == "ended" else self.state, "outcome": exit_reason, "report": str(report), "transcript": transcript_path, "session_record": str((self.folder / "voice-session.json").relative_to(self.workspace)), "coverage": self.coverage(), "latency": self.latency_numbers()}


def wait_limit_s(meeting: dict, now: Optional[datetime] = None) -> int:
    """Seconds from now until fifteen minutes after the planned start: how long Horus waits to be admitted
    and, once in, for the first person. At least five minutes and at most forty-five; fifteen when the
    start is not recorded."""
    try:
        start = datetime.fromisoformat(str(meeting.get("scheduled_at")).replace("Z", "+00:00"))
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return 900
    left = (start - (now or datetime.now(timezone.utc))).total_seconds() + 900
    return int(min(2700, max(300, left)))


async def join_voice(meeting_id: str, meeting_url: str, workspace: Path, *, conduct_mode: str = "interviewer", display_name: Optional[str] = None, grace_s: Optional[int] = None, settings: Optional[VoiceSettings] = None, client: Optional[VoiceClient] = None, wait_admission: bool = True) -> tuple[VoiceMeeting, dict]:
    """Everything that must be true before a bot is sent, in order, then the join itself:
    the plan and its disclosure script (the brief), the voice service, and the state gate (rule 21)."""
    settings = settings or VoiceSettings.load()
    bridge = StateBridge(workspace, meeting_id)
    brief = build_brief(bridge, workspace, meeting_id)
    if conduct_mode in ("principal_co_led", "human") and not read_extra(workspace, meeting_id).get("mode"):
        brief.mode = "listen"  # a person leads: Horus discloses, then listens and speaks when it is invited
    if client is None:
        try:
            client = await ensure_service(settings, language=brief.language)
        except VoiceServiceError as exc:
            raise VoiceJoinError(str(exc)) from exc
    bridge.check_can_join(conduct_mode)  # the policy gate: raises when the plan is not approved (rule 21)
    limit = wait_limit_s(bridge.meeting() if bridge.enabled else {})
    grace_s = int(grace_s or limit)
    try:
        status = await client.create_session(brief.to_dict(), meeting_url, bot_name=display_name, options={"waiting_room_timeout_s": grace_s, "empty_room_wait_s": float(limit), "empty_room_leave_s": limit})
    except VoiceServiceError as exc:
        raise VoiceJoinError(str(exc) if exc.gate or exc.status == 409 else fix_or_fallback(f"The voice service could not send the bot: {exc}.")) from exc
    meeting = VoiceMeeting(meeting_id, workspace, bridge, client, brief, status, bot_name=display_name or settings.bot_name)
    meeting.start()
    if wait_admission:
        await meeting.wait_until(lambda: meeting.state in IN_MEETING or meeting.ended, min(float(grace_s) + 30.0, JOIN_WAIT_S))
    return meeting, status
