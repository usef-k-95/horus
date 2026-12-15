"""One voice session per meeting: lifecycle, gates, the event log, and the meeting-level behaviour
(disclosure, consent, modes, hand-overs, presenting, closing).

The session does not touch audio. It drives an `AudioPath` (the realtime pipeline, or a fake in tests)
and a bot client (Recall, or a fake). Everything that happens is appended to an event log that the
engagement side reads by long-polling, mirrors into the meeting folder and writes into state.

Gates, enforced here as well as by the engagement state (integrity rules 21 and 22):
- no session without a brief that carries a disclosure script (`MeetingBrief.validate`);
- nothing is said by either tier before the disclosure has been spoken;
- no interviewing or presenting before consent is recorded.
"""

from __future__ import annotations

import asyncio
import re
import secrets
import statistics
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional, Protocol

from . import lines, prompt
from .address import Roster, egyptian_reading, mark_address, unsaid_titles
from .brief import MODES, MeetingBrief
from .delegation import Delegation, DelegationError, DelegationQueue
from .presenter import Deck, Presenter, PresenterError, camera_tile_jpeg
from .speakers import SpeakerTimeline
from .textguard import heard, script_of, speakable

STATES = ("created", "joining", "waiting_room", "in_call", "disclosing", "awaiting_consent", "live", "declined", "closing", "ended", "failed")
TERMINAL = ("ended", "failed")
SPEAKING_MODES = ("interview", "present")


class GateError(RuntimeError):
    """An action was refused because disclosure or consent is not in place."""


class SessionError(RuntimeError):
    pass


class DisclosureCut(SessionError):
    """The audio link dropped while the disclosure was being spoken: it has not been heard and is said again, from
    the start, once the audio returns."""


class AudioPath(Protocol):
    """What the session needs from the realtime pipeline. `speak` returns True when the words reached
    the room (also when a participant cut them short; `last_speak_interrupted` says so)."""

    last_speak_interrupted: bool

    async def speak(self, text: str, *, interruptible: bool = True, wait_for_floor: bool = True) -> bool: ...
    async def note(self, text: str, run: bool = False) -> None: ...
    def allow_replies(self, allowed: bool) -> None: ...
    def allow_hearing(self, allowed: bool) -> None: ...
    async def set_language(self, language: str) -> None: ...
    async def close(self) -> None: ...


class BotClient(Protocol):
    async def create_bot(self, body: dict) -> dict: ...
    async def get_bot(self, bot_id: str) -> dict: ...
    async def start_screenshare(self, bot_id: str, url: str) -> dict: ...
    async def stop_screenshare(self, bot_id: str) -> dict: ...
    async def send_chat(self, bot_id: str, text: str, pin: bool = False) -> dict: ...
    async def leave(self, bot_id: str) -> dict: ...


@dataclass
class LatencySample:
    """One user-to-Horus cycle, in milliseconds from the moment the speaker stopped."""

    turn: int
    transcript_ms: Optional[float] = None  # speech end -> final transcript
    first_token_ms: Optional[float] = None  # speech end -> first word from the fast tier
    first_audio_ms: Optional[float] = None  # speech end -> first audio out
    llm_ttfb_ms: Optional[float] = None  # request -> first token, as the model service reports it
    tts_ttfb_ms: Optional[float] = None  # text -> first audio, as the speech service reports it

    def to_dict(self) -> dict:
        return {k: (round(v, 1) if isinstance(v, float) else v) for k, v in self.__dict__.items()}


async def within(awaitable: Any, seconds: float) -> bool:
    """Wait at most `seconds` for `awaitable`. Past that it is cancelled without waiting for the
    cancellation to finish: a WebRTC peer that never connected can stall its own teardown, and the end of
    a meeting must not wait on it. True when it finished in time; its errors are swallowed, since callers
    only need it over."""
    task = asyncio.ensure_future(awaitable)
    try:
        done, _ = await asyncio.wait({task}, timeout=max(0.0, seconds))
    except asyncio.CancelledError:
        task.cancel()
        raise
    if not done:
        task.cancel()
        return False
    if not task.cancelled():
        task.exception()  # retrieved, so that a failed teardown is not reported as an unhandled error
    return True


def _iso(ts: Optional[float] = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time(), timezone.utc).isoformat(timespec="milliseconds")


@dataclass
class SessionOptions:
    delegation_timeout_s: float = 15.0
    settle_s: float = 1.0  # after the audio path connects, before the first word
    presence_wait_s: float = 20.0  # without a participant list: how long to wait for a voice before disclosing anyway
    empty_room_wait_s: float = 900.0  # with a participant list: how long to wait for the first person
    empty_room_leave_s: int = 900  # the bot leaves a call nobody else has joined after this long
    empty_room_notice_s: tuple = (300.0, 600.0)  # tell the slow tier the room is still empty, so it can decide on a no-show
    consent_ack_s: float = 6.0  # how long the engagement side may take to record a consent answer
    consent_reask_s: float = 15.0  # silence after the disclosure before asking once more
    decline_leave_s: float = 20.0  # leave on our own after a refusal if nobody else does
    waiting_room_timeout_s: int = 600
    # Where the bot's voice runs: "page", Horus's own page as the bot's camera tile, which reconnects by itself (the
    # default since 15 Dec 2026), or "recall", Recall.ai's own voice client, which hung up by itself again and again
    # in the live tests that day, and whenever the screen share was stopped.
    voice: str = "page"
    # Voice "recall" only: a still picture as the bot's camera. A picture there seemed to make that client drop the
    # voice (15 Dec 2026), so it is off. With voice "page" the page itself is the camera tile.
    camera_tile: bool = False
    audio_restarts: int = 3  # times Horus asks the bot to restore a voice that its side dropped, per meeting
    stable_link_s: float = 120.0  # a link that held this long before it dropped does not use up a reconnect
    page_return_s: float = 15.0  # voice "page": how long the page has to reconnect by itself before Horus reloads it
    page_first_s: float = 30.0  # voice "page": how long after the bot is in the call its page has to open the voice
    audio_lost_notice_s: float = 5.0  # voice "page": a drop is reported to the slow tier once it has lasted this long
    present_quiet_s: float = 12.0  # presenting: this long without a word over a slide, and the fast tier is told to go on
    deck_shown_wait_s: float = 8.0  # presenting: at most this long for the shared page to show the deck before Horus speaks to it
    # Interviewing: how long the room may stay silent before the fast tier is told to go on, by who spoke last. After
    # Horus's own words that asked nothing; after its question that nobody answers; after a participant's words that
    # got no reply. At most quiet_prompts in a row without a participant speaking; then the slow tier is told.
    interview_quiet_s: float = 8.0
    answer_wait_s: float = 25.0
    reply_wait_s: float = 15.0
    quiet_prompts: int = 2
    # After consent, when someone's gender is not known, Horus asks for a round of introductions; a presentation waits
    # for it: until everyone is known, or the room has been quiet this long after someone spoke, or intro_wait_s at most.
    intro_quiet_s: float = 8.0
    intro_wait_s: float = 45.0
    auto_disclose: bool = True
    floor_wait_s: float = 45.0
    audio_close_s: float = 20.0  # the most the end of a meeting waits for its audio path to close



def _asks(text: Optional[str]) -> bool:
    """Whether Horus's words end by asking something: a question mark in their last stretch."""
    tail = (text or "").strip()[-80:]
    return "؟" in tail or "?" in tail

class VoiceSession:
    def __init__(self, brief: MeetingBrief, *, meeting_url: str, public_url: str, bot_name: str, bot: Optional[BotClient] = None, options: Optional[SessionOptions] = None, session_id: Optional[str] = None) -> None:
        brief.validate()  # the gate that mirrors rule 21
        self.brief = brief
        self.meeting_id = brief.meeting_id
        self.meeting_url = meeting_url
        self.public_url = (public_url or "").rstrip("/")
        self.bot_name = bot_name
        self.bot = bot
        self.options = options or SessionOptions()
        self.id = session_id or "vs_" + secrets.token_hex(8)
        self.token = secrets.token_urlsafe(32)  # travels in the WebRTC offer and the realtime socket URL
        self.language = brief.language
        self.mode = brief.mode
        self.state = "created"
        self.bot_id: Optional[str] = None
        self.exit_reason: Optional[str] = None
        self.presenter = Presenter()
        self.speakers = SpeakerTimeline(bot_name=bot_name)
        self.roster = Roster(brief.participants, self.speakers)  # who is in the room, and how each is addressed
        self._intro_asked_at: Optional[float] = None
        self._turns_at_intro = 0
        self._last_user_turn_at: Optional[float] = None
        self.audio: Optional[AudioPath] = None
        self.audio_connected = False
        self.audio_ever_connected = False  # a link that never came up is reported apart from one that dropped
        self.audio_link: Optional[str] = None  # the kinds of address each side offered, for a link that fails
        self.audio_drops = 0  # times the audio link dropped after it was up
        self._disclosure_cut = False  # the audio dropped during the disclosure: the next opening apologises first
        self.audio_restarts = 0  # times Horus asked the bot to reconnect it
        self.audio_up_since: Optional[float] = None  # when the current audio link came up (session clock)
        self.last_link_s: Optional[float] = None  # how long the link that dropped last had been up
        self.realtime_connected = False
        self.disclosed_at: Optional[float] = None
        self.consent: Optional[dict] = None  # {"granted", "quote", "by", "at", "recorded"}
        self.consent_detected: Optional[dict] = None
        self.paused = False
        self.created_wall = time.time()
        self._t0 = time.monotonic()
        self.events: list[dict] = []
        self._cond = asyncio.Condition()
        self.transcript: list[dict] = []
        self.latency: list[LatencySample] = []
        self.marks: list[dict] = []
        self._replies_held: list[float] = []  # when a reply in the other language was held back
        self._line_told_at: Optional[float] = None  # when the room was last told the line is losing packets
        self._line_noticed = False
        self.covered: list[str] = []
        self.agenda_at: Optional[str] = None
        self._ack_n = 0
        self._tasks: set[asyncio.Task] = set()
        self._opening_started = False
        self._human_seen = asyncio.Event()
        self._disclose_lock = asyncio.Lock()  # the opening and the slow tier's disclose call must not both speak it
        self._consent_recorded = asyncio.Event()
        self._user_turns = 0
        self._user_turns_since_disclosure = 0
        self._fast_failures = 0
        self._closing = False
        self._status_at: Optional[str] = None
        self._provider_status = False
        self._presenting_watch: Optional[asyncio.Task] = None
        self._interview_watch: Optional[asyncio.Task] = None
        self.delegations = DelegationQueue(timeout_s=self.options.delegation_timeout_s, clock=self.clock, on_timeout=self._delegation_timed_out, on_change=self._delegation_changed)

    # ================================================================== clock, events
    def clock(self) -> float:
        return time.monotonic() - self._t0

    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def emit(self, kind: str, **data: Any) -> dict:
        event = {"seq": len(self.events) + 1, "kind": kind, "t": round(self.clock(), 3), "at": _iso(), **data}
        self.events.append(event)
        async with self._cond:
            self._cond.notify_all()
        return event

    async def events_after(self, seq: int, wait_s: float = 0.0) -> list[dict]:
        """Events with a sequence number above `seq`. Waits up to `wait_s` for the first one."""
        seq = max(0, int(seq))
        if len(self.events) <= seq and wait_s > 0 and self.state not in TERMINAL:
            async with self._cond:
                try:
                    await asyncio.wait_for(self._cond.wait_for(lambda: len(self.events) > seq), timeout=wait_s)
                except asyncio.TimeoutError:
                    pass
        return self.events[seq:]

    async def _set_state(self, state: str, detail: Optional[str] = None, **extra: Any) -> None:
        if state == self.state or self.state in TERMINAL:
            return
        self.state = state
        await self.emit("status", state=state, detail=detail, **extra)

    async def notice(self, code: str, message: str, level: str = "warning", **extra: Any) -> None:
        await self.emit("notice", code=code, level=level, message=message, **extra)

    # ================================================================== joining
    def create_body(self) -> dict:
        from .recall import create_bot_body

        chat_text = self.brief.disclosure_chat or lines.line("disclosure_chat", self.language)
        return create_bot_body(
            meeting_url=self.meeting_url,
            bot_name=self.bot_name,
            public_url=self.public_url,
            session_token=self.token,
            session_id=self.id,
            camera_jpeg=self._camera_picture(),
            chat_text=chat_text,
            waiting_room_timeout_s=self.options.waiting_room_timeout_s,
            noone_joined_timeout_s=self.options.empty_room_leave_s,
            voice=self.options.voice,
            camera_url=self.presenter.camera_url(self.public_url) if self.options.voice == "page" else None,
        )

    def _camera_picture(self) -> Optional[bytes]:
        if not self.options.camera_tile or self.options.voice == "page":
            return None
        try:
            return camera_tile_jpeg()
        except Exception:  # the meeting goes ahead with the bot's name in place of the picture
            return None

    async def join(self) -> dict:
        """Send the bot. The session token is in place before the request, because the bot provider can
        open the audio connection before the request returns."""
        if self.bot is None:
            raise SessionError("no meeting-bot client is configured")
        if self.state != "created":
            return self.status()
        await self._set_state("joining")
        try:
            created = await self.bot.create_bot(self.create_body())
        except Exception as exc:
            await self._set_state("failed", detail=str(exc))
            self.exit_reason = "bot_not_created"
            raise
        self.bot_id = str(created.get("id") or "") or None
        await self.emit("bot", bot_id=self.bot_id, provider="recall", voice=self.options.voice)
        return self.status()

    async def on_bot_status(self, state: Optional[str], code: str, sub_code: Optional[str] = None, meaning: Optional[str] = None, updated_at: Optional[str] = None) -> None:
        """A lifecycle change reported by the bot provider (webhook, or the slow fallback poll)."""
        if self.state in TERMINAL:
            return
        if updated_at and self._status_at and updated_at < self._status_at:
            return  # an older event delivered late
        if updated_at:
            self._status_at = updated_at
        self._provider_status = True
        if state == "waiting_room" and self.disclosed_at is None and self.state in ("created", "joining", "in_call"):
            # The audio connection can open before a host admits the bot; the provider knows better.
            await self._set_state("waiting_room", detail="waiting to be admitted")
        elif state == "joining" and self.state == "created":
            await self._set_state("joining")
        elif state == "in_call" and self.state in ("created", "joining", "waiting_room"):
            await self._set_state("in_call", detail=code)
            self._maybe_open()
        elif state in ("ended", "failed"):
            from .recall import EXIT_REASON

            self.exit_reason = self.exit_reason or EXIT_REASON.get(sub_code or "") or sub_code or code
            await self._finish("failed" if state == "failed" and self.state in ("created", "joining", "waiting_room") else "ended", detail=meaning or sub_code or code)

    # ================================================================== the audio path
    async def attach_audio(self, audio: AudioPath) -> None:
        """Connect the audio path. After a reconnect the gates are restored from where the meeting stands."""
        previous, self.audio = self.audio, audio
        disclosed = self.disclosed_at is not None
        refused = bool(self.consent and self.consent.get("recorded") and not self.consent.get("granted"))
        audio.allow_hearing(disclosed and not refused)
        audio.allow_replies(disclosed and not refused and not self.paused and (self.state == "awaiting_consent" or (self.state == "live" and self.mode in SPEAKING_MODES)))
        if previous is not None and previous is not audio:
            try:
                await previous.close()
            except Exception:
                pass

    async def on_audio_connected(self) -> None:
        returning = self.audio_drops > 0 and not self.audio_connected
        if not self.audio_connected:
            self.audio_up_since = self.clock()
        self.audio_connected = True
        self.audio_ever_connected = True
        await self.emit("audio", connected=True)
        if self.state in ("created", "joining"):
            # Without a status from the provider, an open audio connection is the sign that the bot is in.
            await self._set_state("in_call", detail="audio connected")
        self._maybe_open()
        if returning:
            self._spawn(self._after_return())

    async def _after_return(self) -> None:
        """The audio is back after a drop. Words said in the gap were lost on both sides: Horus says so at once
        rather than leave the room in silence, as the fifth live test did until the founder asked whether Horus
        could hear them (15 Dec 2026). A disclosure that was cut is said again by the opening instead."""
        await asyncio.sleep(self.options.settle_s)
        if self.audio is None or not self.audio_connected or self._closing or self.state in TERMINAL or self.paused or self.disclosed_at is None:
            return
        if self.state == "awaiting_consent":
            text = lines.line("audio_back_short", self.language) + " " + lines.line("consent_reask", self.language)
        elif self.state == "live" and self.mode in SPEAKING_MODES:
            text = lines.line("audio_back", self.language)
        else:
            return
        audio = self.audio
        deck = self.presenter.deck
        presenting = self.state == "live" and self.mode == "present" and deck is not None and self.presenter.sharing
        try:
            await audio.note(prompt.note_audio_back((self.presenter.slide, deck.count) if presenting and deck is not None else None), run=False)
            await audio.speak(text, interruptible=True, wait_for_floor=True)
            if presenting and self.audio is audio and self.audio_connected and self.state == "live":
                await self._narrate_current(first=False)  # pick the slide on screen up again
        except Exception as exc:  # a second drop at that moment: its own reconnect speaks again
            await self.notice("audio_back_unspoken", f"The audio came back but Horus could not say so: {exc}", level="warning")

    async def on_audio_disconnected(self, reason: Optional[str] = None) -> None:
        was = self.audio_connected
        self.audio_connected = False
        if self.state in TERMINAL or self._closing:
            return
        if was:
            self.audio_drops += 1
            if self.audio_up_since is not None:
                self.last_link_s = round(self.clock() - self.audio_up_since, 2)
            await self.emit("audio", connected=False, reason=reason, up_s=self.last_link_s)
            if self.options.voice == "page":
                # The page reconnects by itself within a second or two; only a drop that lasts is worth the slow tier's attention.
                self._spawn(self._report_if_still_down(self.audio_drops))
            else:
                await self.notice("audio_lost", "The audio connection to the meeting dropped. Horus cannot hear or speak until it returns. If it does not return within a minute, post an apology in the chat and leave.", level="error")

    async def _report_if_still_down(self, drops: int) -> None:
        await asyncio.sleep(self.options.audio_lost_notice_s)
        if self.audio_connected or self.audio_drops != drops or self.state in TERMINAL or self._closing:
            return
        await self.notice("audio_lost", f"The voice link to the meeting dropped {self.options.audio_lost_notice_s:.0f} s ago and has not come back yet. Horus cannot hear or speak until it returns; its page in the meeting bot keeps reconnecting by itself. If it does not return within a minute, post an apology in the chat and leave.", level="error")

    async def on_audio_error(self, message: str, fatal: bool = False) -> None:
        await self.notice("audio_error", message, level="error" if fatal else "warning", fatal=fatal)
        if fatal and self.state not in TERMINAL and not self._closing:
            await self._post_chat(lines_chat_technical(self.language))

    def _maybe_open(self) -> None:
        if self._opening_started or not self.options.auto_disclose:
            return
        if self.audio is None or not self.audio_connected or self.state not in ("in_call", "waiting_room"):
            return
        self._opening_started = True
        self._spawn(self._opening())

    async def _opening(self) -> None:
        """Speak the disclosure once Horus is in the call and somebody is there to hear it."""
        try:
            await asyncio.sleep(self.options.settle_s)
            waited = 0.0
            step = 0.25
            told: set = set()
            while self.disclosed_at is None and self.state in ("in_call", "waiting_room") and not self._closing:
                if self.state == "in_call" and self.audio_connected:
                    if not self._human_seen.is_set() and self.speakers.humans():
                        self._human_seen.set()
                    limit = self.options.empty_room_wait_s if self.realtime_connected else self.options.presence_wait_s
                    if self._human_seen.is_set() or waited >= limit:
                        if self._disclosure_cut:  # part of it was heard before the audio dropped
                            await self.audio.speak(lines.line("audio_back_restart", self.language), interruptible=False, wait_for_floor=True)
                        await self.disclose()
                        return
                    for at in self.options.empty_room_notice_s if self.realtime_connected else ():
                        if waited >= at and at not in told:
                            told.add(at)
                            await self.notice("empty_room", f"Nobody else has joined the call after {round(waited / 60)} minutes in it; the disclosure waits for the first person. If nobody has arrived 15 minutes after the planned start, leave with exit_reason no_show.", level="warning")
                    waited += step
                await asyncio.sleep(step)
        except asyncio.CancelledError:
            raise
        except DisclosureCut as exc:  # opened again by the next audio connection
            self._opening_started = False
            self._disclosure_cut = True
            await self.notice("disclosure_cut", f"The audio dropped while the disclosure was being spoken, so nobody has heard it in full. Horus says it again from the start when the audio returns ({exc}).", level="warning")
            self._maybe_open()  # in case the audio is already back
        except Exception as exc:  # the opening must never take the session down silently
            self._opening_started = False
            await self.notice("opening_failed", f"The disclosure could not be spoken: {exc}. Call disclose to try again.", level="error")

    def human_present(self) -> None:
        self._human_seen.set()

    # ================================================================== disclosure and consent
    async def disclose(self, script: Optional[str] = None) -> dict:
        """Speak the disclosure, word for word, without letting it be interrupted. Spoken once: a second
        caller waits for the first and is told it has been said."""
        async with self._disclose_lock:
            return await self._disclose(script)

    async def _disclose(self, script: Optional[str]) -> dict:
        if self.disclosed_at is not None:
            return {"already": True, "disclosed_at": self.disclosed_at}
        if self.audio is None or not self.audio_connected:
            raise SessionError("the audio path is not connected yet; the disclosure is spoken as soon as Horus is in the meeting")
        if self.state != "in_call":
            raise SessionError(f"cannot disclose while {self.state}")
        text = speakable(script or self._disclosure_script())
        await self._set_state("disclosing")
        drops = self.audio_drops
        spoken = await self.audio.speak(text, interruptible=False, wait_for_floor=False)
        if self.audio_drops != drops or not self.audio_connected:
            # Part of it reached the room at most (the fourth live test lost the link 3 s in, 15 Dec 2026).
            await self._set_state("in_call", detail="the audio dropped during the disclosure")
            raise DisclosureCut("the audio dropped during the disclosure; it is spoken again from the start when the audio returns")
        if not spoken:
            await self._set_state("in_call", detail="disclosure not spoken")
            raise SessionError("the disclosure could not be spoken")
        self.disclosed_at = self.clock()
        self._user_turns_since_disclosure = 0
        await self.emit("disclosed", text=text, script_id=self.brief.disclosure_script_id)
        await self.audio.note(prompt.note_consent_phase(), run=False)
        await self._tell_people()
        self.audio.allow_hearing(True)  # Horus transcribes nothing before it has said what it is
        self.audio.allow_replies(True)
        await self._set_state("awaiting_consent")
        self._spawn(self._consent_watchdog())
        return {"already": False, "disclosed_at": self.disclosed_at}

    async def _consent_watchdog(self) -> None:
        await asyncio.sleep(self.options.consent_reask_s)
        if self.state == "awaiting_consent" and self._user_turns_since_disclosure == 0 and self.audio is not None:
            again = lines.line("consent_reask_meeting", self.language) if self.brief.group else self.line_for_person("consent_reask")
            await self.audio.speak(again, interruptible=True, wait_for_floor=True)
            await asyncio.sleep(self.options.consent_reask_s * 2)
            if self.state == "awaiting_consent" and self._user_turns_since_disclosure == 0:
                await self.notice("consent_unanswered", "Nobody has answered the consent question. Decide whether to wait, ask in the chat, or leave.")

    async def detect_consent(self, granted: bool, quote: str) -> dict:
        """The fast tier heard an answer to the consent question. It is recorded only when the
        engagement side confirms it has written it to state (`record_consent`)."""
        if self.state != "awaiting_consent":
            return {"accepted": False, "reason": "consent is not being asked right now"}
        if self._user_turns_since_disclosure == 0:
            return {"accepted": False, "reason": "nobody has answered yet; ask once more, plainly"}
        self.consent_detected = {"granted": bool(granted), "quote": heard(quote or ""), "by": self._last_speaker_id(), "by_name": self._last_speaker_name(), "t": round(self.clock(), 3)}
        await self.emit("consent_detected", **self.consent_detected)
        self._spawn(self._consent_ack_watchdog())
        return {"accepted": True}

    async def _consent_ack_watchdog(self) -> None:
        """The answer was heard but the engagement side has not recorded it: say so instead of going quiet."""
        if await self.wait_consent_recorded(self.options.consent_ack_s):
            return
        if self.state != "awaiting_consent":
            return
        await self.notice("consent_not_recorded", "A consent answer was heard but has not been recorded in the engagement state. Record it with the consent tool; Horus will not start the interview until then.", level="error")
        if self.audio is not None:
            await self.audio.speak(lines.line("technical_hold", self.language), interruptible=True, wait_for_floor=False)

    async def wait_consent_recorded(self, timeout_s: float) -> bool:
        try:
            await asyncio.wait_for(self._consent_recorded.wait(), timeout=timeout_s)
            return True
        except asyncio.TimeoutError:
            return False

    async def record_consent(self, granted: bool, given_by: Optional[str] = None, quote: Optional[str] = None, announce: bool = True) -> dict:
        """Consent as written to the engagement state. Only this opens interviewing and presenting."""
        if self.disclosed_at is None:
            raise GateError("consent cannot be recorded before the disclosure has been spoken")
        if self.consent and self.consent.get("recorded") and self.consent.get("granted") == bool(granted):
            return self.consent
        detected = self.consent_detected or {}
        self.consent = {"granted": bool(granted), "quote": quote or detected.get("quote"), "by": given_by or detected.get("by"), "t": round(self.clock(), 3), "at": _iso(), "recorded": True}
        self._consent_recorded.set()
        await self.emit("consent", **self.consent)
        if granted:
            await self._set_state("live", detail=f"mode {self.mode}")
            if self._interview_watch is None or self._interview_watch.done():
                self._interview_watch = self._spawn(self._watch_interview())
            if self.audio is not None and announce:
                await self._enter_mode(self.mode, after_consent=True)
        else:
            await self._set_state("declined")
            if self.audio is not None:
                self.audio.allow_replies(False)
                await self.audio.speak(self.line_for_person("consent_declined"), interruptible=False, wait_for_floor=True)
                self.audio.allow_hearing(False)  # consent refused: nothing more is transcribed
            self._spawn(self._leave_after_decline())
        return self.consent

    async def _leave_after_decline(self) -> None:
        await asyncio.sleep(self.options.decline_leave_s)
        if self.state == "declined":
            await self.leave(None, reason="consent_declined")

    def consent_granted(self) -> bool:
        return bool(self.consent and self.consent.get("recorded") and self.consent.get("granted"))

    def _require_disclosed(self, what: str) -> None:
        if self.disclosed_at is None:
            raise GateError(f"{what} is not possible before the disclosure has been spoken")

    def _require_consent(self, what: str) -> None:
        self._require_disclosed(what)
        if not self.consent_granted():
            raise GateError(f"{what} is not possible before consent is recorded (integrity rule 22)")

    # ================================================================== modes
    async def _enter_mode(self, mode: str, after_consent: bool = False) -> None:
        assert self.audio is not None
        if mode == "listen":
            self.audio.allow_replies(False)
            await self.audio.note(prompt.note_mode("listen", "Stay silent."), run=False)
            if after_consent:
                await self.audio.speak(lines.line("listen_only_notice", self.language), interruptible=True, wait_for_floor=True)
            return
        self.audio.allow_replies(not self.paused)
        if mode == "interview":
            ask = await self._ask_introductions() if after_consent else None
            if ask:
                step = f"Thank them in a few words if you have not yet. Then, before the first planned question, ask for a short introduction in these words: «{ask}» {prompt.INTRODUCTIONS_STEP} Then ask the first planned question."
            else:
                step = "Thank them in a few words if you have not yet, then ask the first planned question." if after_consent else "Carry on with the planned questions."
            note = prompt.note_consent_recorded("interview", step) if after_consent else prompt.note_mode("interview", step)
            await self.audio.note(note, run=after_consent and not self.paused)
        else:  # present
            if self.presenter.deck is not None and self.presenter.sharing:
                await self.audio.note(prompt.note_consent_recorded("present") if after_consent else prompt.note_mode("present"), run=False)
                await self._narrate_current(first=True)
            else:
                # The share announces itself (present_start); in the eighth live test the fast tier, told to say the
                # presentation was coming, announced it as well, and the room heard it twice (15 Dec 2026).
                ask = await self._ask_introductions() if after_consent else None
                if ask:
                    detail = f"Thank them in a few words, then ask for a short introduction in these words: «{ask}» {prompt.INTRODUCTIONS_STEP} Say nothing about the screen or the presentation: backstage shares the screen and announces it after the introductions."
                else:
                    detail = "Thank them in a few words. Say nothing about the screen or the presentation yet: backstage shares the screen and announces it." if after_consent else "The slide will follow."
                note = prompt.note_consent_recorded("present", detail) if after_consent else prompt.note_mode("present", detail)
                await self.audio.note(note, run=after_consent and not self.paused)

    async def set_mode(self, mode: str) -> dict:
        if mode not in MODES:
            raise SessionError(f"mode must be one of {', '.join(MODES)}")
        if mode in SPEAKING_MODES:
            self._require_consent(f"switching to {mode} mode")
        else:
            self._require_disclosed("switching mode")
        previous, self.mode = self.mode, mode
        await self.emit("mode", mode=mode, previous=previous)
        if self.audio is not None and self.state == "live":
            await self._enter_mode(mode)
        return {"mode": self.mode, "previous": previous}

    async def set_language(self, language: str) -> dict:
        """The room has switched language: the voice, the recognition and the fast tier follow."""
        key = lines.lang_key(language)
        if language not in ("ar", "en") and str(language).lower()[:2] not in ("ar", "en"):
            raise SessionError("language must be ar or en")
        previous = self.language
        if key != previous:
            self.language = key
            if self.audio is not None:
                await self.audio.set_language(key)
                await self.audio.note(prompt.note_language(key), run=False)
            await self.emit("language", language=key, previous=previous)
        return {"language": self.language, "previous": previous}

    async def pause(self, paused: bool) -> dict:
        """The Supervisor's pause and resume: Horus stops replying but keeps listening and recording."""
        self.paused = paused
        if self.audio is not None:
            self.audio.allow_replies(not paused and self.mode in SPEAKING_MODES and self.consent_granted())
        await self.emit("paused", paused=paused)
        return {"paused": paused}

    # ================================================================== what the slow tier says and briefs
    async def say(self, text: str, interruptible: bool = True) -> dict:
        self._require_disclosed("speaking")
        if self.audio is None:
            raise SessionError("the audio path is not connected")
        clean = speakable(text)
        if not clean:
            raise SessionError("nothing to say")
        spoken = await self.audio.speak(clean, interruptible=interruptible, wait_for_floor=True)
        return {"spoken": spoken, "text": clean}

    async def brief_fast_tier(self, note: Optional[str] = None, facts: Optional[list] = None, respond: bool = False, people: Optional[list] = None) -> dict:
        """Guidance and new facts for the fast tier. Never spoken; it shapes what is said next. `people`: how to
        address people, from the Horus team ({"name" or a stakeholder id, "gender", "address", "title"})."""
        if self.audio is None:
            raise SessionError("the audio path is not connected")
        noted = 0
        for item in people or []:
            if not isinstance(item, dict):
                continue
            e, person = self.roster.update(item.get("name") or item.get("id"), item.get("gender"), item.get("address") or item.get("form"), item.get("title"), basis="backstage")
            if e is not None:
                noted += 1
                await self.emit("addressee", **e.to_dict(), by="backstage")
            elif person is not None:
                noted += 1
        if noted:
            await self._tell_people()
        added = []
        for fact in facts or []:
            fid = str(fact.get("id") or f"F{len(self.brief.facts) + len(added) + 1}")
            text = str(fact.get("text") or "").strip()
            if text:
                added.append(fid)
                await self.audio.note(prompt.note_fact(fid, text), run=False)
        if note and note.strip():
            await self.audio.note(prompt.note_guidance(note.strip()), run=bool(respond) and self._may_reply())
        await self.emit("briefed", note=note, facts=added, people=noted)
        return {"facts_added": added, "note": bool(note), "people": noted}

    def _may_reply(self) -> bool:
        return self.state == "live" and self.mode in SPEAKING_MODES and not self.paused

    # ================================================================== hand-overs
    async def hand_over(self, question: str, reason: str = "other", spoke_ack: bool = True) -> dict:
        """Called by the fast tier's tool. Returns what the model is told."""
        d, created = await self.delegations.create(heard(question), reason, asked_by=self._last_speaker_name())
        if created and not spoke_ack and self.audio is not None:
            self._spawn(self.speak_ack())  # the fast tier said nothing: the room still hears that Horus is checking
        return {"status": "handed over" if created else "already handed over", "id": d.id, "next": "Carry on. The answer is spoken for you when it is ready."}

    async def speak_ack(self) -> None:
        if self.audio is None:
            return
        self._ack_n += 1
        await self.audio.speak(lines.pick("ack", self.language, self._ack_n - 1), interruptible=True, wait_for_floor=False)

    async def _delegation_changed(self, d: Delegation) -> None:
        await self.emit("delegation", **d.to_dict())

    async def _delegation_timed_out(self, d: Delegation) -> None:
        if self.audio is None or self.state in TERMINAL:
            return
        spoken = await self.audio.speak(lines.line("handover_timeout", self.language), interruptible=True, wait_for_floor=True)
        if spoken:
            await self.delegations.mark_deferred(d.id)
            await self.audio.note(prompt.note_delegation_state(d.id, "no answer yet; the room has been told it will follow. Do not answer it yourself."), run=False)

    async def answer(self, delegation_id: str, text: str) -> dict:
        """The slow tier's answer, spoken word for word at the next natural pause."""
        clean = speakable(text)
        if not clean:
            raise DelegationError("an answer needs the words to speak")
        d = await self.delegations.answer(delegation_id, clean)
        if self.audio is None:
            raise SessionError("the audio path is not connected")
        to_speak = f"{lines.line('late_answer_bridge', self.language)} {clean}" if d.late else clean
        spoken = await self.audio.speak(to_speak, interruptible=True, wait_for_floor=True)
        if spoken:
            await self.delegations.mark_spoken(d.id)
            if getattr(self.audio, "last_speak_interrupted", False):
                # The room cut the answer short: the fast tier keeps the whole of it for when it is asked again.
                await self.audio.note(prompt.note_delegation_state(d.id, f"the answer was interrupted while being spoken. The full answer, which you may now state: {clean}"), run=False)
        else:
            await self.notice("answer_not_spoken", f"The answer to {d.id} could not be spoken. Say it again with the say tool when the room is free.")
        return {"id": d.id, "status": d.status, "late": d.late, "spoken": spoken}

    # ================================================================== presenting
    async def load_deck(self, html: str, notes: Any = None, title: Optional[str] = None) -> dict:
        deck = Deck.build(html, notes, title)
        state = self.presenter.load(deck)
        await self.emit("deck", count=deck.count, title=title, notes=len(deck.notes))
        return state

    async def present_start(self, slide: int = 1) -> dict:
        self._require_consent("presenting")
        if self.presenter.deck is None:
            raise PresenterError("no deck is loaded for this meeting; load the deck first")
        if not self.bot_id or self.bot is None:
            raise SessionError("the meeting bot is not in the call")
        await self._introductions_settled()
        self.presenter.goto(slide)
        if self.audio is not None:
            # Said before the share starts, not over it: the bot then fetches the deck through this machine's upload,
            # the largest of a meeting (about 400 KB), which also carries the voice, and in the tenth live test Horus's
            # words broke up over it (15 Dec 2026).
            self.audio.allow_replies(not self.paused)
            await self.audio.speak(lines.line("present_start", self.language), interruptible=True, wait_for_floor=True)
        if not self.presenter.screen_up:
            await self.bot.start_screenshare(self.bot_id, self.presenter.screen_url(self.public_url))
            self.presenter.screen_up = True
        self.presenter.show(True)  # after a closing card, the deck comes back on the same share
        if self._presenting_watch is None or self._presenting_watch.done():
            self._presenting_watch = self._spawn(self._watch_presenting())
        if self.mode != "present":
            previous, self.mode = self.mode, "present"
            await self.emit("mode", mode="present", previous=previous)
        await self.emit("slide", n=self.presenter.slide, count=self.presenter.deck.count, by="backstage", sharing=True)
        if self.audio is not None:
            await self._deck_on_screen()
            await self._narrate_current(first=True)
        return self.presenter.state()

    async def _deck_on_screen(self) -> None:
        """Wait, at most deck_shown_wait_s, until the shared page reports the deck on its screen: Horus then speaks to a
        page the room can see, and not over the deck's download."""
        began = time.monotonic()
        shown = await self.presenter.wait_shown(self.options.deck_shown_wait_s)
        await self.emit("deck_shown", shown=shown, after_s=round(time.monotonic() - began, 1))

    async def present_stop(self) -> dict:
        """End the presentation. The room is told, the shared screen turns to the closing card, and the voice turns
        from narrating to the discussion. The screen share itself stays up until Horus leaves: stopping it cut the
        voice in the seventh live test (15 Dec 2026)."""
        live = self.audio is not None and self.state == "live" and not self._closing
        if self.presenter.sharing and live:
            await self.audio.speak(lines.line("present_stop", self.language), interruptible=True, wait_for_floor=True)
        self.presenter.show(False)
        await self.emit("slide", n=self.presenter.slide, count=self.presenter.deck.count if self.presenter.deck else 0, by="backstage", sharing=False, screen=self.presenter.state()["screen"])
        if self.mode == "present" and live:
            await self.set_mode("interview")
        return self.presenter.state()

    async def _watch_presenting(self) -> None:
        """While presenting, the room is never left in silence over a slide. In the seventh live test the fast tier
        finished slide 2 and wrote nothing more: 26 s of silence until the founder asked where Horus had gone (15 Dec
        2026). After present_quiet_s without a word, the fast tier is told to go on, once per slide and quiet spell;
        never while a hand-over waits for its answer."""
        nudged: Optional[tuple] = None
        while self.state not in TERMINAL and not self._closing and self.presenter.sharing:
            await asyncio.sleep(1.0)
            audio = self.audio
            quiet_for = getattr(audio, "quiet_for", None)
            if audio is None or not callable(quiet_for) or not self.audio_connected or self.paused or self.state != "live" or self.mode != "present" or not self.presenter.sharing:
                continue
            quiet = quiet_for()
            deck = self.presenter.deck
            if deck is None or quiet is None or quiet < self.options.present_quiet_s or self.delegations.open():
                continue
            spell = (self.presenter.slide, round(time.monotonic() - quiet))
            if nudged is not None and nudged[0] == spell[0] and abs(nudged[1] - spell[1]) <= 1:
                continue
            nudged = spell
            await self.emit("present_quiet", n=self.presenter.slide, count=deck.count, quiet_s=round(quiet, 1))
            await audio.note(prompt.note_present_quiet(self.presenter.slide, deck.count, quiet), run=self._may_reply())

    async def _watch_interview(self) -> None:
        """Outside presenting the room is never left in silence either. In the eighth live test the fast tier thanked
        the founder for an answer and wrote nothing more: 2 min 24 s of silence until the founder asked whether Horus
        needed anything else (15 Dec 2026). The wait depends on who spoke last: after Horus's own words that asked
        nothing, interview_quiet_s, and it is told to go on; after its question that nobody answers, answer_wait_s,
        and it asks again more plainly; after a participant's words that got no reply, reply_wait_s. Once for each
        last turn, at most quiet_prompts in a row without a participant speaking, after which the slow tier is told;
        never while presenting, in listen mode, while a hand-over waits for its answer, or once the agenda has reached
        close (the slow tier is closing the meeting, and the voice was told to ask nothing new)."""
        nudged: Optional[int] = None
        streak = 0
        heard_from = 0  # participant turns seen so far
        while self.state not in TERMINAL and not self._closing:
            await asyncio.sleep(1.0)
            participants = sum(1 for turn in self.transcript if not turn.get("is_bot"))
            if participants != heard_from:
                heard_from, streak = participants, 0
            audio = self.audio
            quiet_for = getattr(audio, "quiet_for", None)
            if audio is None or not callable(quiet_for) or not self.audio_connected or self.paused or self.state != "live":
                continue
            if self.mode != "interview" or self.presenter.sharing or not self.transcript or self.delegations.open():
                continue
            if str(self.agenda_at or "").lower() == "close":
                continue
            quiet = quiet_for()
            key = len(self.transcript)
            if quiet is None or nudged == key or streak > self.options.quiet_prompts:
                continue
            last = self.transcript[-1]
            after = ("question" if _asks(last.get("text")) else "statement") if last.get("is_bot") else "participant"
            wait = {"statement": self.options.interview_quiet_s, "question": self.options.answer_wait_s, "participant": self.options.reply_wait_s}[after]
            if quiet < wait:
                continue
            nudged = key
            streak += 1
            if streak > self.options.quiet_prompts:
                await self.notice("room_silent", f"Nobody in the meeting has spoken for {quiet:.0f} s, and Horus has prompted {self.options.quiet_prompts} times. Check that they can hear Horus (the meeting chat works too), or close the meeting.")
                continue
            await self.emit("interview_quiet", after=after, quiet_s=round(quiet, 1), prompt=streak)
            await audio.note(prompt.note_interview_quiet(after, quiet), run=self._may_reply())

    async def goto_slide(self, to: Any, by: str = "backstage", narrate: bool = True) -> dict:
        """Change the slide. From backstage the fast tier is told and narrates; from the fast tier's own
        tool the narration brief is returned to it as the tool result."""
        self._require_consent("changing slide")
        if by == "fast" and self.audio_ever_connected and not self.audio_connected:
            raise GateError("the voice is down: the slide stays where it is until the voice returns")
        before = self.presenter.slide
        n = self.presenter.goto(to)
        deck = self.presenter.deck
        assert deck is not None
        if n != before:
            await self.emit("slide", n=n, count=deck.count, by=by, sharing=self.presenter.sharing)
        result = {"slide": n, "count": deck.count, "moved": n != before, "notes": self.presenter.notes_for(n), "last": n == deck.count}
        if by == "backstage" and narrate and self.audio is not None and n != before:
            await self._narrate_current(first=False)
        return result

    async def _narrate_current(self, first: bool) -> None:
        deck = self.presenter.deck
        if deck is None or self.audio is None:
            return
        await self.audio.note(prompt.note_slide(self.presenter.slide, deck.count, self.presenter.notes_for(), first=first), run=self._may_reply())

    # ================================================================== the fast tier's other tools
    async def move_agenda(self, to: str, covered: Optional[str] = None, note: Optional[str] = None) -> dict:
        if covered and covered not in self.covered:
            self.covered.append(covered)
        self.agenda_at = to
        await self.emit("agenda", to=to, covered=covered, note=note, covered_all=list(self.covered))
        if str(to).lower() == "close":
            return {"status": "noted", "next": "Backstage now closes the meeting with the closing line, which thanks them and says goodbye. Do not thank them or say goodbye yourself; until then answer briefly and ask nothing new."}
        return {"status": "noted"}

    async def mark(self, label: str, note: Optional[str] = None, by: str = "fast") -> dict:
        if not self.consent_granted():
            # Nothing is on the record before consent. The sixth live test's fast tier marked the consent answer as a
            # decision instead of recording it, then thanked the founder as if it had (15 Dec 2026).
            return {"status": "not marked", "reason": "Nothing goes on the record before consent is recorded. If the participant has just answered the consent question, call record_consent now with their words."}
        entry = {"label": label, "note": note, "t": round(self.clock(), 2), "by": by}
        self.marks.append(entry)
        await self.emit("mark", **entry)
        return {"status": "marked", "label": label}

    # ================================================================== what the pipeline reports
    async def on_user_speech_started(self) -> None:
        self._human_seen.set()

    def other_language(self, text: Optional[str]) -> Optional[str]:
        """The language a participant's words were in ("en" or "ar") when it is not the meeting's and no switch has
        been marked for the record; otherwise None. Speaker labels are left out: a Latin name is not English."""
        if not text or any(m.get("label") == "language_switch" for m in self.marks):
            return None
        spoken = script_of(_LABEL.sub(" ", text))
        return spoken if spoken and spoken != self.language else None

    def speaker_label(self, window_s: float = 4.0) -> Optional[str]:
        """The name of whoever is speaking now, when several people are in the room and it can be told.
        The pipeline puts it in front of what the fast tier reads, as "[Name] words"."""
        if len(self.speakers.humans()) < 2:
            return None
        now = time.time()
        who = self.speakers.attribute(now - window_s, now, slack=0.2)
        return who.name if who and who.name else None

    async def on_user_turn(self, text: str, started: Optional[float] = None, ended: Optional[float] = None) -> dict:
        clean = heard(text)
        if not clean:
            return {}
        self._human_seen.set()
        self._user_turns += 1
        self._last_user_turn_at = self.clock()
        self.roster.heard_someone()
        if self.disclosed_at is not None:
            self._user_turns_since_disclosure += 1
        end = ended if ended is not None else self.clock()
        start = started if started is not None else end
        labels = _LABEL.findall(clean)
        who = self.speakers.attribute(start + self.created_wall, end + self.created_wall)
        name = who.name if who and who.name else None
        if labels and len(set(labels)) == 1:
            # One speaker for the whole turn: the name goes in the speaker field, not in the words.
            name = name or labels[0]
            clean = _LABEL.sub("", clean).strip()
        entry = {"i": len(self.transcript), "speaker": name or "Participant", "speaker_id": (who.id if who else "participant"), "is_bot": False, "text": clean, "start": round(start, 2), "end": round(end, 2)}
        self.transcript.append(entry)
        await self.emit("turn", **entry)
        return entry

    async def on_bot_turn(self, text: str, interrupted: bool = False, started: Optional[float] = None, ended: Optional[float] = None) -> dict:
        clean = (text or "").strip()
        if not clean:
            return {}
        end = ended if ended is not None else self.clock()
        entry = {"i": len(self.transcript), "speaker": "Horus", "speaker_id": "horus", "is_bot": True, "text": clean, "start": round(started if started is not None else end, 2), "end": round(end, 2), "interrupted": bool(interrupted)}
        if self.audio_ever_connected and not self.audio_connected:
            # The link dropped under these words: the room heard part of them at most (the sixth live test, 15 Dec 2026).
            entry["interrupted"] = True
            entry["audio_dropped"] = True
        self.transcript.append(entry)
        await self.emit("turn", **entry)
        return entry

    async def on_latency(self, sample: LatencySample) -> None:
        self.latency.append(sample)
        await self.emit("latency", **sample.to_dict())

    async def on_fast_tier_failure(self, kind: str, last_user_text: Optional[str] = None) -> None:
        """The fast tier produced nothing usable (error, refusal, empty reply). The room is never left
        in silence: Horus says it is checking, and the turn goes to the slow tier."""
        self._fast_failures += 1
        if self._fast_failures == 1 or self._fast_failures % 5 == 0:
            await self.notice("fast_tier_failed", f"The fast spoken tier failed ({kind}); turns are being handed to you until it recovers. Failures so far: {self._fast_failures}.", level="error")
        if self.audio is None or not self._may_reply() and self.state != "awaiting_consent":
            return
        if last_user_text:
            await self.speak_ack()
            await self.delegations.create(f"(The fast tier could not reply.) Reply to what was just said: {heard(last_user_text)}", "other", asked_by=self._last_speaker_name())
        else:
            await self.audio.speak(lines.line("technical_hold", self.language), interruptible=True, wait_for_floor=False)

    def on_fast_tier_ok(self) -> None:
        self._fast_failures = 0

    # ================================================================== participants (bot provider's realtime channel)
    async def on_participant(self, kind: str, participant_id: Optional[str], name: Optional[str], is_host: bool = False, text: Optional[str] = None, at_wall: Optional[float] = None) -> None:
        if not participant_id:
            return
        at = at_wall if at_wall is not None else time.time()
        if kind == "join":
            p = self.speakers.join(participant_id, name, is_host)
            if not p.is_bot:
                self._human_seen.set()
                e = self.roster.join(participant_id, name)
                await self.emit("participant", change="join", id=participant_id, name=name, is_host=is_host)
                await self.emit("addressee", **e.to_dict(), by="join")
                if self.disclosed_at is not None:
                    await self._tell_people()
                if self.disclosed_at is not None and self.state in ("awaiting_consent", "live"):
                    welcome = lines.for_person("late_joiner", self.language, bool(e.gender))
                    if lines.lang_key(self.language) == "ar":
                        welcome = mark_address(welcome, e.gender)  # spoken to them, not to whoever spoke last
                    await self.notice("late_joiner", f"{name or 'A participant'} joined after the disclosure was spoken. At the next pause, say this with the say tool, exactly as written: \"{welcome}\" An objection from them is a refusal: record it with consent granted false.", level="info")
        elif kind == "leave":
            self.speakers.leave(participant_id, at)
            p = self.speakers.participants.get(participant_id)
            if p and not p.is_bot:
                await self.emit("participant", change="leave", id=participant_id, name=p.name)
                if self.disclosed_at is not None and self.state == "live":
                    await self._tell_people()
        elif kind in ("speech_on", "speech_off"):
            self.speakers.speech(participant_id, kind == "speech_on", at, name)
            p = self.speakers.participants.get(participant_id)
            if p and not p.is_bot and kind == "speech_on":
                self._human_seen.set()
        elif kind == "chat_message" and text:
            p = self.speakers.participants.get(participant_id)
            if not (p and p.is_bot):
                await self.emit("chat", **{"from": name or (p.name if p else None) or "Participant", "text": heard(text)})

    # ================================================================== addressing each person
    def _known(self) -> bool:
        """Whether the one person Horus speaks with has a known gender. True in a group meeting, whose lines speak to all."""
        if self.brief.group:
            return True
        one = self.roster.principal()
        return bool(one and one.gender)

    def line_for_person(self, key: str) -> str:
        """A scripted line spoken to the one person Horus is with: without singular address while their gender is not known."""
        return lines.for_person(key, self.language, self._known())

    def _disclosure_script(self) -> str:
        if not self.brief.group and self.brief.disclosure_script_neutral and not self._known():
            return self.brief.disclosure_script_neutral
        return self.brief.disclosure_script

    def _for_whoever(self, text: Optional[str]) -> Optional[str]:
        """A standard closing line passed in as text, spoken without singular address while the person is not known."""
        if not text or self._known():
            return text
        for key in ("closing_interview", "test_closing"):
            if text.strip() == lines.line(key, self.language):
                return lines.for_person(key, self.language, False)
        return text

    def spoken_form(self, text: str) -> str:
        """Text as the voice receives it: cleaned for speech, with the vowel of address written for the person Horus is
        speaking to (حضرتَك to a man, حضرتِك to a woman; none while that person's gender is not known) and the Egyptian
        reading of the words the voice would otherwise read the formal way (حَضْرِتك, حُورُس)."""
        clean = speakable(text)
        if not clean or lines.lang_key(self.language) != "ar":
            return clean
        return egyptian_reading(mark_address(clean, self.roster.gender_for(clean, self._last_speaker_id())))

    async def _tell_people(self) -> None:
        if self.audio is not None:
            await self.audio.note(prompt.note_people(self.roster.summary()), run=False)

    async def _ask_introductions(self) -> Optional[str]:
        """The words that ask for a round of introductions, when someone in the room is not known; None otherwise."""
        unknown = self.roster.unknown()
        if not unknown or self._intro_asked_at is not None:
            return None
        self._intro_asked_at = self.clock()
        self._turns_at_intro = self._user_turns
        await self.emit("introductions", unknown=[e.label for e in unknown])
        several = self.brief.group or len(self.roster.present()) > 1
        return lines.line("intro_request_meeting" if several else "intro_request", self.language)

    async def _introductions_settled(self) -> None:
        """Hold a presentation while the room introduces itself: until everyone is known, or the room has been quiet for
        intro_quiet_s after someone spoke, or intro_wait_s at most."""
        if self._intro_asked_at is None:
            return
        deadline = time.monotonic() + self.options.intro_wait_s
        while time.monotonic() < deadline and not self._closing and self.state not in TERMINAL:
            if not self.roster.unknown():
                break
            if self._user_turns > self._turns_at_intro and self._last_user_turn_at is not None and self.clock() - self._last_user_turn_at >= self.options.intro_quiet_s:
                break
            await asyncio.sleep(0.25)
        self._intro_asked_at = None

    async def note_person(self, name: Optional[str] = None, gender: Optional[str] = None, address: Optional[str] = None, title: Optional[str] = None, about_self: Optional[bool] = None) -> dict:
        """The fast tier heard how a person is to be addressed, from their own words or a colleague's. Returns what it is
        told. A title nobody said is not recorded (address.unsaid_titles)."""
        about = bool(about_self) if about_self is not None else not (name or "").strip()
        unsaid = unsaid_titles(address, self._words_stating(title)) if address else []
        refused = None
        if unsaid:
            refused = f"the address «{address}»: «{'، '.join(unsaid)}» was not in what was said, and a title comes only from what is said, so it is not recorded as their own words. Until they give one, speak to them as to anyone else: أستاذ or أستاذة with the first name."
            address = None
            if not gender and not title:
                return {"status": "not noted", "reason": refused}
        e, person = self.roster.update(name, gender, address, title, basis="own words", speaker=self._last_speaker_id(), about_self=about)
        if e is None and person is None:
            return {"status": "not noted", "reason": "it is not clear who this is about. Give the name as it was said; set about_self true only when the participant who just spoke was speaking about themselves."}
        if e is None:
            await self.emit("addressee", name=person.name, gender=person.gender, address=person.address, title=person.title, basis="own words", by="fast", present=False)
            result = {"status": "noted", "person": f"{person.name} is not in the room yet; this applies when they join."}
        else:
            await self.emit("addressee", **e.to_dict(), by="fast")
            result = {"status": "noted", "person": self.roster.describe(e)[2:]}
        if refused:
            result["not noted"] = refused
        return result

    def _words_stating(self, title: Optional[str], window_s: float = 120.0) -> str:
        """What the room said lately, with whatever else states a person's title: the position the fast tier heard, and
        the meeting plan's form of address for whoever spoke last."""
        now = self.clock()
        said = [str(e.get("text") or "") for e in self.transcript if not e.get("is_bot") and float(e.get("end") or 0.0) >= now - window_s]
        said.append(title or "")
        speaker = self._last_speaker_id()
        person = self.roster.entry(speaker).person if speaker else None
        if person is not None:
            said += [person.address or "", person.title or ""]
        return " ".join(said)

    async def on_line_loss(self, coming_pct: float, going_pct: float) -> None:
        """The audio link to the meeting bot is losing packets: the internet line of the machine Horus runs on, which
        lost 8 to 12 per cent in the tenth live test while its Wi-Fi to the router lost none (15 Dec 2026). Voices
        break up for anyone on that line and Horus may mishear. Said at most once a minute; the slow tier is told once."""
        now = self.clock()
        if self._line_told_at is not None and now - self._line_told_at < 60.0:
            return
        self._line_told_at = now
        await self.emit("line", coming_lost=coming_pct, going_lost=going_pct)
        if not self._line_noticed:
            self._line_noticed = True
            await self.notice("line_loss", f"The internet line of the machine Horus runs on is losing packets: {coming_pct:.0f}% of the meeting audio coming in, {going_pct:.0f}% of Horus's voice going out. Voices may break up and Horus may mishear: confirm names and figures back. Tell the Supervisor after the meeting.")

    # ================================================================== the language of Horus's replies
    def reply_off_language(self, text: Optional[str]) -> bool:
        """Whether words the fast tier is about to say are in the other of the two languages, with no switch marked
        for the record. The pipeline holds such a reply back unheard (pipeline.ReplyLanguageGuard)."""
        if not text or any(m.get("label") == "language_switch" for m in self.marks):
            return False
        said = script_of(text)
        return bool(said) and said != self.language

    async def on_reply_in_other_language(self, text: str) -> None:
        """A reply the fast tier began in the other language was held back unheard. It is said again in the meeting
        language; while the consent answer is awaited, the consent question is asked once more instead. A third time
        within half a minute, and the slow tier is told rather than the fast tier run again."""
        await asyncio.sleep(0.5)  # a switch of language marked by the same response is recorded first
        if self.audio is None or self.state in TERMINAL or self._closing:
            return
        if any(m.get("label") == "language_switch" for m in self.marks):
            await self.emit("reply_language", held=text[:200], language=self.language, then="said again after the switch")
            await self.audio.note(prompt.note_reply_unheard(text), run=True)
            return
        now = self.clock()
        self._replies_held = [t for t in self._replies_held if now - t < 30.0] + [now]
        if len(self._replies_held) >= 3:
            await self.emit("reply_language", held=text[:200], language=self.language, then="the slow tier was told")
            await self.notice("reply_language", f"The fast tier keeps answering in the other language; its replies were held back unheard. The last one: \"{text[:200]}\". Say what is needed with say, in the meeting language.")
            return
        if self.state == "awaiting_consent" and self.consent_detected is None:
            again = lines.line("consent_reask_meeting", self.language) if self.brief.group else self.line_for_person("consent_reask")
            await self.emit("reply_language", held=text[:200], language=self.language, then="the consent question was asked again")
            await self.audio.speak(again, interruptible=True, wait_for_floor=True)
            return
        await self.emit("reply_language", held=text[:200], language=self.language, then="said again in the meeting language")
        await self.audio.note(prompt.note_reply_language(self.language, text), run=True)

    def _last_speaker_name(self) -> Optional[str]:
        for entry in reversed(self.transcript):
            if not entry.get("is_bot"):
                return entry.get("speaker")
        return None

    def _last_speaker_id(self) -> Optional[str]:
        for entry in reversed(self.transcript):
            if not entry.get("is_bot"):
                return entry.get("speaker_id")
        return None

    # ================================================================== chat, leaving
    async def _post_chat(self, text: str) -> bool:
        if not (self.bot and self.bot_id and text):
            return False
        try:
            await self.bot.send_chat(self.bot_id, text)
            await self.emit("chat", **{"from": "Horus", "text": text})
            return True
        except Exception as exc:
            await self.notice("chat_failed", f"The chat message could not be posted: {exc}")
            return False

    async def chat(self, text: str) -> dict:
        self._require_disclosed("posting in the chat")
        return {"posted": await self._post_chat(text.strip())}

    async def _after_last_words(self, cap_s: float = 20.0) -> None:
        """Wait, at most cap_s, until a reply in progress has been spoken and the room is quiet for a moment."""
        quiet_for = getattr(self.audio, "quiet_for", None)
        if not callable(quiet_for):
            return
        deadline = time.monotonic() + cap_s
        while time.monotonic() < deadline:
            quiet = quiet_for()
            if quiet is None or quiet >= 0.3:
                return
            await asyncio.sleep(0.1)

    def _just_thanked(self, within_s: float = 20.0) -> bool:
        """Horus's own last words, with nobody speaking since, thanked the room a moment ago."""
        last = self.transcript[-1] if self.transcript else None
        if not last or not last.get("is_bot") or self.clock() - float(last.get("end") or 0.0) > within_s:
            return False
        return bool(lines.THANKS.search(last.get("text") or ""))

    async def leave(self, closing_text: Optional[str] = None, reason: str = "completed") -> dict:
        if self.state in TERMINAL or self._closing:
            return self.status()
        self._closing = True
        self.exit_reason = reason
        await self._set_state("closing", detail=reason)
        if closing_text is None and reason in ("completed", "supervisor_leave") and self.consent_granted():
            closing_text = self.brief.closing_line or lines.line("closing_meeting" if (self.brief.group or self.brief.mode == "present") else "closing_interview", self.language)
        closing_text = self._for_whoever(closing_text)
        if self.audio is not None:
            self.audio.allow_replies(False)
            if closing_text and self.disclosed_at is not None and self.audio_connected:
                await self._after_last_words()
                if self._just_thanked():
                    # In the final live test the fast tier thanked the founder in its last reply and the closing line
                    # thanked them again straight after (15 Dec 2026).
                    closing_text = lines.without_thanks(closing_text)
                try:
                    await asyncio.wait_for(self.audio.speak(speakable(closing_text), interruptible=False, wait_for_floor=True), timeout=60)
                except (asyncio.TimeoutError, Exception):
                    pass
        # The screen share is not stopped first: stopping it cut the voice (the seventh live test, 15 Dec 2026), and
        # it ends with the bot. The closing card shows until then.
        self.presenter.show(False)
        if self.bot and self.bot_id:
            try:
                await self.bot.leave(self.bot_id)
            except Exception as exc:
                await self.notice("leave_failed", f"The bot did not confirm leaving: {exc}")
        await self._finish("ended", detail=reason)
        return self.status()

    async def _finish(self, state: str, detail: Optional[str] = None) -> None:
        if self.state in TERMINAL:
            return
        self._closing = True
        await self.delegations.close()
        current = asyncio.current_task()
        for task in list(self._tasks):
            if task is not current:
                task.cancel()
        audio, self.audio = self.audio, None
        self.audio_connected = False
        if audio is not None:
            await within(audio.close(), self.options.audio_close_s)
        self.state = state
        await self.emit("status", state=state, detail=detail, exit_reason=self.exit_reason)
        await self.emit("ended", reason=self.exit_reason or detail, summary=self.latency_summary())

    # ================================================================== views
    def latency_summary(self) -> dict:
        def stats(values: list[float]) -> dict:
            if not values:
                return {}
            ordered = sorted(values)
            p95 = ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]
            return {"median": round(statistics.median(ordered), 1), "p95": round(p95, 1), "n": len(ordered)}

        replies = list(self.latency)
        out: dict[str, Any] = {"turns": len(replies)}
        for name in ("transcript_ms", "first_token_ms", "first_audio_ms", "llm_ttfb_ms", "tts_ttfb_ms"):
            out[name] = stats([getattr(s, name) for s in replies if getattr(s, name) is not None])
        return out

    def status(self) -> dict:
        return {
            "session_id": self.id,
            "meeting_id": self.meeting_id,
            "state": self.state,
            "mode": self.mode,
            "language": self.language,
            "bot_id": self.bot_id,
            "audio_connected": self.audio_connected,
            "voice": self.options.voice,
            "audio_drops": self.audio_drops,
            "participants_channel": self.realtime_connected,
            "disclosed": self.disclosed_at is not None,
            "consent": self.consent,
            "paused": self.paused,
            "elapsed_s": round(self.clock(), 1),
            "turns": len(self.transcript),
            "last_seq": len(self.events),
            "open_delegations": [d.to_dict() for d in self.delegations.open()],
            "presenter": self.presenter.state(),
            "participants": [{"name": p.name, "present": p.present, "is_host": p.is_host} for p in self.speakers.humans(present_only=False)],
            "people": self.roster.snapshot(),
            "latency": self.latency_summary(),
            "exit_reason": self.exit_reason,
        }


_LABEL = re.compile(r"\[([^\[\]\n]{1,60})\]\s*")


def lines_chat_technical(language: str) -> str:
    if lines.lang_key(language) == "en":
        return "Horus has a technical problem and cannot speak at the moment. Apologies; the team will follow up with you."
    return "حدث عطل فني لدى حورس ولا يستطيع التحدث الآن. نعتذر عن ذلك، وسيتواصل معكم الفريق."
