"""The autopilot: Horus keeps working on an engagement without anyone opening it.

On every pass (the watcher runs one every two minutes; `~/Horus/autopilot run` runs one now) and for every
engagement that has been switched on, it decides whether to wake the Principal, and why:

- `kickoff`      the engagement was just opened from the website and has not been started;
- `meeting_due`  a meeting in state is scheduled to start within the lead time and nobody has joined it;
- `inbox`        new mail in the Horus mailbox belongs to the engagement (see inbox.py);
- `timer`        the last checkpoint asked to be woken at a time that has now passed (`wake_at`);
- `continue`     the last run left work listed as next and is waiting on nothing, or ended before its checkpoint.

A wake is one supervised `claude -p` run (runner.py) under the engagement's lock, with a prompt that names the
reason. Budgets, quiet hours and a retry limit bound what it may spend; when it gives up it stops and tells the
operator instead of looping.

Two rules matter more than the rest. An engagement is never woken unless its own switch file says so
(`.horus/autopilot.json`, written by the intake for engagements opened from the website and by
`~/Horus/autopilot on` for any other); a folder without that file is only ever read. And one function, `decide`,
answers both "should Horus start now?" and "why is it not moving?", so what `status` says is what the watcher does."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime, time as clock_time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from . import frontdesk, inbox, prompts, reader, runner
from .client import config_dir

# ---- budgets ------------------------------------------------------------------------------------------------
# Per engagement. The first five are the ones `~/Horus/autopilot budget` asks about; the rest can be changed in the
# engagement's .horus/autopilot.json ("budget") or for every engagement in ~/.horus/autopilot/settings.json ("defaults").
DEFAULTS: dict[str, Any] = {
    "max_runs_per_day": 12,  # runs started per calendar day (meeting runs are not counted: the calendar bounds them)
    "max_continue_per_day": 8,  # of which runs whose only reason is "work remains"
    "max_turns": 120,  # turns per run (the kick-off uses HORUS_INTAKE_MAX_TURNS)
    "continue_gap_minutes": 20,  # between the end of one run and a `continue` run
    "quiet_hours": "none",  # Horus works around the clock; "22:00-07:00" (this Mac's local time) would rest at night. Meetings are exempt.
    "unfinished_gap_minutes": 5,  # before resuming a run that ended without its checkpoint
    "meeting_lead_minutes": 10,  # wake this long before a meeting starts
    "meeting_late_minutes": 20,  # still join this long after the start; later than that it is reported as missed
    "meeting_guard_minutes": 40,  # start no other work this close to a meeting
    "max_retries": 2,  # failed runs retried before giving up (so three attempts in all)
    "retry_minutes": [5, 20],  # wait before the first and the second retry
    "meeting_retry_minutes": [1, 3],
    "stall_minutes": 30,  # a run that writes nothing for this long is stopped
    "max_run_minutes": 120,
    "max_meeting_run_minutes": 240,
    "resume_max_age_hours": 24,  # an unfinished run is resumed in its own session only this long
    "max_resumes": 2,  # times in a row; after that a fresh session with a brief
    "no_progress_limit": 2,  # `continue` runs in a row that change nothing before the autopilot stops continuing
    "poll_seconds": 2.0,
    "grace_seconds": 20.0,
    "meeting_check_seconds": 30.0,
    "model": "",  # the model of unattended runs; empty is the account's default, the most capable one Claude Code offers it
    "fallback_model": "opus",  # used while the main model's own limit is reached (Claude Code says to switch models); empty waits instead
}
ASKED = ("max_runs_per_day", "max_continue_per_day", "max_turns", "continue_gap_minutes", "quiet_hours")
# Across all engagements, in ~/.horus/autopilot/settings.json ("limits").
LIMITS: dict[str, Any] = {"max_runs_per_day": 30, "max_concurrent": 3, "mail_check_seconds": 110, "mail_overlap_minutes": 10, "watcher_stale_seconds": 420}

REASON_LABEL = {"kickoff": "starting the engagement", "meeting_due": "running a meeting", "inbox": "handling new email", "timer": "a follow-up it had set for itself", "continue": "continuing the work"}
OUTCOME_LABEL = {
    "ok": "ended normally", "turn_limit": "stopped at the turn limit", "preempted": "made way for a meeting", "stopped": "stopped by you",
    "interrupted": "was cut off (restart or shutdown)", "signed_out": "could not start: Claude is signed out", "usage_limit": "could not run: the Claude usage limit was reached",
    "stalled": "went silent and was stopped", "timeout": "ran too long and was stopped", "tools_failed": "could not run: the Horus tools did not start", "error": "failed",
}


def _now() -> datetime:
    return reader.utcnow()


def _local(moment: Optional[datetime], fmt: str = "%a %d %b %H:%M") -> str:
    return moment.astimezone().strftime(fmt) if moment else "unknown"


def _when(moment: Optional[datetime], now: datetime) -> str:
    """`14:05` for today, `Mon 14 Dec 09:00` otherwise, on this Mac's clock."""
    if not moment:
        return "unknown"
    same_day = moment.astimezone().date() == now.astimezone().date()
    return _local(moment, "%H:%M") if same_day else _local(moment)


# ---- files --------------------------------------------------------------------------------------------------
def switch_path(folder: Path) -> Path:
    return Path(folder) / ".horus" / "autopilot.json"


def ap_dir(folder: Path) -> Path:
    return Path(folder) / ".horus" / "autopilot"


def global_dir() -> Path:
    return config_dir() / "autopilot"


def _read(path: Path, default: Any) -> Any:
    data = reader.read_json(path)
    return default if data is None else data


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, path)


@contextlib.contextmanager
def locked(path: Path, wait: float = 0.0) -> Iterator[bool]:
    """Hold a short lock around a read-change-write. Yields False when it could not be had within `wait` seconds."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    deadline = time.monotonic() + wait
    got = False
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                got = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
        yield got
    finally:
        os.close(fd)


def log(message: str) -> None:
    path = config_dir() / "intake.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"{reader.iso(_now())} autopilot: {message}\n")


def notify(text: str) -> None:
    """A macOS notification for the operator. The log line is written by the caller; this is the tap on the shoulder."""
    if os.environ.get("HORUS_NO_NOTIFY"):
        return
    try:
        import subprocess

        subprocess.run(["osascript", "-e", f"display notification {json.dumps(text)} with title {json.dumps('Horus')}"], check=False, capture_output=True, timeout=10)
    except Exception:  # noqa: BLE001
        pass


# ---- the switch: one small file per engagement ------------------------------------------------------------------
def read_switch(folder: Path) -> dict:
    data = _read(switch_path(folder), {})
    return data if isinstance(data, dict) else {}


def is_enabled(folder: Path) -> bool:
    """True only when the engagement's own file says so. No file, an unreadable file, or anything but `true`: off."""
    return read_switch(folder).get("enabled") is True


def never_started(folder: Path) -> bool:
    """Opened from the website (the request is in its inbox) and Horus has not worked on it yet."""
    return (Path(folder) / "inbox" / "request.json").is_file() and reader.last_checkpoint(folder) is None and not load_state(folder).get("last_run")


def enable(folder: Path, by: str = "operator", now: Optional[datetime] = None) -> dict:
    """Switch the autopilot on for one engagement. This is the only thing that makes an engagement wakeable, and it
    also clears whatever stopped it before (a give-up after failures, a stop by the operator)."""
    now = now or _now()
    kickoff = never_started(folder)
    switch = read_switch(folder)
    switch.update({"enabled": True, "enabled_at": reader.iso(now), "enabled_by": by})
    _write(switch_path(folder), switch)
    directory = ap_dir(folder)
    (directory / "runs").mkdir(parents=True, exist_ok=True)
    ignore = directory / ".gitignore"
    if not ignore.exists():
        ignore.write_text("# kept out of the engagement's history: locks, the running-now marker, raw session logs\n*.lock\ncurrent.json\nstate.json\nstop-requested\nruns/*.jsonl\nruns/*.err\n", encoding="utf-8")
    with state_txn(folder) as state:
        state.update({"hold": None, "failures": 0, "retry_after": None, "continue_streak": 0, "interruptions": 0})
        if kickoff:
            state["pending"]["kickoff"] = True
    ledger_add(folder, event="enabled", by=by, now=now)
    return switch


def disable(folder: Path, by: str = "operator", now: Optional[datetime] = None) -> dict:
    now = now or _now()
    switch = read_switch(folder)
    switch.update({"enabled": False, "disabled_at": reader.iso(now), "disabled_by": by})
    _write(switch_path(folder), switch)
    ledger_add(folder, event="disabled", by=by, now=now)
    return switch


# ---- global settings ----------------------------------------------------------------------------------------
def load_global() -> dict:
    data = _read(global_dir() / "settings.json", {})
    data = data if isinstance(data, dict) else {}
    return {"paused": bool(data.get("paused")), "paused_at": data.get("paused_at"), "defaults": dict(data.get("defaults") or {}), "limits": dict(data.get("limits") or {}), "hold": data.get("hold") or None, "model_hold": data.get("model_hold") or None}


@contextlib.contextmanager
def global_txn() -> Iterator[dict]:
    with locked(global_dir() / "settings.lock", wait=10):
        data = load_global()
        yield data
        _write(global_dir() / "settings.json", data)


def limits(g: Optional[dict] = None) -> dict:
    g = g or load_global()
    return {**LIMITS, **{k: v for k, v in g["limits"].items() if k in LIMITS}}


def budget_for(folder: Path, g: Optional[dict] = None) -> dict:
    """Built-in defaults, then what the operator set for every engagement, then what they set for this one."""
    g = g or load_global()
    own = read_switch(folder).get("budget") or {}
    return {**DEFAULTS, **{k: v for k, v in g["defaults"].items() if k in DEFAULTS}, **{k: v for k, v in own.items() if k in DEFAULTS}}


def parse_quiet(value: Any) -> Optional[tuple[clock_time, clock_time]]:
    """"22:00-07:00" as two times; None for "none", empty, or anything unreadable (unreadable means no quiet hours)."""
    text = str(value or "").strip().lower()
    if text in ("", "none", "off", "no", "-", "0"):
        return None
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(?:-|to)\s*(\d{1,2})(?::(\d{2}))?$", text)
    if not m:
        return None
    h1, m1, h2, m2 = int(m.group(1)), int(m.group(2) or 0), int(m.group(3)), int(m.group(4) or 0)
    if h1 > 23 or h2 > 23 or m1 > 59 or m2 > 59 or (h1, m1) == (h2, m2):
        return None
    return clock_time(h1, m1), clock_time(h2, m2)


def quiet_until(now: datetime, value: Any) -> Optional[datetime]:
    """When the quiet hours that contain `now` end; None when `now` is outside them."""
    window = parse_quiet(value)
    if not window:
        return None
    start, end = window
    local = now.astimezone()
    t = local.time().replace(tzinfo=None)
    ends = local.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if start < end:
        inside = start <= t < end
    else:
        inside = t >= start or t < end
        if t >= start:
            ends += timedelta(days=1)
    return ends.astimezone(timezone.utc) if inside else None


# ---- per-engagement state and ledger ----------------------------------------------------------------------------
def blank_state() -> dict:
    return {
        "session_id": None, "session_resumes": 0, "last_run": None, "failures": 0, "retry_after": None, "hold": None,
        "pending": {"kickoff": False, "messages": []},
        "done": {"timers": [], "meetings": [], "messages": []},
        "continue_streak": 0, "next_mark": None, "missed": [], "interruptions": 0,
    }


def load_state(folder: Path) -> dict:
    state = blank_state()
    saved = _read(ap_dir(folder) / "state.json", {})
    if isinstance(saved, dict):
        for key, value in saved.items():
            if isinstance(state.get(key), dict) and isinstance(value, dict):
                state[key].update(value)
            else:
                state[key] = value
    return state


@contextlib.contextmanager
def state_txn(folder: Path) -> Iterator[dict]:
    directory = ap_dir(folder)
    directory.mkdir(parents=True, exist_ok=True)
    with locked(directory / "state.lock", wait=10):
        state = load_state(folder)
        yield state
        _write(directory / "state.json", state)


def ledger_add(folder: Path, *, now: Optional[datetime] = None, **entry: Any) -> None:
    path = ap_dir(folder) / "ledger.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"ts": reader.iso(now or _now()), **entry}, ensure_ascii=False, default=str)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def ledger(folder: Path) -> list[dict]:
    out = []
    try:
        with open(ap_dir(folder) / "ledger.jsonl", "r", encoding="utf-8", errors="ignore") as fh:
            for raw in fh:
                try:
                    out.append(json.loads(raw))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def runs_on_day(entries: list[dict], now: datetime) -> tuple[int, int]:
    """(runs, continue runs) started on `now`'s local day. Meeting runs are not counted, nor runs that never got to
    work because Claude was signed out or over its usage limit."""
    day = now.astimezone().date()
    ends = {e.get("run"): e for e in entries if e.get("event") == "end"}
    total = continues = 0
    for entry in entries:
        if entry.get("event") != "start" or entry.get("reason") == "meeting_due":
            continue
        started = reader.parse_time(entry.get("ts"))
        if not started or started.astimezone().date() != day:
            continue
        if ends.get(entry.get("run"), {}).get("outcome") in ("signed_out", "usage_limit"):
            continue
        total += 1
        continues += entry.get("reason") == "continue"
    return total, continues


def is_running(folder: Path) -> bool:
    return runner.is_locked(ap_dir(folder) / "run.lock")


def current_run(folder: Path) -> Optional[dict]:
    data = _read(ap_dir(folder) / "current.json", None)
    return data if isinstance(data, dict) else None


# ---- the decision -------------------------------------------------------------------------------------------
@dataclass
class Context:
    """What is true for every engagement on this pass."""

    now: datetime
    paused: bool = False
    hold: Optional[dict] = None  # signed out, or over the usage limit: {"kind", "until", "detail"}
    runs_today: int = 0
    running: int = 0
    max_runs_per_day: int = LIMITS["max_runs_per_day"]
    max_concurrent: int = LIMITS["max_concurrent"]


@dataclass
class Decision:
    wake: bool = False
    reason: str = ""  # kickoff | meeting_due | inbox | timer | continue
    state: str = "waiting"  # off | running | held | waiting | starting
    headline: str = ""  # what Horus is doing on this engagement, in one sentence
    why: list[str] = field(default_factory=list)  # why it is not moving, or what else is true
    next_wake: Optional[datetime] = None
    next_label: str = ""
    soft: bool = False  # only limits the operator set stand in the way: `run` may go ahead when they say so
    delivering: dict = field(default_factory=dict)
    continue_mode: str = "next"
    forced: bool = False
    due: list = field(default_factory=list)
    later: list = field(default_factory=list)


def _minutes_to(moment: datetime, now: datetime) -> float:
    return (moment - now).total_seconds() / 60


def hold_active(hold: Optional[dict], now: datetime) -> bool:
    if not hold:
        return False
    until = reader.parse_time(hold.get("until"))
    return until is None or now < until


def run_model(cfg: dict, g: dict, now: datetime) -> tuple[Optional[str], str]:
    """The model the next run is started with (None: the account's default) and why: the fallback while the main
    model's own usage limit holds, otherwise the configured model."""
    main = str(cfg.get("model") or "").strip() or None
    fallback = str(cfg.get("fallback_model") or "").strip() or None
    hold = g.get("model_hold")
    if fallback and fallback != main and hold and reader.parse_time(hold.get("until")) and hold_active(hold, now):
        return fallback, f"the {hold.get('model') or 'main model'} limit was reached until {_local(reader.parse_time(hold.get('until')))}"
    return main, "the configured model" if main else "the account's default model"


def decide(view: reader.EngagementView, switch: dict, state: dict, cfg: dict, ctx: Context, *, running: bool = False, current: Optional[dict] = None, counts: tuple[int, int] = (0, 0), meetings: Optional[list] = None, force: bool = False) -> Decision:
    """Whether to wake the Principal on this engagement now, and in plain words what is going on if not."""
    now = ctx.now
    d = Decision()
    if switch.get("enabled") is not True:
        d.state, d.headline = "off", "The autopilot is off for this engagement: Horus works on it only when you open it."
        return d
    if view.status != "active":
        d.state, d.headline = "off", f"The engagement is marked {view.status} in its own state, so the autopilot leaves it alone."
        return d
    meetings = meetings if meetings is not None else reader.upcoming_meetings(view.folder, now, late_minutes=cfg["meeting_late_minutes"])
    done = state.get("done") or {}
    lead = float(cfg["meeting_lead_minutes"])
    d.due = [m for m in meetings if _minutes_to(m.scheduled_at, now) <= lead and m.key() not in (done.get("meetings") or [])]
    d.later = [m for m in meetings if _minutes_to(m.scheduled_at, now) > lead]
    if running:
        cur = current or {}
        started = reader.parse_time(cur.get("started_at"))
        mins = int(max(0, _minutes_to(now, started))) if started else None
        d.state = "running"
        d.headline = f"Horus is working on it now: {REASON_LABEL.get(cur.get('reason'), 'a run')}" + (f", started {_when(started, now)} ({mins} min ago)." if started else ".")
        if d.due and cur.get("reason") != "meeting_due":
            d.why.append(f"{d.due[0].id} is due at {_when(d.due[0].scheduled_at, now)}: this run is being stopped to make way for it.")
        return d
    hold = state.get("hold")
    if hold:
        d.state = "held"
        d.headline = "Stopped: " + str(hold.get("reason") or "held")
        d.why.append(f"Horus will not start again on this engagement until you run: ~/Horus/autopilot on {view.code}")
        return d

    pending = state.get("pending") or {}
    messages = [m for m in (pending.get("messages") or []) if isinstance(m, dict)]
    real_mail = [m for m in messages if not m.get("automatic")]
    ck = view.checkpoint
    timer_due = bool(ck and ck.wake_at and ck.wake_at <= now and ck.id not in (done.get("timers") or []))
    last = state.get("last_run") or None
    unfinished = bool(last and last.get("turns") and (last.get("outcome") in runner.UNFINISHED or (last.get("outcome") == "ok" and not last.get("checkpoint_written"))))
    if unfinished:
        d.continue_mode = "unfinished"
    elif ck is None:
        d.continue_mode = "no_checkpoint"
    wants_continue = unfinished or ck is None or bool(ck.next)  # work that does not need the client goes on while it is awaited
    desk = view.code == frontdesk.CODE
    if desk:  # the front desk wakes for mail and for its own follow-up times, never to continue
        wants_continue = False

    def waiting_note() -> None:
        """What the engagement waits for and when it will next move, for `status`."""
        if view.pending_approvals:
            d.why.append("Waiting for your decision on " + ", ".join(f"{a} ({s})" if s else a for a, s in view.pending_approvals[:3]) + ". See them with: ~/Horus/horus approvals")
        if ck and ck.waiting_on:
            d.why.append("Horus is waiting on: " + "; ".join(ck.waiting_on[:4]) + ("; and more" if len(ck.waiting_on) > 4 else "") + ".")
        elif ck and ck.blockers:
            d.why.append("Blockers it named: " + "; ".join(ck.blockers[:3]) + ".")
        options = []
        if ck and ck.wake_at and ck.wake_at > now and ck.id not in (done.get("timers") or []):
            options.append((ck.wake_at, f"a follow-up Horus set for {_when(ck.wake_at, now)}"))
        if d.later:
            first = d.later[0]
            options.append((first.scheduled_at - timedelta(minutes=lead), f"{first.id} at {_when(first.scheduled_at, now)} (Horus joins {int(lead)} minutes before)"))
        if options:
            d.next_wake, d.next_label = min(options, key=lambda o: o[0])
            d.next_label += ", or sooner when an email arrives for this engagement"
        else:
            d.next_label = "when an email arrives for this engagement"

    # ---- nothing runs at all while these hold
    if ctx.paused:
        d.headline = "The autopilot is paused for every engagement. Start it again with: ~/Horus/autopilot resume"
        if d.due:
            d.why.append(f"{d.due[0].id} is due at {_when(d.due[0].scheduled_at, now)} and will be missed while the autopilot is paused.")
        return d
    if hold_active(ctx.hold, now):
        kind = (ctx.hold or {}).get("kind")
        until = reader.parse_time((ctx.hold or {}).get("until"))
        if kind == "signed_out":
            d.headline = "Horus cannot work unattended: " + ((ctx.hold or {}).get("detail") or SIGN_IN_AGAIN)
        else:
            d.headline = "Horus has reached the Claude usage limit and waits for it to reset" + (f" at {_when(until, now)}." if until else ".")
            d.next_wake = until
        if d.due:
            d.why.append(f"{d.due[0].id} is due at {_when(d.due[0].scheduled_at, now)} and cannot be joined until this is fixed.")
        return d

    retry_after = reader.parse_time(state.get("retry_after"))
    attempts = int(state.get("failures") or 0)

    # ---- a meeting comes first, and no budget stands in its way
    if d.due:
        if retry_after and now < retry_after and last and last.get("reason") == "meeting_due":
            d.headline = f"The run for {d.due[0].id} failed; trying again at {_when(retry_after, now)}."
            d.next_wake = retry_after
            return d
        d.wake, d.reason, d.state = True, "meeting_due", "starting"
        d.headline = f"{d.due[0].id} is scheduled for {_when(d.due[0].scheduled_at, now)}: Horus is due to run it."
        d.delivering = {"meetings": [m.key() for m in d.due], "messages": [m.get("key") for m in messages], "timer": ck.id if timer_due else None, "kickoff": False}
        return d

    if retry_after and now < retry_after and not force:
        d.headline = f"The last run {OUTCOME_LABEL.get((last or {}).get('outcome'), 'failed')}. Horus tries again at {_when(retry_after, now)} (attempt {attempts + 1} of {int(cfg['max_retries']) + 1})."
        d.next_wake = retry_after
        return d

    if pending.get("kickoff"):
        d.reason = "kickoff"
        trigger = "The engagement was opened from the website and is ready to start"
    elif real_mail:
        d.reason = "inbox"
        trigger = f"{len(real_mail)} new email{'s' if len(real_mail) != 1 else ''} for this engagement"
    elif timer_due:
        d.reason = "timer"
        trigger = f"The follow-up Horus set for {_when(ck.wake_at, now)} is due"
    elif wants_continue or force:
        d.reason = "continue"
        if unfinished:
            trigger = f"The last run {OUTCOME_LABEL.get(last.get('outcome'), 'ended')} before its checkpoint"
        elif ck is None:
            trigger = "No checkpoint exists yet"
        elif ck.next:
            trigger = f"{len(ck.next)} next step{'s' if len(ck.next) != 1 else ''} in the last checkpoint" + (" that can move while Horus waits on the client" if ck.waiting_on else " and nothing it waits on")
        else:
            trigger = "You asked for a run now"
    else:
        future_timer = bool(ck and ck.wake_at and ck.wake_at > now)
        expecting = bool(ck and ck.waiting_on) or future_timer or bool(d.later) or bool(view.pending_approvals)
        if desk:
            d.headline = "Listening. Every email that belongs to no engagement is handled within minutes of arriving."
            waiting_note()
            return d
        d.headline = "Waiting. Nothing is running and nothing is due." if expecting else "Idle: the last checkpoint lists no next step and nothing Horus is waiting for."
        waiting_note()
        if not expecting:
            d.why.append(f"If the engagement is not finished, start a run with: ~/Horus/autopilot run {view.code}")
        return d

    # ---- limits the operator set; `run` can go past them when the operator says so
    blocks: list[tuple[Optional[datetime], str]] = []
    guard = float(cfg["meeting_guard_minutes"])
    near = [m for m in d.later if _minutes_to(m.scheduled_at, now) <= guard]
    if near:
        blocks.append((near[0].scheduled_at - timedelta(minutes=lead), f"{near[0].id} starts at {_when(near[0].scheduled_at, now)}, so Horus is keeping clear until it wakes for the meeting"))
    quiet_end = quiet_until(now, cfg["quiet_hours"])
    if quiet_end:
        blocks.append((quiet_end, f"it is inside the quiet hours ({cfg['quiet_hours']}); work resumes at {_when(quiet_end, now)}"))
    tomorrow = (now.astimezone() + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    after_night = quiet_until(tomorrow, cfg["quiet_hours"]) or tomorrow
    total, continues = counts
    if total >= int(cfg["max_runs_per_day"]):
        blocks.append((after_night, f"today's budget for this engagement is used up ({total} of {cfg['max_runs_per_day']} runs); work resumes {_when(after_night, now)}"))
    if ctx.runs_today >= int(ctx.max_runs_per_day) and not desk:
        blocks.append((after_night, f"today's budget across all engagements is used up ({ctx.runs_today} of {ctx.max_runs_per_day} runs); work resumes {_when(after_night, now)}"))
    if ctx.running >= int(ctx.max_concurrent):
        blocks.append((None, f"{ctx.running} other engagement{'s are' if ctx.running != 1 else ' is'} running; Horus starts this one when a slot is free"))
    if d.reason == "continue":
        if continues >= int(cfg["max_continue_per_day"]):
            blocks.append((after_night, f"today's {cfg['max_continue_per_day']} continue runs are used; it carries on {_when(after_night, now)}, or sooner for an email or a meeting"))
        ended = reader.parse_time((last or {}).get("ended_at"))
        gap = float(cfg["unfinished_gap_minutes"] if unfinished else cfg["continue_gap_minutes"])
        refused = (last or {}).get("outcome") in ("signed_out", "usage_limit")  # it did no work, so there is nothing to wait after
        if ended and now < ended + timedelta(minutes=gap) and not refused:
            blocks.append((ended + timedelta(minutes=gap), f"the next run to continue starts at {_when(ended + timedelta(minutes=gap), now)} ({int(gap)} minutes after the last one)"))
        if int(state.get("continue_streak") or 0) >= int(cfg["no_progress_limit"]):
            blocks.append((None, f"the last {state.get('continue_streak')} runs did not move the work forward, so Horus is waiting for an email, a meeting, a follow-up time or you"))
    if blocks and not force:
        d.soft = True
        d.reason = ""
        d.headline = f"{trigger}, but " + blocks[0][1] + "."
        d.why += [b[1][0].upper() + b[1][1:] + "." for b in blocks[1:]]
        times = [b[0] for b in blocks]
        if all(times):
            d.next_wake = max(times)
            d.next_label = _when(d.next_wake, now) + ", or sooner for a meeting"
        else:
            waiting_note()
        return d

    d.wake, d.state, d.forced = True, "starting", bool(force and not (pending.get("kickoff") or real_mail or timer_due or wants_continue))
    d.headline = f"{trigger}: Horus is due to start ({d.reason})."
    d.delivering = {"meetings": [], "messages": [m.get("key") for m in messages], "timer": ck.id if timer_due else None, "kickoff": bool(pending.get("kickoff"))}
    return d


# ---- starting a run -----------------------------------------------------------------------------------------
LAST_END = {
    "turn_limit": "at the turn limit", "preempted": "when the autopilot stopped it to make way for a meeting", "interrupted": "when the run was cut off",
    "stalled": "when it went silent and was stopped", "timeout": "when it ran too long and was stopped", "error": "with an error",
    "ok": "(perhaps with workers still running in the background)",
}


def choose_session(state: dict, decision: Decision, cfg: dict, now: datetime) -> tuple[Optional[str], str]:
    """Resume the previous session only when that is sound: it stopped mid-work, recently, and has not been resumed
    over and over. Otherwise a fresh session, which starts from the state summary and the brief in the wake message."""
    last = state.get("last_run") or {}
    session = state.get("session_id")
    if decision.reason == "meeting_due":
        return None, "a meeting starts from a clean session"
    if not session or not last:
        return None, "there is no earlier session"
    if not last.get("turns"):
        return None, "the last attempt never got going"
    unfinished = last.get("outcome") in runner.UNFINISHED or (last.get("outcome") == "ok" and not last.get("checkpoint_written"))
    if not unfinished:
        return None, "the last run ended with its checkpoint, so the state carries the context"
    ended = reader.parse_time(last.get("ended_at"))
    if not ended or now - ended > timedelta(hours=float(cfg["resume_max_age_hours"])):
        return None, "the unfinished run is too old to pick up"
    if int(state.get("session_resumes") or 0) >= int(cfg["max_resumes"]):
        return None, "that session has been resumed enough times"
    if int(state.get("failures") or 0) >= 2:
        return None, "two failures in a row, so starting clean"
    return str(session), "the last run stopped in the middle of its work"


def _ack_status(folder: Path) -> tuple[str, Optional[str]]:
    """("recorded" | "sent" | "none", the day the acknowledgement promised a reply by)."""
    path = Path(folder) / "inbox" / "acknowledgement-sent.md"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return "none", None
    promised = re.search(r"^- Promised by:\s*(\d{4}-\d{2}-\d{2})", text, flags=re.M)
    day = None
    if promised:
        try:
            from .texts import format_date

            day = format_date(datetime.fromisoformat(promised.group(1)).date(), "en")
        except ValueError:
            day = None
    return ("recorded" if "Recorded in the engagement state as" in text else "sent"), day


def _engagement_list(root: Optional[Path]) -> list[dict]:
    """The engagements, for the front desk's routing: code, name, client entity and status."""
    out = []
    for f in reader.list_engagements(root) if root else []:
        eng = reader.read_yaml(f / ".horus" / "engagement.yaml")
        out.append({"code": str(eng.get("code") or f.name), "name": eng.get("name"), "entity": (eng.get("client") or {}).get("entity"), "status": str(eng.get("status") or "active")})
    return out


def build_prompt(view: reader.EngagementView, decision: Decision, state: dict, cfg: dict, ctx: Context, *, resumed: bool, max_turns: int, counts: tuple[int, int], engagements_dir: Optional[Path] = None) -> str:
    now = ctx.now
    if view.code == frontdesk.CODE:
        keys = set(decision.delivering.get("messages") or [])
        messages = [m for m in ((state.get("pending") or {}).get("messages") or []) if isinstance(m, dict) and m.get("key") in keys]
        return prompts.frontdesk_wake_text(messages, now=now, engagements=_engagement_list(engagements_dir), max_turns=max_turns)
    if decision.reason == "kickoff":
        ack, promised = _ack_status(view.folder)
        return prompts.kickoff_text(view.request or {}, view.code, language=view.language, ack=ack, promised_by=promised)
    keys = set(decision.delivering.get("messages") or [])
    messages = [m for m in ((state.get("pending") or {}).get("messages") or []) if isinstance(m, dict) and m.get("key") in keys]
    ck = view.checkpoint
    checkpoint = {"ts": _local(ck.ts, "%a %d %b %H:%M %z"), "next": ck.next, "waiting_on": ck.waiting_on, "blockers": ck.blockers} if ck else None

    def meeting(m: reader.MeetingInfo) -> dict:
        return {"id": m.id, "title": m.title, "kind": m.kind, "conduct_mode": m.conduct_mode, "scheduled_at": m.scheduled_at, "minutes": _minutes_to(m.scheduled_at, now), "platform": m.platform, "has_link": m.has_link}

    last = state.get("last_run") or {}
    left = None if decision.reason == "meeting_due" else int(cfg["max_runs_per_day"]) - counts[0] - 1
    return prompts.wake_text(
        decision.reason, code=view.code, now=now, language=view.language, max_turns=max_turns, resumed=resumed, messages=messages,
        meetings=[meeting(m) for m in decision.due], later_meetings=[meeting(m) for m in decision.later], checkpoint=checkpoint,
        timer={"ts": _local(ck.ts, "%a %d %b %H:%M %z"), "wake_at": ck.wake_at_raw} if ck and decision.delivering.get("timer") else None,
        continue_mode=decision.continue_mode, last_end=LAST_END.get(last.get("outcome"), ""), runs_left=left, forced=decision.forced,
    )


def start_run(view: reader.EngagementView, decision: Decision, settings, cfg: dict, ctx: Context, *, counts: tuple[int, int] = (0, 0), detach: bool = True) -> dict:
    """Start one unattended run under the engagement's lock. Returns {"code", "started", "why" | "run", "log"}."""
    folder = view.folder
    directory = ap_dir(folder)
    runs = directory / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    if not settings.claude_bin:
        return {"code": view.code, "started": False, "why": "the claude command was not found (install or update the Claude app)"}
    lock_fd = runner.acquire_lock(directory / "run.lock")
    if lock_fd is None:
        return {"code": view.code, "started": False, "why": "a run is already in progress"}
    now = ctx.now
    try:
        state = load_state(folder)
        resume, session_why = choose_session(state, decision, cfg, now)
        run_id = now.astimezone().strftime("%Y%m%d-%H%M%S") + "-" + decision.reason
        n = 2
        while (runs / f"{run_id}-spec.json").exists():
            run_id = now.astimezone().strftime("%Y%m%d-%H%M%S") + f"-{decision.reason}-{n}"
            n += 1
        max_turns = int(settings.max_turns if decision.reason == "kickoff" else cfg["max_turns"])
        prompt_file, system_file = runs / f"{run_id}-prompt.md", runs / f"{run_id}-system.md"
        prompt_file.write_text(build_prompt(view, decision, state, cfg, ctx, resumed=bool(resume), max_turns=max_turns, counts=counts, engagements_dir=getattr(settings, "engagements_dir", None)), encoding="utf-8")
        if view.code == frontdesk.CODE:
            system_file.write_text(prompts.frontdesk_system_text(max_turns=max_turns), encoding="utf-8")
        else:
            system_file.write_text(prompts.system_text(view.code, decision.reason, view.language, max_turns=max_turns, lead_minutes=int(cfg["meeting_lead_minutes"])), encoding="utf-8")
        minutes = cfg["max_meeting_run_minutes"] if decision.reason == "meeting_due" else cfg["max_run_minutes"]
        model, model_why = run_model(cfg, load_global(), now)
        spec = runner.RunSpec(
            code=view.code, folder=str(folder), run_id=run_id, reason=decision.reason,
            command=runner.build_command(settings.claude_bin, max_turns=max_turns, system_file=system_file, allowed=list(settings.allowed_tools), denied=list(settings.denied_tools), resume=resume, model=model),
            prompt_file=str(prompt_file), system_file=str(system_file), log_file=str(runs / f"{run_id}.jsonl"), err_file=str(runs / f"{run_id}.err"),
            max_turns=max_turns, max_seconds=float(minutes) * 60, stall_seconds=float(cfg["stall_minutes"]) * 60, poll_seconds=float(cfg["poll_seconds"]),
            grace_seconds=float(cfg["grace_seconds"]), meeting_check_seconds=float(cfg["meeting_check_seconds"]), meeting_lead_minutes=float(cfg["meeting_lead_minutes"]),
            resume=resume, delivering=decision.delivering, checkpoint_before=view.checkpoint.id if view.checkpoint else None, started_at=reader.iso(now),
            forced=decision.forced, attempt=int(state.get("failures") or 0) + 1,
        )
        spec_path = spec.save(runs / f"{run_id}-spec.json")
        try:
            (directory / "stop-requested").unlink()
        except OSError:
            pass
        _write(directory / "current.json", {"run": run_id, "reason": decision.reason, "started_at": reader.iso(now), "log": spec.log_file, "spec": str(spec_path), "session": "resumed" if resume else "fresh"})
        ledger_add(folder, now=now, event="start", run=run_id, reason=decision.reason, session="resumed" if resume else "fresh", session_why=session_why, attempt=spec.attempt, why=decision.headline, turn_limit=max_turns, model=model or "default")
        log(f"{view.code}: run {run_id} started ({decision.reason}; {'resuming the last session' if resume else 'fresh session'}: {session_why}" + (f"; on {model}: {model_why}" if model else "") + ")")
        if detach:
            try:
                runner.spawn_supervisor(spec_path, lock_fd)
            except Exception as exc:  # noqa: BLE001
                finish_run(spec, {"exit_status": 127, "ended": "exit", "started_at": reader.iso(now), "ended_at": reader.iso(_now()), "duration_s": 0}, note=f"the run could not be started: {exc}")
                return {"code": view.code, "started": False, "why": f"the run could not be started: {exc}"}
        else:
            exec_run(spec_path)
    finally:
        os.close(lock_fd)
    return {"code": view.code, "started": True, "run": run_id, "reason": decision.reason, "log": spec.log_file, "session": "resumed" if resume else "fresh"}


# ---- when a run ends ------------------------------------------------------------------------------------------
def _mark(items: list[str]) -> str:
    import hashlib

    return hashlib.sha1("\n".join(" ".join(str(i).split()).lower() for i in items).encode("utf-8")).hexdigest()[:16]


def _first_line(text: str, limit: int = 220) -> str:
    for line in (text or "").strip().splitlines():
        if line.strip():
            return line.strip()[:limit]
    return ""


def finish_run(spec: runner.RunSpec, run: dict, note: str = "") -> dict:
    """Record how a run ended and what follows from it: what was delivered, the retry or the give-up, the ledger line,
    the summary, and a word to the operator when they are needed."""
    folder = Path(spec.folder)
    directory = ap_dir(folder)
    summary = runner.summarise_run(Path(spec.log_file))
    outcome = runner.classify(run, summary)
    ck = reader.last_checkpoint(folder)
    wrote = bool(ck and ck.id and ck.id != spec.checkpoint_before)
    turns = summary["num_turns"] if summary["num_turns"] is not None else (summary["activity"] or 0)
    now = _now()
    cfg = budget_for(folder)
    said = note or _first_line(summary["result"]) or _first_line(summary["last_text"]) or "(the run left no result text)"
    gave_up = streak_hit = False
    delivering = spec.delivering or {}
    with state_txn(folder) as state:
        state["last_run"] = {
            "id": spec.run_id, "reason": spec.reason, "started_at": run.get("started_at"), "ended_at": run.get("ended_at"), "outcome": outcome, "turns": turns,
            "cost_usd": summary["cost_usd"], "checkpoint_written": wrote, "session_id": summary["session_id"], "resumed": bool(spec.resume), "result": said,
            "denials": len(summary["denials"]),
        }
        refused = outcome in ("signed_out", "usage_limit")  # Claude never got to work: nothing was started and there is no session to resume
        if summary["session_id"] and not refused:
            state["session_resumes"] = int(state.get("session_resumes") or 0) + 1 if spec.resume else 0
            state["session_id"] = summary["session_id"]
        elif not spec.resume and not refused:
            state["session_id"], state["session_resumes"] = None, 0
        done, pending = state["done"], state["pending"]
        if delivering.get("kickoff") and turns and not refused:
            pending["kickoff"] = False  # the engagement has been started; whatever is left is picked up as `continue`
        if outcome in ("ok", "turn_limit"):
            state["failures"], state["retry_after"], state["interruptions"] = 0, None, 0
            delivered = set(delivering.get("messages") or [])
            pending["messages"] = [m for m in pending.get("messages") or [] if not (isinstance(m, dict) and m.get("key") in delivered)]
            done["messages"] = (list(done.get("messages") or []) + sorted(delivered))[-500:]
            done["meetings"] = (list(done.get("meetings") or []) + list(delivering.get("meetings") or []))[-200:]
            if delivering.get("timer"):
                done["timers"] = (list(done.get("timers") or []) + [delivering["timer"]])[-200:]
        elif outcome in runner.FAILURES:
            state["failures"] = int(state.get("failures") or 0) + 1
            if state["failures"] > int(cfg["max_retries"]):
                state["hold"] = {"kind": "gave_up", "since": reader.iso(now), "reason": f"{state['failures']} runs in a row failed (the last one {OUTCOME_LABEL.get(outcome, outcome)}): {said[:160]}"}
                state["retry_after"] = None
                gave_up = True
            else:
                waits = list(cfg["meeting_retry_minutes"] if spec.reason == "meeting_due" else cfg["retry_minutes"]) or [5]
                state["retry_after"] = reader.iso(now + timedelta(minutes=float(waits[min(state["failures"] - 1, len(waits) - 1)])))
        elif outcome == "interrupted":
            # A restart or a shutdown is nobody's fault and is picked up at the next pass, but not for ever.
            state["interruptions"] = int(state.get("interruptions") or 0) + 1
            if state["interruptions"] > int(cfg["max_retries"]):
                state["hold"] = {"kind": "gave_up", "since": reader.iso(now), "reason": f"{state['interruptions']} runs in a row were cut off before they finished: {said[:160]}"}
                gave_up = True
        elif outcome == "stopped":
            state["hold"] = {"kind": "operator_stop", "since": reader.iso(now), "reason": "you stopped the run"}
        mark = _mark(ck.next) if ck else None
        # A run whose tools did not start did no work: the failure backoff retries it, and it says nothing about the work.
        if spec.reason == "continue" and outcome not in ("signed_out", "usage_limit", "stopped", "preempted", "tools_failed"):
            progressed = wrote and mark != state.get("next_mark")
            state["continue_streak"] = 0 if progressed else int(state.get("continue_streak") or 0) + 1
            streak_hit = state["continue_streak"] == int(cfg["no_progress_limit"])
        elif outcome in ("ok", "turn_limit"):
            state["continue_streak"] = 0
        if wrote:
            state["next_mark"] = mark
        failures = max(int(state.get("failures") or 0), int(state.get("interruptions") or 0))

    ledger_add(folder, now=now, event="end", run=spec.run_id, reason=spec.reason, outcome=outcome, turns=turns, cost_usd=summary["cost_usd"], duration_s=run.get("duration_s"), checkpoint=wrote, denied=len(summary["denials"]), result=said)
    lines = [
        f"# Run {spec.run_id} for {spec.code}", "",
        f"- Reason: {spec.reason}", f"- How it ended: {OUTCOME_LABEL.get(outcome, outcome)} ({outcome})", f"- Started: {run.get('started_at')}", f"- Ended: {run.get('ended_at')}",
        f"- Turns: {turns}", f"- Cost at list prices (USD): {summary['cost_usd']}", f"- Checkpoint written: {'yes' if wrote else 'no'}", f"- Session: {summary['session_id']} ({'resumed' if spec.resume else 'fresh'})",
        f"- Log: {spec.log_file}",
    ]
    if summary["mcp_failed"]:
        lines.append("- Tools that did not start: " + ", ".join(summary["mcp_failed"]))
    if summary["denials"]:
        lines += ["", "## Refused in this run (not on the unattended permission list)", ""] + [f"- {d}" for d in summary["denials"]]
    lines += ["", "## Result", "", summary["result"] or said, ""]
    try:
        (directory / "runs" / f"{spec.run_id}-summary.md").write_text("\n".join(lines), encoding="utf-8")
    except OSError:
        pass
    for leftover in ("current.json", "stop-requested"):
        try:
            (directory / leftover).unlink()
        except OSError:
            pass

    log(f"{spec.code}: run {spec.run_id} {OUTCOME_LABEL.get(outcome, outcome)} ({turns} turns, checkpoint {'written' if wrote else 'not written'}): {said}")
    if outcome == "signed_out":
        probe = runner.claude_signed_in(spec.command[0]) if spec.command else {}
        if probe.get("ok"):  # it looks signed in and was refused all the same: do not try again until something changes
            set_global_hold("signed_out", detail=SIGN_IN_REFUSED, source="run", seen=sign_in_mark(probe))
        else:
            set_global_hold("signed_out", detail=SIGN_IN_AGAIN)
    elif outcome == "usage_limit":
        resets = None
        try:
            resets = datetime.fromtimestamp(float(summary["limit_resets_at"]), tz=timezone.utc) if summary["limit_resets_at"] else None
        except (TypeError, ValueError, OSError):
            resets = None
        until = resets if resets and resets > now else now + timedelta(minutes=60)
        used = runner.command_model(spec.command) if spec.command else None
        fallback = str(cfg.get("fallback_model") or "").strip()
        if summary.get("limit_model") and fallback and (used or "").lower() != fallback.lower():
            set_model_hold(summary["limit_model"], until=until, fallback=fallback)  # the next pass tries again on the fallback
        else:
            set_global_hold("usage_limit", until=until, detail="the Claude usage limit was reached")
    if gave_up:
        log(f"{spec.code}: giving up after {failures} runs in a row that did not finish; the engagement is held until: ~/Horus/autopilot on {spec.code}")
        notify(f"{spec.code}: Horus stopped after {failures} runs in a row that did not finish. See ~/Horus/autopilot status")
    elif outcome == "tools_failed" and failures == 1:
        notify(f"{spec.code}: the Horus tools did not start, so the run could not work. Run ~/Horus/check")
    elif streak_hit:
        log(f"{spec.code}: the last {cfg['no_progress_limit']} continue runs did not move the work forward; no more until an email, a meeting, a timer or the operator")
        notify(f"{spec.code}: Horus ran twice without moving the work forward and is now waiting. See ~/Horus/autopilot status")
    elif spec.reason == "kickoff" and outcome in ("ok", "turn_limit"):
        notify(f"Horus has started {spec.code}." + ("" if wrote else " The first run ended before its checkpoint; it will continue by itself."))
    return {"code": spec.code, "run": spec.run_id, "outcome": outcome, "turns": turns, "checkpoint_written": wrote, "result": said}


def sign_in_mark(probe: Optional[dict]) -> str:
    """What the sign-in looks like, so a later look can tell whether anything changed."""
    probe = probe or {}
    return f"{bool(probe.get('ok'))}|{probe.get('method') or ''}|{probe.get('expires') or ''}"


def set_global_hold(kind: str, *, until: Optional[datetime] = None, detail: str = "", source: str = "probe", seen: str = "") -> None:
    """Stop every engagement for a reason that is not theirs (no sign-in, usage limit), and tell the operator once.
    `source` is "probe" when the sign-in check itself said no (the hold lifts by itself when the check says yes), and
    "run" when a run was refused although the check had passed (the hold stays until the sign-in changes or the
    operator resumes, so a refused token is not tried again on every pass)."""
    fresh = False
    with global_txn() as g:
        before = g.get("hold") or {}
        fresh = before.get("kind") != kind or before.get("source") != source
        g["hold"] = {"kind": kind, "since": reader.iso(_now()) if fresh else before.get("since"), "until": reader.iso(until), "detail": detail, "source": source, "seen": seen}
    if fresh:
        log(f"all engagements are on hold: {detail}" + (f" (until {_local(until)})" if until else ""))
        notify(("Horus cannot work unattended: " if kind == "signed_out" else "Horus is waiting: ") + detail + (f" (until {_local(until, '%H:%M')})" if until else ""))


def set_model_hold(label: str, *, until: datetime, fallback: str) -> None:
    """The main model's own limit was reached and Claude Code says another model may be used: runs use `fallback`
    until it resets, instead of every engagement stopping. Tells the operator once."""
    now = _now()
    with global_txn() as g:
        before = g.get("model_hold") or {}
        fresh = not hold_active(before, now) or before.get("model") != label
        g["model_hold"] = {"model": label, "fallback": fallback, "since": reader.iso(now) if fresh else before.get("since"), "until": reader.iso(until)}
    if fresh:
        log(f"the {label} limit was reached; runs use {fallback} until {_local(until)}")
        notify(f"Horus works on {fallback} until {_local(until, '%a %H:%M')}: the {label} limit was reached")


SIGN_IN_AGAIN = "the Claude sign-in has ended. Sign in again with: ~/Horus/intake login"
SIGN_IN_REFUSED = "Claude refused the sign-in during a run. Sign in again with ~/Horus/intake login, then run: ~/Horus/autopilot resume"


def exec_run(spec_path: Path, *, detached: bool = False) -> dict:
    """The supervisor's whole job: run the session, then record how it ended. Never leaves the running-now marker behind."""
    spec = runner.RunSpec.load(Path(spec_path))
    directory = spec.ap_dir

    def started(pid: int) -> None:
        cur = current_run(Path(spec.folder)) or {}
        cur.update({"child_pid": pid, "child_started": runner.process_started(pid), "supervisor_pid": os.getpid()})
        _write(directory / "current.json", cur)

    began = _now()
    try:
        run = runner.execute(spec, on_started=started, handle_signals=detached)
    except Exception:  # noqa: BLE001
        run = {"exit_status": None, "ended": "interrupted", "started_at": reader.iso(began), "ended_at": reader.iso(_now()), "duration_s": 0}
        return finish_run(spec, run, note="the supervisor failed: " + traceback.format_exc(limit=2).strip().splitlines()[-1])
    return finish_run(spec, run)


def recover(folder: Path, now: datetime) -> Optional[str]:
    """A running-now marker without a held lock means the supervisor died (a restart, a kill). Close that run out so the
    engagement can move again. Returns "orphan" when the session itself is still alive and should be left to finish."""
    cur = current_run(folder)
    if not cur or is_running(folder):
        return None
    pid, born = cur.get("child_pid"), cur.get("child_started")
    began = reader.parse_time(cur.get("started_at"))
    if pid and born and runner.process_started(int(pid)) == born:
        cap = float(budget_for(folder)["max_meeting_run_minutes" if cur.get("reason") == "meeting_due" else "max_run_minutes"])
        if began and now - began < timedelta(minutes=cap):
            return "orphan"
        try:
            import signal

            os.killpg(int(pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError, ValueError):
            pass
    run = {"exit_status": None, "ended": "interrupted", "started_at": cur.get("started_at"), "ended_at": reader.iso(now), "duration_s": int((now - began).total_seconds()) if began else None}
    try:
        spec = runner.RunSpec.load(Path(cur.get("spec") or ""))
    except Exception:  # noqa: BLE001
        runs = ap_dir(folder) / "runs"
        rid = str(cur.get("run") or "unknown")
        spec = runner.RunSpec(code=Path(folder).name, folder=str(folder), run_id=rid, reason=str(cur.get("reason") or "continue"), command=[], prompt_file="", system_file="", log_file=str(cur.get("log") or runs / f"{rid}.jsonl"), err_file=str(runs / f"{rid}.err"))
    finish_run(spec, run)
    return "recovered"


# ---- the mailbox --------------------------------------------------------------------------------------------
def _mail_state() -> dict:
    data = _read(global_dir() / "mail.json", {})
    data = data if isinstance(data, dict) else {}
    return {"last_check": data.get("last_check"), "seen": dict(data.get("seen") or {}), "error": data.get("error")}


def unmatched(days: int = 7, now: Optional[datetime] = None) -> list[dict]:
    """Mail the autopilot saw and did not hand to an engagement, newest last."""
    now = now or _now()
    out = []
    try:
        with open(global_dir() / "unmatched.jsonl", "r", encoding="utf-8", errors="ignore") as fh:
            for raw in fh:
                try:
                    entry = json.loads(raw)
                except ValueError:
                    continue
                seen = reader.parse_time(entry.get("seen_at"))
                if seen and now - seen <= timedelta(days=days):
                    out.append(entry)
    except OSError:
        pass
    return out


def sync_mail(folders: list[Path], now: datetime, mail_reader=None, *, g: Optional[dict] = None, force: bool = False, desk: Optional[Path] = None) -> dict:
    """Read what is new in the Horus mailbox and put each message where it belongs. Called on every pass, whether or not
    an engagement is switched on:
    - mail for an engagement goes on that engagement's list. An engagement the autopilot was never switched on for is
      switched on by the mail itself (a client wrote, so Horus answers); one the operator switched off is left alone;
    - mail a person wrote that belongs to no engagement (or to several, or to a closed one) goes to the front desk
      (`desk`, see frontdesk.py), which answers it, opens an engagement for it, or routes it;
    - Horus's own mail, auto-replies, bounces, list mail and no-reply senders are only logged.
    Without `desk`, what belongs to no engagement is left for the operator, as before the front desk."""
    lim = limits(g)
    mail = _mail_state()
    last = reader.parse_time(mail["last_check"])
    report = {"checked": False, "new": 0, "matched": 0, "left": 0, "frontdesk": 0, "switched_on": [], "error": None}
    if last and not force and (now - last).total_seconds() < float(lim["mail_check_seconds"]):
        return report
    enabled = {f: read_switch(f) for f in folders if is_enabled(f)}
    starts = [t for t in (reader.parse_time(sw.get("enabled_at")) for sw in enabled.values()) if t]
    since = (last or (min(starts) if starts else now)) - timedelta(minutes=float(lim["mail_overlap_minutes"]))
    read = mail_reader or inbox.default_reader
    try:
        raw = read(since, 200)
    except Exception as exc:  # noqa: BLE001
        text = str(exc)[:200] if isinstance(exc, inbox.MailUnavailable) else f"{type(exc).__name__}: {str(exc)[:200]}"
        before = mail.get("error") or {}
        if before.get("text") != text:
            log(f"the Horus mailbox could not be read: {text}")
        mail["error"] = {"text": text, "since": before.get("since") if before.get("text") == text else reader.iso(now), "at": reader.iso(now)}
        _write(global_dir() / "mail.json", mail)
        report["error"] = text
        return report
    if mail.get("error"):
        log("the Horus mailbox can be read again")
    mail["error"], mail["last_check"] = None, reader.iso(now)
    report["checked"] = True
    codes = {}
    for f in folders:
        eng = reader.read_yaml(f / ".horus" / "engagement.yaml")
        codes[str(eng.get("code") or f.name)] = (f, str(eng.get("status") or "active"))
    matcher = None
    mine = inbox.horus_addresses()
    domains = {a.rsplit("@", 1)[-1] for a in mine if "@" in a}
    left_now = []
    for item in raw or []:
        message = inbox.normalise(item)
        if not message or message.key in mail["seen"]:
            continue
        report["new"] += 1
        if message.sender and (message.sender in mine or message.sender.rsplit("@", 1)[-1] in domains):
            mail["seen"][message.key] = {"at": reader.iso(now), "how": "own"}
            continue
        if matcher is None:
            matcher = inbox.Matcher([(code, f, status) for code, (f, status) in codes.items()], own=inbox.own_addresses())
        match = matcher.match(message)
        folder, status = codes[match.code] if match.code else (None, None)
        switched_on = False
        if folder is not None and folder not in enabled and status == "active" and not message.automatic:
            switch = read_switch(folder)
            if not switch.get("disabled_by"):  # never switched on: a client wrote, so Horus answers
                enable(folder, by="mail", now=now)
                enabled[folder] = read_switch(folder)
                switched_on = True
                report["switched_on"].append(match.code)
                log(f"{match.code}: autopilot switched on because {message.sender or 'someone'} wrote about it")
        why = ""
        if not match.code:
            why = match.detail or "no engagement matches (not a reply to a message on record, no engagement code in the subject, sender not recorded in exactly one engagement)"
        elif status == "closed":
            why = f"it belongs to {match.code}, which is closed"
        elif folder not in enabled:
            why = "the autopilot is off for this engagement" + (" (switched off by the operator)" if read_switch(folder).get("disabled_by") else "") if status == "active" else f"the engagement is {status}"
        elif not switched_on:
            on_since = reader.parse_time(enabled[folder].get("enabled_at"))
            if message.date and on_since and message.date < on_since - timedelta(minutes=2):
                why = "it arrived before the autopilot was turned on for this engagement"
        if why:
            entry = {**message.brief(), "seen_at": reader.iso(now), "engagement": match.code, "why": why}
            to_desk = desk is not None and not message.automatic and bool(message.sender) and not frontdesk.is_noreply(message.sender) and (not match.code or status == "closed")
            if to_desk:
                try:
                    if frontdesk.queue(desk, message, why, now, message_id=item.get("message_id") if isinstance(item, dict) else None):
                        report["frontdesk"] += 1
                    entry["why"] = why + "; handed to the front desk"
                except Exception as exc:  # noqa: BLE001
                    to_desk = False
                    log(f"the front desk could not take a message: {type(exc).__name__}: {exc}")
            with (global_dir() / "unmatched.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            mail["seen"][message.key] = {"at": reader.iso(now), "how": "frontdesk" if to_desk else "left", "engagement": match.code}
            if to_desk:
                log(f"email for the front desk ({why}): from {message.sender or 'unknown'}, subject \"{message.subject[:80]}\"")
                continue
            report["left"] += 1
            if not match.code and not message.automatic:
                left_now.append(entry)
            log(f"email left for the operator ({why}): from {message.sender or 'unknown'}, subject \"{message.subject[:80]}\"")
            continue
        with state_txn(folder) as state:
            known = {m.get("key") for m in state["pending"]["messages"] if isinstance(m, dict)} | set(state["done"].get("messages") or [])
            if message.key not in known:
                state["pending"]["messages"].append({**message.brief(), "how": match.how, "detail": match.detail, "matched_at": reader.iso(now)})
        mail["seen"][message.key] = {"at": reader.iso(now), "how": match.how, "engagement": match.code}
        report["matched"] += 1
        log(f"{match.code}: new email from {message.sender or 'unknown'} (matched by {match.how}{'; automatic, no wake' if message.automatic else ''})")
    cutoff = now - timedelta(days=60)
    mail["seen"] = {k: v for k, v in mail["seen"].items() if (reader.parse_time((v or {}).get("at")) or now) >= cutoff}
    _write(global_dir() / "mail.json", mail)
    if left_now:
        notify(f"{len(left_now)} email{'s' if len(left_now) != 1 else ''} in the Horus mailbox match{'es' if len(left_now) == 1 else ''} no engagement. See ~/Horus/autopilot status")
    return report


# ---- one pass -----------------------------------------------------------------------------------------------
ORDER = {"meeting_due": 0, "kickoff": 1, "inbox": 2, "timer": 3, "continue": 4}


def _note_missed(view: reader.EngagementView, cfg: dict, now: datetime) -> None:
    """A meeting that stayed at `scheduled` past its start is said once, loudly: someone was left waiting."""
    late = timedelta(minutes=float(cfg["meeting_late_minutes"]))
    state = load_state(view.folder)
    told = set(state.get("missed") or []) | set((state.get("done") or {}).get("meetings") or [])
    missed = [m for m in reader.meetings(view.folder) if m.status == "scheduled" and m.scheduled_at and m.mode not in ("in_person", "phone") and now - timedelta(hours=24) < m.scheduled_at + late < now and m.key() not in told]
    if not missed:
        return
    with state_txn(view.folder) as st:
        st["missed"] = (list(st.get("missed") or []) + [m.key() for m in missed])[-100:]
    for m in missed:
        log(f"{view.code}: {m.id} was due at {_local(m.scheduled_at)} and Horus did not join it")
        notify(f"{view.code}: {m.id} was due at {_local(m.scheduled_at, '%H:%M')} and Horus did not join it. See ~/Horus/autopilot status")


def build_context(folders: list[Path], g: dict, now: datetime) -> Context:
    lim = limits(g)
    on = [f for f in folders if is_enabled(f)]
    return Context(
        now=now, paused=g["paused"], hold=g["hold"] if hold_active(g["hold"], now) else None,
        runs_today=sum(runs_on_day(ledger(f), now)[0] for f in on if not frontdesk.is_frontdesk(f)), running=sum(1 for f in on if is_running(f)),
        max_runs_per_day=int(lim["max_runs_per_day"]), max_concurrent=int(lim["max_concurrent"]),
    )


def tick(settings, *, now: Optional[datetime] = None, mail_reader=None, detach: bool = True, only: Optional[Path] = None, force: bool = False, heartbeat: bool = False, sign_in: Optional[dict] = None) -> dict:
    """One pass over the engagements that are switched on. `only` limits it to one folder (`~/Horus/autopilot run`);
    `force` lets that one start past the limits the operator set; `heartbeat` marks the pass as the watcher's own."""
    now = now or _now()
    report: dict = {"at": reader.iso(now), "enabled": 0, "started": [], "notes": [], "mail": None}
    gdir = global_dir()
    gdir.mkdir(parents=True, exist_ok=True)
    with locked(gdir / "tick.lock", wait=30 if only else 0) as got:
        if not got:
            report["notes"].append("another pass is running")
            return report
        if heartbeat:
            _write(gdir / "heartbeat.json", {"ts": reader.iso(now), "pid": os.getpid()})
        folders = reader.list_engagements(settings.engagements_dir)
        desk = frontdesk.folder_for(settings)
        # the mailbox is read on every pass, whether or not an engagement is switched on: a client's reply switches its
        # engagement on, and what belongs to no engagement goes to the front desk
        try:
            report["mail"] = sync_mail(folders, now, mail_reader, g=load_global(), force=bool(only), desk=desk)
        except Exception as exc:  # noqa: BLE001
            log(f"the mailbox pass failed: {type(exc).__name__}: {exc}")
        try:
            report["handoffs"] = frontdesk.process_handoffs(settings, now)
        except Exception as exc:  # noqa: BLE001
            log(f"the front desk's hand-offs failed: {type(exc).__name__}: {exc}")
        if report.get("handoffs"):
            folders = reader.list_engagements(settings.engagements_dir)  # a hand-off may have opened an engagement
        if frontdesk.is_frontdesk(desk):
            folders = folders + [desk]
        enabled = [f for f in folders if is_enabled(f)]
        report["enabled"] = len(enabled)
        todo = [f for f in enabled if only is None or f == only]
        orphans = set()
        for f in todo:
            try:
                if recover(f, now) == "orphan":
                    orphans.add(f)
            except Exception as exc:  # noqa: BLE001
                log(f"{f.name}: could not close out an interrupted run: {exc}")
        if not enabled:
            return report
        g = load_global()
        if g["hold"] and g["hold"].get("kind") == "signed_out":  # lifts itself once the sign-in is back
            probe = sign_in if sign_in is not None else (runner.claude_signed_in(settings.claude_bin) if settings.claude_bin else {"ok": False})
            if probe.get("ok") and (g["hold"].get("source") != "run" or sign_in_mark(probe) != g["hold"].get("seen")):
                with global_txn() as fresh:
                    fresh["hold"] = None
                g = load_global()
                log("the Claude sign-in is back; the autopilot carries on")
        elif g["hold"] and not hold_active(g["hold"], now):
            with global_txn() as fresh:
                fresh["hold"] = None
            g = load_global()
        ctx = build_context(folders, g, now)
        chosen = []
        for f in todo:
            try:
                view, state, cfg = reader.load_view(f), load_state(f), budget_for(f, g)
                counts = runs_on_day(ledger(f), now)
                _note_missed(view, cfg, now)
                d = decide(view, read_switch(f), state, cfg, ctx, running=is_running(f) or f in orphans, current=current_run(f), counts=counts, force=force and only is not None)
                if only is not None:
                    report["decision"] = d
                if d.wake:
                    chosen.append((ORDER.get(d.reason, 9), f.name, view, cfg, counts, d))
            except Exception as exc:  # noqa: BLE001
                log(f"{f.name}: skipped on this pass: {type(exc).__name__}: {exc}")
        probe = None
        for _, _, view, cfg, counts, d in sorted(chosen, key=lambda c: (c[0], c[1])):
            if d.reason != "meeting_due" and not force and (ctx.running >= ctx.max_concurrent or (ctx.runs_today >= ctx.max_runs_per_day and view.code != frontdesk.CODE)):
                continue
            if probe is None:
                probe = sign_in if sign_in is not None else (runner.claude_signed_in(settings.claude_bin) if settings.claude_bin else {"ok": False, "detail": "missing"})
            if not probe.get("ok"):
                detail = "the claude command was not found: install or update the Claude app" if not settings.claude_bin else SIGN_IN_AGAIN
                set_global_hold("signed_out", detail=detail)
                report["notes"].append("Horus cannot work unattended: " + detail)
                break
            result = start_run(view, d, settings, cfg, ctx, counts=counts, detach=detach)
            if result.get("started"):
                ctx.running += 1
                ctx.runs_today += d.reason != "meeting_due" and view.code != frontdesk.CODE
                report["started"].append(result)
            else:
                report["notes"].append(f"{view.code}: {result.get('why')}")
    return report


# ---- what the operator does ---------------------------------------------------------------------------------
class NotFound(ValueError):
    pass


def find_engagement(engagements_dir: Path, text: str) -> Path:
    """The engagement folder for what the operator typed: the folder name, the code, or its short form
    (`EGY-2026-004`), in any case. Raises NotFound with the candidates when nothing or more than one fits."""
    folders = reader.list_engagements(engagements_dir)
    wanted = (text or "").strip().strip("/").lower()
    if not wanted:
        raise NotFound("no engagement was named")
    names = {f: {f.name.lower(), str(reader.read_yaml(f / ".horus" / "engagement.yaml").get("code") or "").lower()} for f in folders}
    exact = [f for f, known in names.items() if wanted in known]
    if len(exact) == 1:
        return exact[0]
    starts = [f for f, known in names.items() if any(k.startswith(wanted) for k in known if k)]
    if len(starts) == 1:
        return starts[0]
    if len(starts) > 1:
        raise NotFound(f"\"{text}\" fits more than one engagement: " + ", ".join(f.name for f in starts))
    raise NotFound(f"there is no engagement called \"{text}\" in {engagements_dir}. The engagements here are: " + (", ".join(f.name for f in folders) or "(none)"))


def pause(now: Optional[datetime] = None) -> None:
    with global_txn() as g:
        g["paused"], g["paused_at"] = True, reader.iso(now or _now())
    log("paused by the operator: no engagement is started until it is resumed")


def resume() -> None:
    """Lift the pause, and any hold for a missing sign-in or a usage limit, so the next pass looks again."""
    with global_txn() as g:
        g["paused"], g["paused_at"], g["hold"], g["model_hold"] = False, None, None, None
    log("resumed by the operator")


def request_stop(folder: Path) -> bool:
    """Ask the run in progress to stop. The supervisor sees the request within a few seconds, ends the session, and
    the engagement is then held until the operator turns it on again. False when nothing is running."""
    if not is_running(folder):
        return False
    path = ap_dir(folder) / "stop-requested"
    path.write_text(reader.iso(_now()) or "", encoding="utf-8")
    log(f"{folder.name}: the operator asked the run in progress to stop")
    return True


BUDGET_HELP = {
    "max_runs_per_day": "Runs per day for one engagement (meetings are not counted)",
    "max_continue_per_day": "Of those, runs that only continue unfinished or unblocked work",
    "max_turns": "Turns per run (one turn is one step of work; 100 turns is roughly half an hour)",
    "continue_gap_minutes": "Minutes between the end of one run and a run that continues the work",
    "quiet_hours": "Quiet hours on this Mac's clock, as 22:00-07:00, or none (meetings are never skipped)",
}
LIMIT_HELP = {
    "max_runs_per_day": "Runs per day across all engagements together",
    "max_concurrent": "Engagements that may be working at the same moment",
}
_BOUNDS = {"max_runs_per_day": (1, 48), "max_continue_per_day": (0, 48), "max_turns": (20, 400), "continue_gap_minutes": (5, 1440), "max_concurrent": (1, 6)}


def check_budget_value(name: str, value: Any) -> Any:
    """The value as it will be stored, or ValueError with a sentence the operator can act on."""
    if name == "quiet_hours":
        text = str(value).strip().lower()
        if text in ("none", "off", "no", ""):
            return "none"
        window = parse_quiet(text)
        if not window:
            raise ValueError("write the quiet hours as two times, for example 22:00-07:00, or the word none")
        return f"{window[0]:%H:%M}-{window[1]:%H:%M}"
    if name not in _BOUNDS:
        raise ValueError(f"{name} is not a budget setting")
    try:
        number = int(str(value).strip())
    except ValueError as exc:
        raise ValueError("write a whole number") from exc
    low, high = _BOUNDS[name]
    if not low <= number <= high:
        raise ValueError(f"choose a number between {low} and {high}")
    return number


def set_budget(folder: Optional[Path], changes: dict) -> dict:
    """Store budget values for one engagement (it must be on), or as the default for every engagement (`folder` None)."""
    clean = {name: check_budget_value(name, value) for name, value in changes.items() if name in ASKED}
    if folder is None:
        with global_txn() as g:
            g["defaults"].update(clean)
        return clean
    if not is_enabled(folder):
        raise ValueError(f"the autopilot is off for {folder.name}; turn it on first, then set its budget")
    switch = read_switch(folder)
    switch["budget"] = {**(switch.get("budget") or {}), **clean}
    _write(switch_path(folder), switch)
    return clean


def set_limits(changes: dict) -> dict:
    clean = {name: check_budget_value(name, value) for name, value in changes.items() if name in LIMIT_HELP}
    with global_txn() as g:
        g["limits"].update(clean)
    return clean


# ---- status: what is Horus doing on each engagement, and why is it not moving ------------------------------------
def _ago(moment: Optional[datetime], now: datetime) -> str:
    if not moment:
        return "never"
    seconds = max(0, (now - moment).total_seconds())
    if seconds < 90:
        return "just now"
    if seconds < 5400:
        return f"{int(seconds // 60)} minutes ago"
    if seconds < 129600:
        return f"{int(round(seconds / 3600))} hours ago"
    return f"{int(seconds // 86400)} days ago"


def watcher(now: datetime, g: Optional[dict] = None) -> dict:
    """Whether the watcher is making its passes, judged by the mark it leaves at each one."""
    beat = _read(global_dir() / "heartbeat.json", {})
    last = reader.parse_time(beat.get("ts")) if isinstance(beat, dict) else None
    running = bool(last) and (now - last).total_seconds() <= float(limits(g)["watcher_stale_seconds"])
    return {"running": running, "last": last}


def describe(folder: Path, g: dict, ctx: Context) -> dict:
    """Everything `status` says about one engagement. Reads only."""
    view, state, cfg = reader.load_view(folder), load_state(folder), budget_for(folder, g)
    switch = read_switch(folder)
    counts = runs_on_day(ledger(folder), ctx.now) if switch.get("enabled") is True else (0, 0)
    running = is_running(folder)
    current = current_run(folder)
    decision = decide(view, switch, state, cfg, ctx, running=running, current=current, counts=counts)
    return {"folder": folder, "view": view, "state": state, "cfg": cfg, "switch": switch, "counts": counts, "running": running, "current": current, "decision": decision, "cut_off": bool(current) and not running}


def _activity(current: Optional[dict], now: datetime) -> str:
    """One line on what a running session did last, from the tail of its log."""
    path = (current or {}).get("log")
    if not path:
        return ""
    try:
        moved = datetime.fromtimestamp(os.path.getmtime(path), tz=timezone.utc)
        with open(path, "rb") as handle:
            handle.seek(max(0, os.path.getsize(path) - 65536))
            tail = handle.read().decode("utf-8", errors="ignore")
    except OSError:
        return ""
    what = ""
    for line in reversed(tail.splitlines()):
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") != "assistant" or event.get("parent_tool_use_id"):
            continue
        for block in reversed((event.get("message") or {}).get("content") or []):
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                name = str(block.get("name") or "a tool").replace("mcp__plugin_horus_", "").replace("mcp__", "")
                command = (block.get("input") or {}).get("command") or (block.get("input") or {}).get("description") or ""
                what = f"using {name}" + (f" ({' '.join(str(command).split())[:60]})" if command else "")
            elif block.get("type") == "text" and (block.get("text") or "").strip():
                what = "\"" + _first_line(block["text"], 110) + "\""
            if what:
                break
        if what:
            break
    return f"Last sign of work {_ago(moved, now)}" + (f": {what}" if what else "") + "."


def _engagement_lines(info: dict, now: datetime, watch: dict, wide: bool) -> list[str]:
    view, d, state, cfg, counts = info["view"], info["decision"], info["state"], info["cfg"], info["counts"]
    title = view.code + (f"  ·  {view.name[:70]}" if view.name and view.name != view.code else "")
    facts = [f"phase {view.phase}" if view.phase else "", "Arabic" if view.language == "ar" else "English", f"autonomy {view.autonomy_profile}" if view.autonomy_profile else ""]
    lines = [f"  {title}", "    " + ", ".join(x for x in facts if x)]
    headline = d.headline
    if d.wake:
        headline += " The watcher starts it at its next pass." if watch["running"] else f" But the watcher is not running, so nothing starts by itself. Start this one run with: ~/Horus/autopilot run {view.code}"
    lines.append("    Now:   " + headline)
    if info["running"]:
        seen = _activity(info["current"], now)
        if seen:
            lines.append("           " + seen)
    if info["cut_off"]:
        lines.append("           The last run was cut off (a restart, or it was killed). It is closed out at the watcher's next pass.")
    for n, why in enumerate(d.why):
        lines.append(("    Why:   " if n == 0 else "           ") + why)
    if not d.wake and not info["running"] and d.state != "held" and (d.next_wake or d.next_label):
        lines.append("    Next:  " + (d.next_label or _when(d.next_wake, now)))
    last = state.get("last_run")
    if last:
        ended = reader.parse_time(last.get("ended_at"))
        text = f"{_when(ended, now)}, {last.get('reason')}: {OUTCOME_LABEL.get(last.get('outcome'), last.get('outcome'))}, {last.get('turns') or 0} turns"
        text += "" if last.get("checkpoint_written") else ", no checkpoint written"
        lines.append("    Last:  " + text)
        if wide and last.get("result"):
            lines.append("           \"" + str(last["result"])[:150] + "\"")
        if last.get("denials"):
            lines.append(f"           {last['denials']} tool call{'s were' if last['denials'] != 1 else ' was'} refused in that run (see: ~/Horus/autopilot log {view.code})")
    extras = [f"{counts[0]} of {cfg['max_runs_per_day']} runs today"]
    waiting_mail = [m for m in (state.get("pending") or {}).get("messages") or [] if isinstance(m, dict)]
    if waiting_mail:
        extras.append(f"{len(waiting_mail)} email{'s' if len(waiting_mail) != 1 else ''} waiting for the next run")
    if d.later or d.due:
        ahead = (d.due + d.later)[:2]
        extras.append("meetings: " + "; ".join(f"{m.id} {_when(m.scheduled_at, now)}" for m in ahead))
    lines.append("    Also:  " + " · ".join(extras))
    return lines


def render_status(settings, *, code: Optional[str] = None, now: Optional[datetime] = None, sign_in: Optional[dict] = None) -> str:
    """One screen: is anything able to run at all, then one block per engagement that is on, then what is off."""
    now = now or _now()
    g = load_global()
    folders = reader.list_engagements(settings.engagements_dir)
    desk = frontdesk.folder_for(settings)
    if frontdesk.is_frontdesk(desk):
        folders = folders + [desk]
    ctx = build_context(folders, g, now)
    watch = watcher(now, g)
    lim = limits(g)
    infos = []
    for folder in folders:
        try:
            infos.append(describe(folder, g, ctx))
        except Exception as exc:  # noqa: BLE001
            infos.append({"folder": folder, "error": f"{type(exc).__name__}: {exc}"})
    on = [i for i in infos if not i.get("error") and i["switch"].get("enabled") is True]
    off = [i for i in infos if not i.get("error") and i["switch"].get("enabled") is not True]
    out = [f"Horus autopilot, {_local(now, '%a %d %b %Y %H:%M')}", ""]

    if watch["running"]:
        out.append(f"Watcher    running (last pass {_ago(watch['last'], now)})")
    else:
        seen = f"last pass {_ago(watch['last'], now)}" if watch["last"] else "it has not made a pass yet"
        out.append(f"Watcher    NOT running ({seen}). Nothing starts by itself until it is on: ~/Horus/intake on")
    if g["paused"]:
        out.append(f"Autopilot  PAUSED since {_when(reader.parse_time(g.get('paused_at')), now)}. Start it again with: ~/Horus/autopilot resume")
    elif not on:
        out.append("Autopilot  nothing to do: it is not switched on for any engagement")
    else:
        out.append(f"Autopilot  on for {len(on)} engagement{'s' if len(on) != 1 else ''}; {ctx.runs_today} of {lim['max_runs_per_day']} runs used today; {ctx.running} running now")
    if sign_in is None:
        sign_in = runner.claude_signed_in(settings.claude_bin, timeout=20) if settings.claude_bin else {"ok": False, "detail": "missing"}
    if not settings.claude_bin:
        out.append("Claude     NOT FOUND: install or update the Claude app. Horus cannot work unattended without it")
    elif sign_in.get("ok") and hold_active(g["hold"], now) and g["hold"].get("kind") == "signed_out":
        out.append("Claude     REFUSED: " + SIGN_IN_REFUSED[0].upper() + SIGN_IN_REFUSED[1:])
    elif sign_in.get("ok"):
        expires = reader.parse_time(sign_in.get("expires"))
        soon = f"; the sign-in ends {_local(expires, '%d %b %Y')}" if expires and expires - now < timedelta(days=14) else ""
        out.append("Claude     signed in" + soon)
    else:
        out.append("Claude     SIGNED OUT: Horus cannot work unattended. Sign in again with: ~/Horus/intake login")
    if hold_active(g["hold"], now) and g["hold"].get("kind") == "usage_limit":
        until = reader.parse_time(g["hold"].get("until"))
        out.append(f"           The Claude usage limit was reached; Horus waits until {_when(until, now)}")
    elif hold_active(g.get("model_hold"), now):
        mh = g["model_hold"]
        out.append(f"           Runs use {mh.get('fallback')} until {_when(reader.parse_time(mh.get('until')), now)}: the {mh.get('model')} limit was reached")
    mail = _mail_state()
    left = unmatched(7, now)
    if mail.get("error"):
        out.append(f"Mailbox    cannot be read since {_when(reader.parse_time(mail['error'].get('since')), now)}: {mail['error'].get('text')}. Check it with: ~/Horus/check")
    else:
        out.append(f"Mailbox    last read {_ago(reader.parse_time(mail.get('last_check')), now)}" + (f"; {len(left)} email{'s' if len(left) != 1 else ''} left for you this week (listed below)" if left else ""))
    out.append("")

    wide = bool(code) or len(on) <= 3
    shown = on
    if code:
        try:
            target = desk if code.strip().lower() in (frontdesk.CODE.lower(), "frontdesk", "front-desk") else find_engagement(settings.engagements_dir, code)
        except NotFound as exc:
            return "\n".join(out + [str(exc)[0].upper() + str(exc)[1:]]) + "\n"
        shown = [i for i in infos if i["folder"] == target]
    if shown and (code or on):
        if not code:
            out.append(f"ON ({len(on)})")
        for info in shown:
            if info.get("error"):
                out += [f"  {info['folder'].name}", f"    could not be read: {info['error']}"]
            elif info["switch"].get("enabled") is not True:
                out += [f"  {info['view'].code}", "    Now:   " + info["decision"].headline, "    Turn it on with: ~/Horus/autopilot on " + info["view"].code]
            else:
                out += _engagement_lines(info, now, watch, wide)
            out.append("")
    if not code:
        if off:
            out.append(f"OFF ({len(off)}): Horus works on these only when you open them in the Claude app")
            names = [i["view"].code + ("" if i["view"].status == "active" else f" ({i['view'].status})") for i in off]
            line = "  "
            for name in names:
                if len(line) + len(name) > 96:
                    out.append(line.rstrip(", "))
                    line = "  "
                line += name + ", "
            out.append(line.rstrip(", "))
            out.append("  Turn one on with: ~/Horus/autopilot on")
            out.append("")
        broken = [i for i in infos if i.get("error")]
        for info in broken:
            out.append(f"Could not read {info['folder'].name}: {info['error']}")
        if left:
            out.append(f"Emails the autopilot left for you ({len(left)} this week; open the Horus mailbox to read them):")
            for entry in left[-5:]:
                where = f" [{entry.get('engagement')}]" if entry.get("engagement") else ""
                out.append(f"  {_when(reader.parse_time(entry.get('date') or entry.get('seen_at')), now)}  {str(entry.get('from'))[:40]}  \"{str(entry.get('subject'))[:50]}\"{where}: {entry.get('why')}")
            out.append("  To hand one to an engagement, forward it to the Horus mailbox with the engagement code in the subject.")
            out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def render_log(folder: Path, count: int = 12, now: Optional[datetime] = None) -> str:
    """The engagement's wakes, newest last, in words."""
    now = now or _now()
    entries = ledger(folder)
    if not entries:
        return f"The autopilot has never run on {folder.name}.\n"
    ends = {e.get("run"): e for e in entries if e.get("event") == "end"}
    rows = []
    for entry in entries:
        when = _local(reader.parse_time(entry.get("ts")), "%a %d %b %H:%M")
        if entry.get("event") in ("enabled", "disabled"):
            rows.append([f"{when}  autopilot turned {'on' if entry['event'] == 'enabled' else 'off'} by {entry.get('by') or 'the operator'}"])
        elif entry.get("event") == "start":
            end = ends.get(entry.get("run"))
            head = f"{when}  {entry.get('reason'):<11} "
            if not end:
                rows.append([head + "still running" if is_running(folder) and (current_run(folder) or {}).get("run") == entry.get("run") else head + "no ending recorded"])
                continue
            minutes = int(round((end.get("duration_s") or 0) / 60))
            facts = [OUTCOME_LABEL.get(end.get("outcome"), str(end.get("outcome"))), f"{end.get('turns') or 0} turns", f"{minutes} min", "checkpoint written" if end.get("checkpoint") else "no checkpoint"]
            if end.get("denied"):
                facts.append(f"{end['denied']} tool calls refused")
            block = [head + " · ".join(facts)]
            if end.get("result"):
                block.append(" " * 19 + str(end["result"])[:170])
            block.append(" " * 19 + f"details: {ap_dir(folder) / 'runs' / (str(entry.get('run')) + '-summary.md')}")
            rows.append(block)
    shown = rows[-count:]
    out = [f"Autopilot runs on {folder.name} (the last {len(shown)} of {len(rows)} entries, newest last)", ""]
    for block in shown:
        out += block
    out += ["", f"Everything Horus did in a run is in: {ap_dir(folder) / 'runs'}"]
    return "\n".join(out) + "\n"
