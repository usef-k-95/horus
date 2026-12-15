"""The realtime audio path, built on Pipecat (checked against version 1.18).

    meeting audio in -> hearing gate -> speech recognition -> transcript tap -> user turn (voice activity
    + turn detection) -> speak gate -> fast tier (Claude) -> response monitor -> speech synthesis ->
    meeting audio out -> assistant turn

Nothing here decides what the meeting is about: the session does. This module makes the fast tier hear
and speak with as little delay as possible, lets it be interrupted, measures every turn, and makes sure
the room is never left in silence when a component fails.

Importing this module needs the `pipecat-ai[anthropic]` and `aiortc` packages. The rest of the package
(and horus_meet) works without them.
"""

from __future__ import annotations

import asyncio
import sys
import time
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable, Optional

try:
    from loguru import logger
    from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
    from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema
    from pipecat.frames.frames import (
        BotStartedSpeakingFrame,
        BotStoppedSpeakingFrame,
        ErrorFrame,
        Frame,
        FunctionCallResultProperties,
        FunctionCallsStartedFrame,
        InputAudioRawFrame,
        InterimTranscriptionFrame,
        InterruptionFrame,
        LLMContextFrame,
        LLMFullResponseEndFrame,
        LLMFullResponseStartFrame,
        LLMMessagesAppendFrame,
        LLMTextFrame,
        MetricsFrame,
        STTUpdateSettingsFrame,
        SystemFrame,
        TranscriptionFrame,
        TTSSpeakFrame,
        TTSUpdateSettingsFrame,
        UserStartedSpeakingFrame,
        UserStoppedSpeakingFrame,
        VADUserStartedSpeakingFrame,
        VADUserStoppedSpeakingFrame,
    )
    from pipecat.metrics.metrics import TTFBMetricsData
    from pipecat.observers.base_observer import BaseObserver, FramePushed
    from pipecat.pipeline.pipeline import Pipeline
    from pipecat.pipeline.worker import PipelineParams, PipelineWorker
    from pipecat.processors.aggregators.llm_context import LLMContext
    from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair, LLMUserAggregatorParams
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
    from pipecat.services.llm_service import FunctionCallParams
    from pipecat.turns.user_turn_strategies import UserTurnStrategies
    from pipecat.workers.runner import WorkerRunner
except ImportError as exc:  # pragma: no cover - exercised only on a machine without the packages
    raise ImportError(
        "The Horus voice pipeline needs the realtime packages. Install them into the Horus environment with: "
        "uv pip install 'pipecat-ai[anthropic]==1.18.0' 'aiortc>=1.17,<2'"
    ) from exc

from . import prompt
from .config import VoiceSettings
from .session import GateError, LatencySample, VoiceSession, within
from .textguard import backstage, heard, is_backstage, script_of, speakable_transform

BACKSTAGE_OPENING = "The meeting is starting. The disclosure is spoken for you as your first words. Wait for the next note."


def quiet_logs(level: str = "WARNING") -> None:
    """The framework logs transcripts and prompts at debug level. Horus keeps them out of the logs."""
    logger.remove()
    logger.add(sys.stderr, level=level, format="{time:HH:mm:ss} {level} {message}")


@dataclass
class PipelineOptions:
    # How the end of a participant's turn is decided:
    #   "smart": the Smart Turn model must judge the turn complete AND there must be min_silence_s of
    #            silence; after max_silence_s of silence the turn ends whatever the model says;
    #   "silence": max_silence_s of silence ends the turn (no model);
    #   "timeout": transcripts only, no audio analysis (tests that feed transcripts).
    # Measured on 13 Dec 2026 on synthetic Egyptian speech: Smart Turn alone judged comma pauses of
    # 0.26 to 0.48 s "complete" and the real end of a question "incomplete", which made Horus answer
    # half sentences. The silence floor stops the first error and the ceiling bounds the second.
    turn: str = "smart"
    vad_stop_s: float = 0.2
    min_silence_s: float = 0.7
    max_silence_s: float = 1.2
    user_speech_timeout_s: float = 0.6  # "timeout" mode only
    # Words a participant must say before Horus stops talking for them. In the seventh live test a sound in the room
    # cut Horus off with no words at all, and it then asked the founder to repeat what they had not said (15 Dec 2026).
    # While Horus is silent, one word starts a turn.
    interrupt_min_words: int = 2
    max_tokens: int = 320
    slow_reply_s: float = 3.5  # nothing from the fast tier by then: say a holding line
    floor_quiet_s: float = 0.45  # how long the room must be quiet before Horus speaks unprompted
    floor_wait_s: float = 45.0
    note_floor_wait_s: float = 8.0
    in_rate: int = 16000
    out_rate: int = 24000


class _State:
    """What the processors, the observer and the handle share."""

    def __init__(self) -> None:
        self.hearing = False
        self.replies = False
        self.user_speaking = False
        self.bot_speaking = False
        self.llm_active = False
        self.reply_pending_at: Optional[float] = None  # the fast tier wrote words that are not audible yet
        self.last_user_stop = 0.0
        self.bot_starts = 0
        self.bot_stops = 0
        self.interruptions = 0
        self.llm_error = False
        self.last_user_text: Optional[str] = None
        self.user_started_at: Optional[float] = None  # session clock
        self.bot_started_at: Optional[float] = None
        self.last_bot_stop = time.monotonic()
        self.last_llm_end = time.monotonic()
        # The response the fast tier is writing now: whether it has words, and the counts when it began.
        self.response_text = False
        self.response_starts = 0
        self.response_cuts = 0

    def pending(self, now: Optional[float] = None) -> bool:
        """The fast tier wrote words that are not audible yet."""
        return self.reply_pending_at is not None and (now or time.monotonic()) - self.reply_pending_at < 3.0

    def floor_free(self, quiet_s: float) -> bool:
        now = time.monotonic()
        return not (self.user_speaking or self.bot_speaking or self.llm_active or self.pending(now)) and now - self.last_user_stop >= quiet_s

    def quiet_for(self) -> float:
        """Seconds since anyone in the room last spoke or the fast tier last wrote; 0 while either is going on."""
        now = time.monotonic()
        if self.user_speaking or self.bot_speaking or self.llm_active or self.pending(now):
            return 0.0
        return max(0.0, now - max(self.last_user_stop, self.last_bot_stop, self.last_llm_end))


# ---------------------------------------------------------------------- processors
class HearingGate(FrameProcessor):
    """In front of speech recognition. Until hearing is allowed (the disclosure has been spoken), no
    meeting audio goes any further. While closed it only notices, locally, that somebody is talking."""

    def __init__(self, state: _State, on_voice: Callable[[], None], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._st = state
        self._on_voice = on_voice
        self._loud = 0

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, InputAudioRawFrame) and not self._st.hearing:
            self._listen_for_presence(frame.audio)
            return
        await self.push_frame(frame, direction)

    def _listen_for_presence(self, audio: bytes) -> None:
        if len(audio) < 2:
            return
        samples = memoryview(audio[: len(audio) // 2 * 2]).cast("h")
        step = max(1, len(samples) // 80)
        picked = samples[::step]
        energy = sum(s * s for s in picked) / max(1, len(picked))
        if energy > 500.0 * 500.0:
            self._loud += 1
            if self._loud >= 12:  # about a quarter of a second of voice-level sound
                self._loud = 0
                self._on_voice()
        elif self._loud:
            self._loud -= 1


class TranscriptTap(FrameProcessor):
    """After speech recognition: what the room said can never pass for a backstage note, and in a group
    the speaker's name is put in front of the words the fast tier reads."""

    def __init__(self, session: VoiceSession, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._session = session

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, (TranscriptionFrame, InterimTranscriptionFrame)):
            frame.text = heard(frame.text)
            if isinstance(frame, TranscriptionFrame):
                if not frame.text:
                    return
                label = self._session.speaker_label()
                if label:
                    frame.text = f"[{label}] {frame.text}"
        await self.push_frame(frame, direction)


class SpeakGate(FrameProcessor):
    """In front of the fast tier. When replies are not allowed (before the disclosure, listen-only mode,
    paused by the Supervisor, consent refused) the fast tier still reads everything but is never run."""

    def __init__(self, state: _State, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._st = state

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame) and not self._st.replies:
            return
        await self.push_frame(frame, direction)


def _last_user_words(context: Any) -> Optional[str]:
    """The participant's words, when they are the last thing in the conversation (not a note, a tool result or a reply)."""
    messages = getattr(context, "messages", None) or []
    last = messages[-1] if messages else None
    if not isinstance(last, dict) or last.get("role") != "user":
        return None
    content = last.get("content")
    if isinstance(content, list):
        content = " ".join(str(part.get("text") or "") for part in content if isinstance(part, dict) and part.get("type") == "text")
    if not isinstance(content, str) or not content.strip() or is_backstage(content):
        return None
    return content


async def remind_language(session: VoiceSession, context: Any) -> Optional[str]:
    """When the participant's last words were in the other language, add the reminder after them. Returns the language heard."""
    spoken = session.other_language(_last_user_words(context))
    if spoken:
        context.add_message({"role": "user", "content": prompt.note_other_language(spoken, session.language)})
        await session.emit("language_kept", heard=spoken, kept=session.language)
    return spoken


class LanguageGuard(FrameProcessor):
    """In front of the fast tier, behind the speak gate. A participant's words in the other language are not a request
    to switch: in the ninth live test one English sentence in an Arabic meeting made the fast tier answer in English and
    ask, in English, which language to use, against its rule (15 Dec 2026). A reminder after such words is the last thing
    it reads before it answers, until a switch has been marked for the record."""

    def __init__(self, session: VoiceSession, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._session = session

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMContextFrame):
            await remind_language(self._session, frame.context)
        await self.push_frame(frame, direction)


class ResponseMonitor(FrameProcessor):
    """Behind the fast tier. Knows whether a response carried words, a tool call, or nothing, so that a
    slow, failed or empty response becomes a spoken holding line and a hand-over instead of silence."""

    def __init__(self, session: VoiceSession, state: _State, slow_reply_s: float, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._session = session
        self._st = state
        self._slow_reply_s = slow_reply_s
        self._text = False
        self._tool = False
        self._cuts = 0
        self._timer: Optional[asyncio.Task] = None
        self.text_before_tools = False
        self.tool_only_streak = 0

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            if isinstance(frame, LLMFullResponseStartFrame):
                self._text = self._tool = False
                self._cuts = self._st.interruptions
                self._st.llm_error = False
                self._stop_timer()
                self._timer = asyncio.create_task(self._slow_reply())
            elif isinstance(frame, LLMTextFrame):
                if frame.text and frame.text.strip():
                    self._text = True
                    self._stop_timer()
            elif isinstance(frame, FunctionCallsStartedFrame):
                self._tool = True
                self.text_before_tools = self._text
                self._stop_timer()
            elif isinstance(frame, LLMFullResponseEndFrame):
                self._stop_timer()
                if self._text:
                    self.tool_only_streak = 0
                elif self._tool:
                    self.tool_only_streak += 1
                if self._text or self._tool:
                    self._session.on_fast_tier_ok()
                elif self._st.interruptions == self._cuts:
                    asyncio.create_task(self._report_empty())
        await self.push_frame(frame, direction)

    def _stop_timer(self) -> None:
        if self._timer and not self._timer.done():
            self._timer.cancel()
        self._timer = None

    async def _slow_reply(self) -> None:
        try:
            await asyncio.sleep(self._slow_reply_s)
        except asyncio.CancelledError:
            return
        if not (self._text or self._tool) and self._st.replies:
            await self._session.speak_ack()

    async def _report_empty(self) -> None:
        await asyncio.sleep(0.08)  # let an error raised by the same response arrive first
        await self._session.on_fast_tier_failure("error" if self._st.llm_error else "empty", self._st.last_user_text)

    async def cleanup(self) -> None:
        self._stop_timer()
        await super().cleanup()


class ReplyLanguageGuard(FrameProcessor):
    """Behind the fast tier and its monitor, in front of the voice. A reply that begins in the other of the two
    languages, with no switch marked for the record, is held back unheard and said again in the meeting language: in
    the tenth live test the fast tier answered «ممتاز» in an Arabic meeting with an English sentence (15 Dec 2026).

    The start of each response waits here until its language can be told, a word or two and never more than
    `judge_letters` letters; the voice waits for a whole sentence anyway, so an Arabic reply is not slowed."""

    def __init__(self, session: VoiceSession, judge_letters: int = 16, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._session = session
        self._judge_letters = judge_letters
        self._held: list[tuple[Frame, FrameDirection]] = []
        self._judging = False
        self._dropping = False
        self._text = ""
        self._tasks: set[asyncio.Task] = set()
        self.held_back = 0

    def _reset(self) -> None:
        self._held, self._judging, self._dropping, self._text = [], False, False, ""

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if direction != FrameDirection.DOWNSTREAM:
            await self.push_frame(frame, direction)
            return
        if isinstance(frame, InterruptionFrame):
            self._reset()  # what was held belonged to the response the room just cut off
            await self.push_frame(frame, direction)
            return
        if isinstance(frame, LLMFullResponseStartFrame):
            await self._release()
            self._reset()
            self._judging = True
            self._held.append((frame, direction))
            return
        if isinstance(frame, LLMTextFrame) and (self._judging or self._dropping):
            self._text += frame.text or ""
            if self._dropping:
                return
            self._held.append((frame, direction))
            letters = sum(1 for ch in self._text if ch.isalpha())
            if letters >= self._judge_letters or script_of(self._text):
                await self._judge()
            return
        if isinstance(frame, LLMFullResponseEndFrame):
            if self._judging:
                await self._judge()
            dropped, self._dropping = self._dropping, False
            if self._held:
                self._held.append((frame, direction))
                await self._release()
            else:
                await self.push_frame(frame, direction)
            if dropped:
                text, self._text = self._text, ""
                task = asyncio.create_task(self._session.on_reply_in_other_language(text.strip()))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)
            return
        if self._judging and not isinstance(frame, SystemFrame):
            self._held.append((frame, direction))  # kept in order behind the words being judged
            return
        await self.push_frame(frame, direction)

    async def _judge(self) -> None:
        self._judging = False
        if self._session.reply_off_language(self._text):
            self.held_back += 1
            self._dropping = True
            self._held = [(f, d) for f, d in self._held if not isinstance(f, LLMTextFrame)]
        await self._release()  # everything but the words, in order

    async def _release(self) -> None:
        held, self._held = self._held, []
        for f, d in held:
            await self.push_frame(f, d)


# ---------------------------------------------------------------------- observer
class _Observer(BaseObserver):
    """Keeps the shared state current and turns frame times into one latency sample per reply."""

    def __init__(self, session: VoiceSession, state: _State) -> None:
        super().__init__(observe_every_push=False)
        self._session = session
        self._st = state
        self._turn = 0
        self._t_end: Optional[float] = None
        self._t_transcript: Optional[float] = None
        self._t_token: Optional[float] = None
        self._vad_stop_seen = False
        self._llm_ttfb: Optional[float] = None
        self._tts_ttfb: Optional[float] = None
        self._errors: dict[str, int] = {}

    async def on_push_frame(self, data: FramePushed) -> None:
        frame = data.frame
        st = self._st
        now = time.monotonic()
        if isinstance(frame, VADUserStartedSpeakingFrame):
            st.user_speaking = True
            await self._session.on_user_speech_started()
        elif isinstance(frame, VADUserStoppedSpeakingFrame):
            st.user_speaking = False
            st.last_user_stop = now
            self._t_end = now - float(getattr(frame, "stop_secs", 0.0) or 0.0)
            self._t_transcript = self._t_token = None
            self._llm_ttfb = self._tts_ttfb = None
            self._vad_stop_seen = True
        elif isinstance(frame, UserStartedSpeakingFrame):
            st.user_speaking = True
            st.user_started_at = self._session.clock()
            self._vad_stop_seen = False
        elif isinstance(frame, UserStoppedSpeakingFrame):
            st.user_speaking = False
            st.last_user_stop = now
            if not self._vad_stop_seen:  # no voice activity frames (transcript-only turns): the turn end is the speech end
                self._t_end = now
                self._t_transcript = self._t_token = None
        elif isinstance(frame, TranscriptionFrame):
            if self._t_end is not None:
                self._t_transcript = now
        elif isinstance(frame, LLMFullResponseStartFrame):
            st.llm_active = True
            st.response_text = False
            st.response_starts, st.response_cuts = st.bot_starts, st.interruptions
        elif isinstance(frame, LLMTextFrame):
            if frame.text and frame.text.strip():
                st.reply_pending_at = now
                st.response_text = True
                if self._t_end is not None and self._t_token is None:
                    self._t_token = now
        elif isinstance(frame, LLMFullResponseEndFrame):
            st.llm_active = False
            st.last_llm_end = now
        elif isinstance(frame, BotStartedSpeakingFrame):
            st.bot_speaking = True
            st.bot_starts += 1
            if st.bot_started_at is None:
                st.bot_started_at = self._session.clock()
            st.reply_pending_at = None
            if self._t_end is not None and self._t_token is not None:
                self._turn += 1
                sample = LatencySample(
                    turn=self._turn,
                    transcript_ms=max(0.0, (self._t_transcript - self._t_end) * 1000) if self._t_transcript else None,
                    first_token_ms=(self._t_token - self._t_end) * 1000,
                    first_audio_ms=(now - self._t_end) * 1000,
                    llm_ttfb_ms=self._llm_ttfb,
                    tts_ttfb_ms=self._tts_ttfb,
                )
                self._t_end = None
                self._llm_ttfb = self._tts_ttfb = None
                await self._session.on_latency(sample)
        elif isinstance(frame, BotStoppedSpeakingFrame):
            st.bot_speaking = False
            st.bot_stops += 1
            st.last_bot_stop = now
        elif isinstance(frame, InterruptionFrame):
            st.interruptions += 1
            st.reply_pending_at = None
        elif isinstance(frame, MetricsFrame):
            for item in frame.data:
                if isinstance(item, TTFBMetricsData) and item.value:
                    name = (item.processor or "").lower()
                    if "llm" in name and self._llm_ttfb is None:
                        self._llm_ttfb = item.value * 1000
                    elif "tts" in name and self._tts_ttfb is None:
                        self._tts_ttfb = item.value * 1000
        elif isinstance(frame, ErrorFrame):
            await self._on_error(frame)

    async def _on_error(self, frame: ErrorFrame) -> None:
        name = type(frame.processor).__name__ if frame.processor is not None else ""
        lower = name.lower()
        kind = "llm" if "llm" in lower else "tts" if "tts" in lower else "stt" if "stt" in lower else "pipeline"
        if kind == "llm":
            self._st.llm_error = True  # the response monitor reports it once the response has ended
            return
        self._errors[kind] = self._errors.get(kind, 0) + 1
        if self._errors[kind] in (1, 10, 100):
            what = {"tts": "Speech synthesis", "stt": "Speech recognition"}.get(kind, "The audio pipeline")
            await self._session.on_audio_error(f"{what} reported an error ({self._errors[kind]} so far): {str(frame.error)[:200]}", fatal=bool(frame.fatal))


# ---------------------------------------------------------------------- the handle the session drives
class VoicePipeline:
    """One meeting's audio path. Implements the session's AudioPath."""

    def __init__(self, session: VoiceSession, worker: Any, state: _State, monitor: ResponseMonitor, options: PipelineOptions, *, stt: Any = None, tts: Any = None, settings: Optional[VoiceSettings] = None, context: Any = None, on_close: Optional[Callable[[], Any]] = None) -> None:
        self.session = session
        self.options = options
        self.context = context
        self._worker = worker
        self._st = state
        self._monitor = monitor
        self._stt = stt
        self._tts = tts
        self._settings = settings
        self._on_close = on_close
        self._runner: Optional[WorkerRunner] = None
        self._task: Optional[asyncio.Task] = None
        self._speak_lock = asyncio.Lock()
        self._started = asyncio.Event()
        self._closed = False
        self.last_speak_interrupted = False

        @worker.event_handler("on_pipeline_started")
        async def _on_started(_worker: Any, _frame: Any) -> None:
            self._started.set()

    # ------------------------------------------------------------------ lifecycle
    async def launch(self) -> None:
        """Start the pipeline without waiting for it to be ready."""
        self._runner = WorkerRunner(handle_sigint=False)
        await self._runner.add_workers(self._worker)
        self._task = asyncio.create_task(self._runner.run())

    @property
    def closed(self) -> bool:
        return self._closed

    async def wait_started(self, timeout: float = 25.0) -> None:
        try:
            await asyncio.wait_for(self._started.wait(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            raise RuntimeError(f"the audio pipeline did not start within {timeout:.0f} seconds") from exc

    async def start(self) -> None:
        await self.launch()
        await self.wait_started()

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            await self._worker.cancel()
        except Exception:
            pass
        if self._task is not None:
            await within(self._task, 10)  # cancelled past that, without waiting on a teardown that can stall
        if self._on_close is not None:
            try:
                result = self._on_close()
            except Exception:
                result = None
            if asyncio.iscoroutine(result):
                await within(result, 10)

    def quiet_for(self) -> float:
        """Seconds since anyone in the room last spoke or the fast tier last wrote (the presenting watch reads it)."""
        return self._st.quiet_for()

    def messages(self) -> list:
        """The conversation as the fast tier holds it (for carrying over a reconnect)."""
        try:
            return list(self.context.get_messages())
        except Exception:
            return []

    # ------------------------------------------------------------------ gates
    def allow_replies(self, allowed: bool) -> None:
        self._st.replies = bool(allowed)

    def allow_hearing(self, allowed: bool) -> None:
        self._st.hearing = bool(allowed)

    # ------------------------------------------------------------------ speaking
    async def _wait(self, done: Callable[[], bool], timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while not done():
            if self._closed or time.monotonic() >= deadline:
                return done()
            await asyncio.sleep(0.02)
        return True

    async def _wait_floor(self, timeout: float) -> bool:
        return await self._wait(lambda: self._st.floor_free(self.options.floor_quiet_s), timeout)

    async def speak(self, text: str, *, interruptible: bool = True, wait_for_floor: bool = True) -> bool:
        """Say scripted words, exactly as written, and return once the room has heard them."""
        st = self._st
        async with self._speak_lock:
            self.last_speak_interrupted = False
            for _attempt in range(3):
                if self._closed:
                    return False
                if wait_for_floor and not await self._wait_floor(self.options.floor_wait_s):
                    return False
                starts, stops, cuts = st.bot_starts, st.bot_stops, st.interruptions
                already = st.bot_speaking
                frame = TTSSpeakFrame(text, append_to_context=True)
                if not interruptible:
                    frame.interruptible = False  # synthesis, audio and text survive an interruption
                await self._worker.queue_frame(frame)
                budget = 8.0 + len(text) / 8.0
                began = await self._wait(lambda: already or st.bot_starts > starts or (interruptible and st.interruptions > cuts), 10.0)
                if not began:
                    await self.session.on_audio_error("Scripted words were sent to speech synthesis but no audio came back.")
                    return False
                if not (already or st.bot_starts > starts):
                    # A participant started talking at the same instant and the words were dropped unheard.
                    if await self._wait(lambda: st.bot_starts > starts, 0.8):
                        pass
                    else:
                        wait_for_floor = True
                        continue
                finished = await self._wait(lambda: st.bot_stops > stops and not st.bot_speaking, budget)
                self.last_speak_interrupted = interruptible and st.interruptions > cuts
                return finished or st.bot_starts > starts
            return False

    async def note(self, text: str, run: bool = False) -> None:
        """A backstage note for the fast tier. With run, the fast tier responds to it as soon as the room is quiet."""
        if self._closed:
            return
        if run:
            run = self._st.replies and await self._wait_floor(self.options.note_floor_wait_s) and self._st.replies
        await self._worker.queue_frame(LLMMessagesAppendFrame(messages=[{"role": "user", "content": text}], run_llm=bool(run)))

    async def set_language(self, language: str) -> None:
        """Switch the voice and the recognition language mid-meeting."""
        if self._closed:
            return
        frames: list[Frame] = []
        if self._tts is not None:
            voice = self._settings.voice_for(language) if self._settings else None
            fields = {"language": language}
            if voice:
                fields["voice"] = voice
            frames.append(TTSUpdateSettingsFrame(delta=type(self._tts).Settings(**fields), service=self._tts))
        if self._stt is not None:
            frames.append(STTUpdateSettingsFrame(delta=type(self._stt).Settings(language=language), service=self._stt))
        for frame in frames:
            await self._worker.queue_frame(frame)

    # ------------------------------------------------------------------ the fast tier's tools
    def _run_after(self) -> bool:
        """Whether the fast tier should be run again after a silent tool call: only when it said nothing
        in the same response, and never in a loop."""
        return not self._monitor.text_before_tools and self._monitor.tool_only_streak < 3 and self._st.replies

    async def _finish(self, params: FunctionCallParams, result: dict, run: bool) -> None:
        await params.result_callback(result, properties=FunctionCallResultProperties(run_llm=bool(run)))

    async def tool_hand_over(self, params: FunctionCallParams) -> None:
        args = params.arguments or {}
        question = str(args.get("question") or "").strip() or (self._st.last_user_text or "")
        try:
            result = await self.session.hand_over(question, str(args.get("reason") or "other"), spoke_ack=self._monitor.text_before_tools)
        except Exception as exc:
            result = {"status": "not handed over", "reason": str(exc)}
        await self._finish(params, result, False)

    async def tool_move_agenda(self, params: FunctionCallParams) -> None:
        args = params.arguments or {}
        result = await self.session.move_agenda(str(args.get("to") or "next"), args.get("covered"), args.get("note"))
        await self._finish(params, result, self._run_after())

    async def _wait_spoken(self, budget_s: float = 90.0) -> bool:
        """Wait until the words of the response being written have been heard. True when the room cut them short."""
        st = self._st
        starts, cuts = st.response_starts, st.response_cuts
        await self._wait(lambda: st.bot_speaking or st.bot_starts > starts or st.interruptions > cuts, 6.0)
        deadline = time.monotonic() + budget_s
        while time.monotonic() < deadline:
            await self._wait(lambda: (not st.bot_speaking and not st.pending()) or st.interruptions > cuts, max(0.0, deadline - time.monotonic()))
            if st.interruptions > cuts or self._closed:
                break
            await asyncio.sleep(0.4)  # a pause between two sentences is not the end of the words
            if not st.bot_speaking and not st.pending():
                break
        return st.interruptions > cuts

    async def tool_change_slide(self, params: FunctionCallParams) -> None:
        """The slide changes once the words said before the call have been heard. In the seventh live test the slide
        changed at once, and slide 2's summary was spoken over slide 3 for 20 s (15 Dec 2026)."""
        args = params.arguments or {}
        await asyncio.sleep(0)  # the observer has seen this response's words by now
        if self._st.response_text and await self._wait_spoken():
            await self._finish(params, {"error": "You were interrupted before the slide changed, and it has not changed. Answer the participant first; call change_slide again when you go on."}, False)
            return
        try:
            moved = await self.session.goto_slide(args.get("to") or "next", by="fast")
            result = {"slide": f"{moved['slide']} of {moved['count']}", "narration_brief": moved["notes"] or "none: introduce the slide in one sentence and hand over anything factual"}
            if not moved["moved"]:
                result["note"] = "The slide did not change: this is the first or the last slide. Invite questions or wrap up."
            elif moved["last"]:
                result["note"] = "This is the last slide."
        except (GateError, ValueError) as exc:
            result = {"error": str(exc)}
        await self._finish(params, result, self._st.replies)

    async def tool_mark(self, params: FunctionCallParams) -> None:
        args = params.arguments or {}
        result = await self.session.mark(str(args.get("label") or "other"), args.get("note"))
        await self._finish(params, result, self._run_after())

    async def tool_note_person(self, params: FunctionCallParams) -> None:
        args = params.arguments or {}
        result = await self.session.note_person(args.get("name"), args.get("gender"), args.get("address"), args.get("title"), args.get("about_self"))
        await self._finish(params, result, self._run_after())

    async def tool_stay_silent(self, params: FunctionCallParams) -> None:
        await self._finish(params, {"status": "silent"}, False)

    async def tool_record_consent(self, params: FunctionCallParams) -> None:
        args = params.arguments or {}
        outcome = await self.session.detect_consent(bool(args.get("granted")), str(args.get("quote") or ""))
        if outcome.get("accepted"):
            await self._finish(params, {"status": "received", "next": "Write nothing more until the backstage note about consent arrives."}, False)
        else:
            await self._finish(params, {"status": "not recorded", "reason": outcome.get("reason")}, self._run_after())

    def register_tools(self, llm: Any) -> None:
        handlers = {
            "hand_over": self.tool_hand_over,
            "move_agenda": self.tool_move_agenda,
            "change_slide": self.tool_change_slide,
            "mark_for_record": self.tool_mark,
            "note_person": self.tool_note_person,
            "stay_silent": self.tool_stay_silent,
            "record_consent": self.tool_record_consent,
        }
        for name, handler in handlers.items():
            llm.register_function(name, handler, cancel_on_interruption=False)


# ---------------------------------------------------------------------- building
def tools_schema() -> ToolsSchema:
    return ToolsSchema(standard_tools=[FunctionSchema(name=t["name"], description=t["description"], properties=t["properties"], required=t["required"]) for t in prompt.TOOLS])


def thinking_settings(model: str, mode: str) -> dict:
    """How to ask a model for the least thinking. 'off' is the decided default; 'adaptive' sends low effort
    only, which is what the framework itself sends for Haiku 5.5."""
    from pipecat.services.anthropic.llm import AnthropicLLMService

    name = (model or "").lower()
    if mode == "adaptive" or name.startswith(("claude-opus-5-5", "claude-fable")):
        return {"effort": "low"}
    if name.startswith("claude-sonnet-5-5"):
        return {"thinking": AnthropicLLMService.ThinkingConfig(type="between_tools")}
    if name.startswith("claude-haiku-5-5"):
        return {"thinking": AnthropicLLMService.ThinkingConfig(type="disabled"), "effort": "low"}
    return {"thinking": AnthropicLLMService.ThinkingConfig(type="disabled")}


def make_llm(settings: VoiceSettings, system: str, options: PipelineOptions, client: Any = None) -> Any:
    from pipecat.services.anthropic.llm import AnthropicLLMService

    if client is None:
        # The SDK's own Timeout, the timeout class of the HTTP package it is built on (httpx2 in anthropic 1.17.0):
        # the SDK refuses a timeout object from any other package.
        from anthropic import AsyncAnthropic, Timeout

        client = AsyncAnthropic(api_key=settings.anthropic_api_key, max_retries=1, timeout=Timeout(30.0, connect=5.0))
    return AnthropicLLMService(
        api_key=settings.anthropic_api_key or "not-set",
        client=client,
        retry_on_timeout=True,
        retry_timeout_secs=6.0,
        settings=AnthropicLLMService.Settings(model=settings.fast_model, system_instruction=system, max_tokens=options.max_tokens, enable_prompt_caching=True, **thinking_settings(settings.fast_model, settings.fast_thinking)),
    )


def make_stt(settings: VoiceSettings, language: str, options: PipelineOptions) -> Any:
    from pipecat.services.elevenlabs.stt import CommitStrategy, ElevenLabsRealtimeSTTService

    return ElevenLabsRealtimeSTTService(
        api_key=settings.elevenlabs_api_key,
        commit_strategy=CommitStrategy.MANUAL,  # our own turn detection decides when a transcript is final
        sample_rate=options.in_rate,
        settings=ElevenLabsRealtimeSTTService.Settings(model=settings.stt_model, language=language),
    )


def keep_spoken_record_in_step() -> bool:
    """Keep the record of what Horus said in step with its words when the voice is sent letters Horus did not write.

    pipecat 1.18 follows the spoken words through Horus's own text by the length of what the voice was sent. A vowel
    written for the voice only (حضرتَك, حُورُس) is a character Horus's text does not have, so each one pushed the record
    a letter further out, to the end of the block: «حضرتك. ق», «بل م» in the tenth live test (15 Dec 2026). The record
    now steps over such a mark. Returns whether the correction is in place; False leaves the framework as it is."""
    try:
        from pipecat.utils.context.text_segment_map import TextSegmentMap
    except Exception:
        return False
    advance = getattr(TextSegmentMap, "_advance_llm_cursors", None)
    if not callable(advance):
        return False
    if getattr(advance, "horus_voice_marks", False):
        return True

    def _advance_llm_cursors(self: Any, crossed: str, n_alnum: int) -> Any:
        written = getattr(self, "_llm_scan", None)
        at = getattr(self, "_llm_spoken_pos", None)
        if isinstance(written, str) and isinstance(at, int):
            crossed = _voice_only_marks_dropped(written, at, crossed)
        return advance(self, crossed, n_alnum)

    _advance_llm_cursors.horus_voice_marks = True  # type: ignore[attr-defined]
    TextSegmentMap._advance_llm_cursors = _advance_llm_cursors
    return True


def _voice_only_marks_dropped(written: str, pos: int, crossed: str) -> str:
    """`crossed` (a stretch of what the voice was sent) less the vowel marks that `written` (Horus's own text, read
    from `pos`) does not have at that place."""
    kept = []
    for ch in crossed:
        while pos < len(written) and written[pos] == "<":  # a tag is crossed for free, as the framework does
            end = written.find(">", pos)
            pos = end + 1 if end != -1 else pos + 1
        if pos < len(written) and written[pos] == ch:
            kept.append(ch)
            pos += 1
        elif unicodedata.category(ch) == "Mn":
            continue  # written for the voice only
        else:
            kept.append(ch)
            pos += 1
    return "".join(kept)


def make_tts(settings: VoiceSettings, language: str, options: PipelineOptions) -> Any:
    voice = settings.voice_for(language)
    if not voice:
        raise ValueError(f"no voice is configured for {language}: set ELEVENLABS_VOICE_ID_{language.upper()}")
    transforms = [("*", speakable_transform)]
    if settings.tts_model.startswith(("eleven_v3", "eleven_v4")):
        from pipecat.services.elevenlabs.dialogue.tts import ElevenLabsDialogueTTSService

        return ElevenLabsDialogueTTSService(
            api_key=settings.elevenlabs_api_key,
            sample_rate=options.out_rate,
            text_transforms=transforms,
            settings=ElevenLabsDialogueTTSService.Settings(model=settings.tts_model, voice=voice, language=language),
        )
    from pipecat.services.elevenlabs.tts import ElevenLabsTTSService

    return ElevenLabsTTSService(
        api_key=settings.elevenlabs_api_key,
        sample_rate=options.out_rate,
        text_transforms=transforms,
        settings=ElevenLabsTTSService.Settings(model=settings.tts_model, voice=voice, language=language),
    )


def _user_params(options: PipelineOptions) -> LLMUserAggregatorParams:
    from pipecat.turns.empty_user_turn import EmptyUserTurnConfig
    from pipecat.turns.user_start import MinWordsUserTurnStartStrategy
    from pipecat.turns.user_stop import SpeechTimeoutUserTurnStopStrategy

    # A turn starts on words, never on a sound alone: interrupt_min_words of them while Horus speaks, one otherwise.
    # A turn that still ends with no words (a word heard, then dropped by the recognition) is not answered with a
    # request to repeat, which is the framework's default: Horus goes on where it was.
    start = [MinWordsUserTurnStartStrategy(min_words=max(1, options.interrupt_min_words), use_interim=True)]
    empty = EmptyUserTurnConfig(interrupted_prompt=prompt.EMPTY_TURN_PROMPT, idle_prompt=None, max_consecutive_recoveries=1)
    if options.turn == "timeout":
        return LLMUserAggregatorParams(user_turn_strategies=UserTurnStrategies(start=start, stop=[SpeechTimeoutUserTurnStopStrategy(user_speech_timeout=options.user_speech_timeout_s)]), empty_user_turn=empty)
    from pipecat.audio.vad.silero import SileroVADAnalyzer
    from pipecat.audio.vad.vad_analyzer import VADParams

    # A turn starts on voice activity or a transcript. Voice activity reports a pause after vad_stop_s;
    # the timers below count from that moment, so they are given net of it.
    vad = SileroVADAnalyzer(params=VADParams(stop_secs=options.vad_stop_s))
    if options.turn == "silence":
        stop = [SpeechTimeoutUserTurnStopStrategy(user_speech_timeout=max(0.0, options.max_silence_s - options.vad_stop_s))]
    else:
        from pipecat.audio.turn.smart_turn.base_smart_turn import SmartTurnParams
        from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
        from pipecat.turns.user_stop import TurnAnalyzerUserTurnStopStrategy

        # Both must agree (the framework's default is that every stop strategy decides).
        stop = [
            TurnAnalyzerUserTurnStopStrategy(turn_analyzer=LocalSmartTurnAnalyzerV3(params=SmartTurnParams(stop_secs=options.max_silence_s))),
            SpeechTimeoutUserTurnStopStrategy(user_speech_timeout=max(0.0, options.min_silence_s - options.vad_stop_s)),
        ]
    return LLMUserAggregatorParams(vad_analyzer=vad, user_turn_strategies=UserTurnStrategies(start=start, stop=stop), empty_user_turn=empty)


def options_from_settings(settings: VoiceSettings) -> PipelineOptions:
    """Pipeline options with the turn-taking settings applied."""
    return PipelineOptions(turn=settings.turn_mode, min_silence_s=settings.turn_min_silence_s, max_silence_s=max(settings.turn_max_silence_s, settings.turn_min_silence_s))


def rtvi_signals() -> Any:
    """What Horus tells the meeting bot over the WebRTC data channel. The RTVI processor answers the bot's
    ready handshake itself; on top of that only who starts or stops speaking and when Horus is cut off,
    which Recall.ai uses to manage playback. No text: no transcript, model output or metrics leaves this way."""
    from pipecat.processors.frameworks.rtvi.observer import RTVIFunctionCallReportLevel, RTVIObserverParams

    params = RTVIObserverParams(bot_output_enabled=False, bot_llm_enabled=False, bot_tts_enabled=False, user_llm_enabled=False, user_mute_enabled=False, user_input_enabled=False, metrics_enabled=False, function_call_report_level={"*": RTVIFunctionCallReportLevel.DISABLED})
    params.user_transcription_enabled = False  # a deprecated switch that warns when passed in; it still sends transcripts if left on
    return params


def build_voice_pipeline(
    session: VoiceSession,
    settings: VoiceSettings,
    *,
    transport_in: Any,
    transport_out: Any,
    transport: Any = None,
    stt: Any = "default",
    llm: Any = None,
    tts: Any = None,
    anthropic_client: Any = None,
    options: Optional[PipelineOptions] = None,
    on_close: Optional[Callable[[], Any]] = None,
    messages: Optional[list] = None,
) -> VoicePipeline:
    """Assemble the audio path for one session. Real services by default; tests pass fakes.
    `stt=None` leaves speech recognition out (the input then delivers transcripts itself)."""
    options = options or PipelineOptions()
    state = _State()
    language = session.language
    system = prompt.system_prompt(session.brief)
    llm = llm or make_llm(settings, system, options, anthropic_client)
    if stt == "default":
        stt = make_stt(settings, language, options)
    tts = tts or make_tts(settings, language, options)
    keep_spoken_record_in_step()
    if hasattr(tts, "add_text_transformer"):
        # Last of the transforms: the vowel of address for the person Horus is speaking to (address.mark_address),
        # and the Egyptian reading of the words the voice would read the formal way (address.egyptian_reading).
        async def _address(text: str, _text_type: object = None) -> str:
            return session.spoken_form(text)

        tts.add_text_transformer(_address, "*")

    # After a reconnect the conversation so far is carried over, so the fast tier does not start again.
    context = LLMContext(messages=list(messages) if messages else [{"role": "user", "content": backstage(BACKSTAGE_OPENING)}], tools=tools_schema())
    pair = LLMContextAggregatorPair(context, user_params=_user_params(options))
    user_agg, assistant_agg = pair.user(), pair.assistant()
    monitor = ResponseMonitor(session, state, options.slow_reply_s)

    processors = [transport_in, HearingGate(state, session.human_present)]
    if stt is not None:
        processors.append(stt)
    processors += [TranscriptTap(session), user_agg, SpeakGate(state), LanguageGuard(session), llm, monitor, ReplyLanguageGuard(session), tts, transport_out, assistant_agg]
    worker = PipelineWorker(
        Pipeline(processors),
        params=PipelineParams(audio_in_sample_rate=options.in_rate, audio_out_sample_rate=options.out_rate, enable_metrics=True),
        idle_timeout_secs=None,  # a meeting can be silent for a long time; the session decides when to leave
        enable_rtvi=True,  # the meeting bot's ready handshake; without it Recall.ai drops the link (15 Dec 2026)
        rtvi_observer_params=rtvi_signals(),
        observers=[_Observer(session, state)],
    )
    handle = VoicePipeline(session, worker, state, monitor, options, stt=stt, tts=tts, settings=settings, context=context, on_close=on_close)
    handle.register_tools(llm)

    @user_agg.event_handler("on_user_turn_stopped")
    async def _user_turn(_aggregator: Any, _strategy: Any, message: Any) -> None:
        text = (getattr(message, "content", None) or "").strip()
        if text:
            state.last_user_text = text
            started, state.user_started_at = state.user_started_at, None
            await session.on_user_turn(text, started=started)

    @assistant_agg.event_handler("on_assistant_turn_stopped")
    async def _bot_turn(_aggregator: Any, message: Any) -> None:
        text = (getattr(message, "content", None) or "").strip()
        started, state.bot_started_at = state.bot_started_at, None
        if text:
            await session.on_bot_turn(text, interrupted=bool(getattr(message, "interrupted", False)), started=started)

    if transport is not None:

        # A link that a reconnect has replaced may still report its end late: it must not mark the new one down.
        @transport.event_handler("on_client_connected")
        async def _connected(_transport: Any, _client: Any) -> None:
            if session.audio is handle:
                await session.on_audio_connected()

        @transport.event_handler("on_client_disconnected")
        async def _disconnected(_transport: Any, _client: Any) -> None:
            if session.audio is handle:
                await session.on_audio_disconnected("the meeting bot closed the audio connection")

    return handle


def build_for_connection(session: VoiceSession, settings: VoiceSettings, connection: Any, *, options: Optional[PipelineOptions] = None, **overrides: Any) -> VoicePipeline:
    """The audio path over the WebRTC connection the meeting bot opened."""
    from pipecat.transports.base_transport import TransportParams
    from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

    transport = SmallWebRTCTransport(webrtc_connection=connection, params=TransportParams(audio_in_enabled=True, audio_out_enabled=True))

    async def _hang_up() -> None:
        await hang_up(connection)

    return build_voice_pipeline(session, settings, transport_in=transport.input(), transport_out=transport.output(), transport=transport, options=options or options_from_settings(settings), on_close=_hang_up, **overrides)


VOICE_BITRATE = 32_000  # bit/s of Opus for Horus's voice
VOICE_LOSS_HINT = 10  # per cent of packets the voice is prepared to lose on its way to the meeting bot


def set_voice_bitrate(bit_rate: int = VOICE_BITRATE, loss_hint: int = VOICE_LOSS_HINT) -> bool:
    """aiortc encodes Opus at a fixed 96 kbit/s; speech needs a third of that. The voice shares the upload of the
    machine it runs on with everything else there: the founder's measured 1.4 Mbit/s also carried their camera in Meet
    during the live tests (15 Dec 2026). Each packet also carries a low-rate copy of the one before it (Opus in-band
    error correction), so the bot's page rebuilds a packet lost on the way; the line lost 8 to 12 per cent of packets
    in the tenth live test. Applies to every encoder made from now on."""
    try:
        from aiortc.codecs import opus
    except ImportError:
        return False
    encoder = opus.OpusEncoder
    if getattr(encoder, "_horus_bit_rate", None) == (bit_rate, loss_hint):
        return True
    original = getattr(encoder, "_horus_original_reset", None) or encoder.reset

    def reset(self: Any) -> None:
        original(self)
        self.codec.bit_rate = bit_rate
        if loss_hint > 0:
            self.codec.options = {**dict(self.codec.options or {}), "fec": "1", "packet_loss": str(int(loss_hint))}

    encoder._horus_original_reset = original
    encoder.reset = reset
    encoder._horus_bit_rate = (bit_rate, loss_hint)
    return True


async def hang_up(connection: Any, timeout_s: float = 5.0) -> None:
    """Close the meeting bot's WebRTC connection. A link that never came up has already been closed by the
    framework's connect timeout, and closing it again would wait forever: pipecat 1.18 cancels its own first
    close halfway, so aiortc's close-once future never resolves. Any other close gets `timeout_s`."""
    pc = getattr(connection, "pc", None)
    if getattr(pc, "connectionState", None) == "closed":
        return
    await within(connection.disconnect(), timeout_s)
