"""Who was speaking. The meeting bot sends the pipeline one mixed audio stream with no speaker labels,
and the bot provider sends, on a separate channel, who joined and when each participant's microphone
was active. This module joins the two: a turn is attributed to the participant whose activity overlaps
it most."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Participant:
    id: str
    name: Optional[str] = None
    is_host: bool = False
    is_bot: bool = False
    present: bool = True
    spans: list[list[float]] = field(default_factory=list)  # [start, end or -1 while speaking]


class SpeakerTimeline:
    def __init__(self, bot_name: Optional[str] = None, max_spans: int = 400) -> None:
        self.bot_name = (bot_name or "").strip().lower()
        self.participants: dict[str, Participant] = {}
        self._max_spans = max_spans

    def _get(self, pid: str, name: Optional[str] = None, is_host: bool = False) -> Participant:
        p = self.participants.get(pid)
        if p is None:
            p = Participant(id=pid, name=name, is_host=is_host)
            self.participants[pid] = p
        if name and not p.name:
            p.name = name
        if name and self.bot_name and name.strip().lower() == self.bot_name:
            p.is_bot = True
        return p

    def join(self, pid: str, name: Optional[str] = None, is_host: bool = False) -> Participant:
        p = self._get(pid, name, is_host)
        p.present = True
        p.is_host = p.is_host or is_host
        return p

    def leave(self, pid: str, at: Optional[float] = None) -> None:
        p = self.participants.get(pid)
        if p:
            p.present = False
            if p.spans and p.spans[-1][1] < 0:
                p.spans[-1][1] = at if at is not None else p.spans[-1][0]

    def speech(self, pid: str, on: bool, at: float, name: Optional[str] = None) -> None:
        p = self._get(pid, name)
        if on:
            if not p.spans or p.spans[-1][1] >= 0:
                p.spans.append([at, -1.0])
                del p.spans[: -self._max_spans]
        elif p.spans and p.spans[-1][1] < 0:
            p.spans[-1][1] = max(at, p.spans[-1][0])

    def humans(self, present_only: bool = True) -> list[Participant]:
        return [p for p in self.participants.values() if not p.is_bot and (p.present or not present_only)]

    def attribute(self, start: float, end: float, slack: float = 0.6) -> Optional[Participant]:
        """The participant whose microphone activity overlaps [start, end] most; the only human in the
        room when nobody's does; None when it cannot be told."""
        lo, hi = start - slack, end + slack
        best: Optional[Participant] = None
        best_overlap = 0.0
        for p in self.participants.values():
            if p.is_bot:
                continue
            overlap = 0.0
            for s, e in p.spans:
                e = hi if e < 0 else e
                overlap += max(0.0, min(e, hi) - max(s, lo))
            if overlap > best_overlap:
                best, best_overlap = p, overlap
        if best is not None:
            return best
        humans = self.humans()
        return humans[0] if len(humans) == 1 else None
