"""Free times for a meeting inside working hours.

Defaults follow the Egyptian working week: Sunday to Thursday, 09:00 to 17:00, Cairo time. Every value can be
changed per call. Local times are built with the IANA time-zone database, so a proposal on either side of a
daylight-saving change carries the right UTC moment. Public holidays are not known here: pass them as
`exclude_dates`."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Iterable, Optional, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .errors import CalendarError

DEFAULT_TIMEZONE = "Africa/Cairo"
WEEKDAY_NAMES = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
SUNDAY_TO_THURSDAY = (6, 0, 1, 2, 3)


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, KeyError) as exc:
        raise CalendarError(f"'{name}' is not a time zone this Mac knows.", hint="Use a name such as Africa/Cairo, Asia/Riyadh or Europe/London.", code="bad_timezone") from exc


@dataclass(frozen=True)
class WorkingHours:
    weekdays: tuple[int, ...] = SUNDAY_TO_THURSDAY  # datetime.weekday(): Monday is 0, Sunday is 6
    start: time = time(9, 0)
    end: time = time(17, 0)
    timezone_name: str = DEFAULT_TIMEZONE


def parse_clock(text: str) -> time:
    match = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*", text or "")
    if not match or int(match.group(1)) > 23 or int(match.group(2) or 0) > 59:
        raise CalendarError(f"'{text}' is not a time of day.", hint="Write hours and minutes, for example 09:00 or 16:30.", code="bad_time")
    return time(int(match.group(1)), int(match.group(2) or 0))


def parse_hours(text: str) -> tuple[time, time]:
    """"09:00-17:00" -> (09:00, 17:00)."""
    parts = re.split(r"\s*(?:-|–|to)\s*", (text or "").strip())
    if len(parts) != 2:
        raise CalendarError(f"'{text}' is not a range of working hours.", hint="Write it as 09:00-17:00.", code="bad_time")
    start, end = parse_clock(parts[0]), parse_clock(parts[1])
    if end <= start:
        raise CalendarError("Working hours must end after they start.", hint="Write them as 09:00-17:00.", code="bad_time")
    return start, end


def parse_weekdays(text: str) -> tuple[int, ...]:
    """"sun,mon,tue,wed,thu" -> (6, 0, 1, 2, 3)."""
    days = []
    for item in re.split(r"[,\s]+", (text or "").strip().lower()):
        if not item:
            continue
        if item[:3] not in WEEKDAY_NAMES:
            raise CalendarError(f"'{item}' is not a day of the week.", hint="Use sun, mon, tue, wed, thu, fri, sat separated by commas.", code="bad_time")
        days.append(WEEKDAY_NAMES[item[:3]])
    if not days:
        raise CalendarError("No working day was given.", hint="Use sun, mon, tue, wed, thu, fri, sat separated by commas.", code="bad_time")
    return tuple(dict.fromkeys(days))


def _utc(value: datetime) -> datetime:
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def merge(periods: Iterable[tuple[datetime, datetime]], pad: timedelta = timedelta(0)) -> list[tuple[datetime, datetime]]:
    """Busy periods in UTC, widened by `pad` on both sides, sorted and merged."""
    widened = sorted((_utc(start) - pad, _utc(end) + pad) for start, end in periods if end > start)
    merged: list[tuple[datetime, datetime]] = []
    for start, end in widened:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _free(start: datetime, end: datetime, busy: Sequence[tuple[datetime, datetime]]) -> bool:
    return all(end <= b_start or start >= b_end for b_start, b_end in busy)


def propose(
    busy: Iterable[tuple[datetime, datetime]],
    *,
    duration_min: int,
    earliest: datetime,
    latest: datetime,
    hours: WorkingHours = WorkingHours(),
    count: int = 3,
    step_min: int = 30,
    buffer_min: int = 15,
    exclude_dates: Iterable[date] = (),
    preferred: Sequence[str] = ("10:00", "12:00", "14:00"),
) -> list[dict]:
    """Up to `count` free times of `duration_min` minutes between `earliest` and `latest`, on different days where
    possible and at varied hours. Each is {"start", "end", "timezone"} with timezone-aware local datetimes."""
    tz = zone(hours.timezone_name)
    duration = timedelta(minutes=int(duration_min))
    blocked = merge(busy, timedelta(minutes=buffer_min))
    earliest_utc, latest_utc = _utc(earliest), _utc(latest)
    excluded = set(exclude_dates)
    wished = [parse_clock(p) for p in preferred] or [hours.start]

    def candidates(day: date) -> list[tuple[datetime, datetime]]:
        found = []
        cursor = datetime.combine(day, hours.start)
        closing = datetime.combine(day, hours.end)
        while cursor + duration <= closing:
            start = cursor.replace(tzinfo=tz)
            end = (start.astimezone(timezone.utc) + duration).astimezone(tz)
            if start.astimezone(timezone.utc) >= earliest_utc and end.astimezone(timezone.utc) <= latest_utc:
                found.append((start, end))
            cursor += timedelta(minutes=step_min)
        return found

    days: list[date] = []
    day = earliest_utc.astimezone(tz).date()
    last = latest_utc.astimezone(tz).date()
    while day <= last:
        if day.weekday() in hours.weekdays and day not in excluded:
            days.append(day)
        day += timedelta(days=1)

    chosen: list[tuple[datetime, datetime]] = []

    def taken() -> list[tuple[datetime, datetime]]:
        pad = timedelta(minutes=buffer_min)
        return blocked + [(s.astimezone(timezone.utc) - pad, e.astimezone(timezone.utc) + pad) for s, e in chosen]

    for day in days:  # first pass: one time a day, at varied hours
        if len(chosen) >= count:
            break
        free = [(s, e) for s, e in candidates(day) if _free(s.astimezone(timezone.utc), e.astimezone(timezone.utc), taken())]
        if not free:
            continue
        wish = wished[len(chosen) % len(wished)]
        pick = next(((s, e) for s, e in free if s.time() >= wish), free[0])
        chosen.append(pick)
    for day in days:  # second pass: more times on the same days when the days ran out
        if len(chosen) >= count:
            break
        for start, end in candidates(day):
            if len(chosen) >= count:
                break
            if _free(start.astimezone(timezone.utc), end.astimezone(timezone.utc), taken()):
                chosen.append((start, end))
    chosen.sort(key=lambda pair: pair[0])
    return [{"start": start, "end": end, "timezone": hours.timezone_name} for start, end in chosen]


def timezone_data_ok() -> Optional[str]:
    """None when this Mac's time-zone data knows Egypt's summer time (in force again since 2023); else a sentence."""
    try:
        cairo = ZoneInfo(DEFAULT_TIMEZONE)
    except Exception:
        return "This Mac has no time-zone data for Africa/Cairo. Install the Python package 'tzdata' in the backend environment."
    summer = datetime(2026, 7, 1, 12, 0, tzinfo=cairo).utcoffset()
    winter = datetime(2026, 1, 15, 12, 0, tzinfo=cairo).utcoffset()
    if summer != timedelta(hours=3) or winter != timedelta(hours=2):
        return "This Mac's time-zone data is out of date for Egypt (summer time is missing). Update macOS, or install the Python package 'tzdata' in the backend environment."
    return None
