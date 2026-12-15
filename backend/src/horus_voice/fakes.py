"""Stand-ins for the paid services, clearly labelled. The tests use them, and so does the self-test for
any service whose key is missing. Nothing here touches the network.

The fake model client speaks the same streaming protocol as the real one, so the real model service,
the real aggregators and the real turn handling run unchanged around it.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace as NS
from typing import Any, Awaitable, Callable, Optional


# ---------------------------------------------------------------------- the model
def _usage() -> NS:
    return NS(input_tokens=900, output_tokens=24, cache_creation_input_tokens=0, cache_read_input_tokens=850, output_tokens_details=None)


def reply(text: str = "", tool: Optional[tuple[str, dict]] = None, tools: Optional[list[tuple[str, dict]]] = None, stop: Optional[str] = None) -> list[NS]:
    """Stream events for one model response: spoken text, then tool calls."""
    events: list[NS] = [NS(type="message_start", message=NS(usage=_usage()))]
    if text:
        events.append(NS(type="content_block_start", content_block=NS(type="text")))
        words = text.split(" ")
        for i, word in enumerate(words):
            events.append(NS(type="content_block_delta", delta=NS(text=word + (" " if i < len(words) - 1 else ""))))
    calls = list(tools or []) + ([tool] if tool else [])
    for n, (name, args) in enumerate(calls):
        events.append(NS(type="content_block_start", content_block=NS(type="tool_use", id=f"toolu_fake_{id(events) % 100000}_{n}", name=name)))
        events.append(NS(type="content_block_delta", delta=NS(partial_json=json.dumps(args, ensure_ascii=False))))
    events.append(NS(type="message_delta", delta=NS(stop_reason=stop or ("tool_use" if calls else "end_turn"), stop_details=None), usage=_usage()))
    return events


class _Stream:
    def __init__(self, events: list[NS], delay: float, first_delay: float) -> None:
        self._events, self._delay, self._first = events, delay, first_delay

    def __aiter__(self):
        return self._run()

    async def _run(self):
        if self._first:
            await asyncio.sleep(self._first)
        for event in self._events:
            if self._delay:
                await asyncio.sleep(self._delay)
            yield event


class FakeAnthropic:
    """A model client that answers from a script (a list of `reply(...)` results, or exceptions to
    raise), or from a function of the request. Records every request it receives."""

    label = "FAKE fast tier (no model was called)"

    def __init__(self, script: Optional[list] = None, responder: Optional[Callable[[dict], list]] = None, default: Optional[str] = "تمام.", delay: float = 0.002, first_delay: float = 0.0) -> None:
        self.script = list(script or [])
        self.responder = responder
        self.default = default
        self.delay = delay
        self.first_delay = first_delay
        self.calls: list[dict] = []
        self.beta = NS(messages=NS(create=self._create))
        self.messages = NS(create=self._create)

    async def _create(self, **params: Any) -> _Stream:
        self.calls.append(params)
        if self.responder is not None:
            item = self.responder(params)
        elif self.script:
            item = self.script.pop(0)
        else:
            item = reply(self.default) if self.default else reply("")
        if isinstance(item, BaseException):
            raise item
        return _Stream(item, self.delay, self.first_delay)

    def last_user_text(self) -> str:
        """The newest user content of the newest request, flattened to text."""
        if not self.calls:
            return ""
        for message in reversed(self.calls[-1].get("messages", [])):
            if message.get("role") == "user":
                content = message.get("content")
                if isinstance(content, str):
                    return content
                return " ".join(str(part.get("text") or part.get("content") or "") for part in content if isinstance(part, dict))
        return ""


# ---------------------------------------------------------------------- the meeting bot
class FakeRecall:
    """A meeting-bot client that records what it was asked to do."""

    def __init__(self, bot_id: str = "bot-fake-1", fail_create: Optional[Exception] = None) -> None:
        self.bot_id = bot_id
        self.fail_create = fail_create
        self.calls: list[tuple[str, Any]] = []

    async def create_bot(self, body: dict) -> dict:
        self.calls.append(("create_bot", body))
        if self.fail_create:
            raise self.fail_create
        return {"id": self.bot_id, "status_changes": []}

    async def get_bot(self, bot_id: str) -> dict:
        self.calls.append(("get_bot", bot_id))
        return {"id": bot_id, "status_changes": []}

    async def restart_audio(self, bot_id: str, public_url: str, session_token: str) -> dict:
        self.calls.append(("restart_audio", bot_id))
        return {}

    async def restart_camera(self, bot_id: str, url: str) -> dict:
        self.calls.append(("restart_camera", url))
        return {}

    async def start_screenshare(self, bot_id: str, url: str) -> dict:
        self.calls.append(("start_screenshare", url))
        return {}

    async def stop_screenshare(self, bot_id: str) -> dict:
        self.calls.append(("stop_screenshare", bot_id))
        return {}

    async def send_chat(self, bot_id: str, text: str, pin: bool = False) -> dict:
        self.calls.append(("send_chat", text))
        return {}

    async def leave(self, bot_id: str) -> dict:
        self.calls.append(("leave", bot_id))
        return {}

    async def aclose(self) -> None:
        return None

    def names(self) -> list[str]:
        return [name for name, _ in self.calls]


# ---------------------------------------------------------------------- the audio path, without the framework
class FakeAudioPath:
    """An audio path that speaks instantly and remembers everything. For tests of the session, the
    service and the meeting tools that do not need the realtime framework."""

    def __init__(self, floor_free: bool = True, speak_ok: bool = True) -> None:
        self.spoken: list[dict] = []
        self.notes: list[dict] = []
        self.replies = False
        self.hearing = False
        self.language: Optional[str] = None
        self.closed = False
        self.floor_free = floor_free
        self.speak_ok = speak_ok
        self.last_speak_interrupted = False
        self.interrupt_next = False
        self.while_speaking: Optional[Callable[[str], Awaitable[None]]] = None  # e.g. the link drops mid-sentence
        self.quiet_s: Optional[float] = None  # what quiet_for answers: seconds since anyone last spoke (None: not measured)

    def quiet_for(self) -> Optional[float]:
        return self.quiet_s

    async def speak(self, text: str, *, interruptible: bool = True, wait_for_floor: bool = True) -> bool:
        if self.closed:  # as the real path: a closed pipeline says nothing
            return False
        if wait_for_floor and not self.floor_free:
            return False
        if not self.speak_ok:
            return False
        self.last_speak_interrupted = self.interrupt_next
        self.interrupt_next = False
        self.spoken.append({"text": text, "interruptible": interruptible, "wait_for_floor": wait_for_floor})
        if self.while_speaking is not None:
            await self.while_speaking(text)
        await asyncio.sleep(0)
        return True

    async def note(self, text: str, run: bool = False) -> None:
        if self.closed:
            return
        self.notes.append({"text": text, "run": run})

    def allow_replies(self, allowed: bool) -> None:
        self.replies = allowed

    def allow_hearing(self, allowed: bool) -> None:
        self.hearing = allowed

    async def set_language(self, language: str) -> None:
        self.language = language

    async def close(self) -> None:
        self.closed = True

    def said(self) -> list[str]:
        return [s["text"] for s in self.spoken]

    def noted(self) -> str:
        return "\n".join(n["text"] for n in self.notes)


# ---------------------------------------------------------------------- framework-level fakes (need pipecat)
def framework_fakes() -> NS:
    """Fake transport ends and a fake voice for running the real pipeline without a network.
    Returned as a namespace so that importing this module never needs the realtime packages."""
    from pipecat.frames.frames import OutputAudioRawFrame, StartFrame, TTSAudioRawFrame
    from pipecat.services.settings import TTSSettings
    from pipecat.services.tts_service import TTSService
    from pipecat.transports.base_input import BaseInputTransport
    from pipecat.transports.base_output import BaseOutputTransport
    from pipecat.transports.base_transport import TransportParams

    class FakeInput(BaseInputTransport):
        async def start(self, frame: StartFrame):
            await super().start(frame)
            await self.set_transport_ready(frame)

    class FakeOutput(BaseOutputTransport):
        """Counts the audio it is given. `pace` is the share of real time it takes to 'play' it."""

        def __init__(self, params, pace: float = 0.02, keep_audio: bool = False, **kwargs):
            super().__init__(params, **kwargs)
            self.pace = pace
            self.audio_bytes = 0
            self.first_audio_at: Optional[float] = None
            self.audio = bytearray() if keep_audio else None
            self.sample_rate_seen: Optional[int] = None

        async def start(self, frame: StartFrame):
            await super().start(frame)
            await self.set_transport_ready(frame)

        async def write_audio_frame(self, frame: OutputAudioRawFrame) -> bool:
            import time as _time

            if self.first_audio_at is None:
                self.first_audio_at = _time.monotonic()
            self.audio_bytes += len(frame.audio)
            self.sample_rate_seen = frame.sample_rate
            if self.audio is not None:
                self.audio.extend(frame.audio)
            await asyncio.sleep(len(frame.audio) / (frame.sample_rate * 2) * self.pace)
            return True

    class FakeTTS(TTSService):
        """Produces silence in place of speech, about as long as the words would take."""

        label = "FAKE voice (silence in place of speech)"

        def __init__(self, sample_rate: int = 24000, chars_per_second: float = 14.0, text_transforms=None, **kwargs):
            super().__init__(push_start_frame=True, push_stop_frames=True, sample_rate=sample_rate, text_transforms=text_transforms, settings=TTSSettings(model="fake-voice", voice="fake", language=None), **kwargs)
            self.spoken: list[str] = []
            self._cps = chars_per_second
            self._rate = sample_rate

        def can_generate_metrics(self) -> bool:
            return True

        async def run_tts(self, text: str, context_id: str):
            self.spoken.append(text)
            await self.start_ttfb_metrics()
            await asyncio.sleep(0.005)
            await self.stop_ttfb_metrics()
            chunks = max(1, int(len(text) / self._cps * 10))  # 100 ms chunks
            for _ in range(chunks):
                yield TTSAudioRawFrame(b"\x00\x00" * (self._rate // 10), self._rate, 1, context_id=context_id)

    def transports(pace: float = 0.02, keep_audio: bool = False):
        params = TransportParams(audio_in_enabled=True, audio_out_enabled=True)
        return FakeInput(params), FakeOutput(params, pace=pace, keep_audio=keep_audio)

    return NS(FakeInput=FakeInput, FakeOutput=FakeOutput, FakeTTS=FakeTTS, transports=transports)
