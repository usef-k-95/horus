"""The channel between the two tiers.

The fast tier hands over what it cannot answer from its brief. Each hand-over becomes a `Delegation`
that the slow tier reads through the horus-meet tools and answers in the meeting language. The answer
is spoken word for word at the next natural pause. If no answer arrives in time, the room hears a
graceful deferral instead of silence, and the hand-over stays open for the record; a late answer is
still spoken, with a bridging line.
"""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import asdict, dataclass
from typing import Awaitable, Callable, Optional

PENDING, ANSWERED, SPOKEN, TIMED_OUT, SPOKEN_LATE, CANCELLED = "pending", "answered", "spoken", "timed_out", "spoken_late", "cancelled"
OPEN_STATES = (PENDING, TIMED_OUT)
DEFAULT_TIMEOUT_S = 15.0
MAX_OPEN = 8


class DelegationError(ValueError):
    pass


@dataclass
class Delegation:
    id: str
    question: str
    reason: str = "other"
    asked_by: Optional[str] = None
    created_at: float = 0.0  # seconds on the session clock
    deadline_at: float = 0.0
    status: str = PENDING
    answer: Optional[str] = None
    answered_at: Optional[float] = None
    spoken_at: Optional[float] = None
    deferred_at: Optional[float] = None  # when the room heard the deferral line
    late: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _norm(text: str) -> str:
    return re.sub(r"\W+", " ", (text or "").lower()).strip()


class DelegationQueue:
    """Open hand-overs of one meeting. `on_timeout(delegation)` is awaited once when a hand-over passes
    its deadline unanswered; `on_change(delegation)` after every state change."""

    def __init__(
        self,
        *,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        clock: Callable[[], float] = time.monotonic,
        on_timeout: Optional[Callable[[Delegation], Awaitable[None]]] = None,
        on_change: Optional[Callable[[Delegation], Awaitable[None]]] = None,
    ) -> None:
        self.timeout_s = timeout_s
        self._clock = clock
        self._on_timeout = on_timeout
        self._on_change = on_change
        self._items: dict[str, Delegation] = {}
        self._timers: dict[str, asyncio.Task] = {}
        self._n = 0

    # ------------------------------------------------------------------ reading
    def get(self, delegation_id: str) -> Delegation:
        try:
            return self._items[delegation_id]
        except KeyError as exc:
            known = ", ".join(self._items) or "none"
            raise DelegationError(f"no hand-over {delegation_id!r} in this meeting (known: {known})") from exc

    def all(self) -> list[Delegation]:
        return list(self._items.values())

    def open(self) -> list[Delegation]:
        """Hand-overs that still need an answer from the slow tier, oldest first."""
        return [d for d in self._items.values() if d.status in OPEN_STATES]

    # ------------------------------------------------------------------ the fast tier hands over
    async def create(self, question: str, reason: str = "other", asked_by: Optional[str] = None) -> tuple[Delegation, bool]:
        """Returns (delegation, created). A repeat of a question that is still open returns the open one."""
        question = (question or "").strip()
        if not question:
            raise DelegationError("a hand-over needs the question")
        key = _norm(question)
        for d in self.open():
            if _norm(d.question) == key:
                return d, False
        open_now = self.open()
        if len(open_now) >= MAX_OPEN:
            return open_now[-1], False
        self._n += 1
        now = self._clock()
        d = Delegation(id=f"DLG-{self._n}", question=question, reason=reason or "other", asked_by=asked_by, created_at=now, deadline_at=now + self.timeout_s)
        self._items[d.id] = d
        self._timers[d.id] = asyncio.create_task(self._expire(d))
        await self._changed(d)
        return d, True

    async def _expire(self, d: Delegation) -> None:
        try:
            await asyncio.sleep(max(0.0, d.deadline_at - self._clock()))
        except asyncio.CancelledError:
            return
        if d.status != PENDING:
            return
        d.status = TIMED_OUT
        await self._changed(d)
        if self._on_timeout:
            await self._on_timeout(d)

    # ------------------------------------------------------------------ the slow tier answers
    async def answer(self, delegation_id: str, text: str) -> Delegation:
        d = self.get(delegation_id)
        text = (text or "").strip()
        if not text:
            raise DelegationError("an answer needs the words to speak")
        if d.status not in OPEN_STATES:
            raise DelegationError(f"hand-over {d.id} is already {d.status}")
        d.late = d.status == TIMED_OUT
        d.status = ANSWERED
        d.answer = text
        d.answered_at = self._clock()
        self._cancel_timer(d.id)
        await self._changed(d)
        return d

    async def mark_spoken(self, delegation_id: str) -> Delegation:
        d = self.get(delegation_id)
        d.status = SPOKEN_LATE if d.late else SPOKEN
        d.spoken_at = self._clock()
        await self._changed(d)
        return d

    async def mark_deferred(self, delegation_id: str) -> Delegation:
        d = self.get(delegation_id)
        d.deferred_at = self._clock()
        await self._changed(d)
        return d

    async def cancel(self, delegation_id: str) -> Delegation:
        d = self.get(delegation_id)
        if d.status in OPEN_STATES:
            d.status = CANCELLED
            self._cancel_timer(d.id)
            await self._changed(d)
        return d

    # ------------------------------------------------------------------ housekeeping
    def _cancel_timer(self, delegation_id: str) -> None:
        task = self._timers.pop(delegation_id, None)
        if task and not task.done() and task is not asyncio.current_task():
            task.cancel()

    async def _changed(self, d: Delegation) -> None:
        if self._on_change:
            await self._on_change(d)

    async def close(self) -> None:
        tasks = [t for t in self._timers.values() if not t.done()]
        self._timers.clear()
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
