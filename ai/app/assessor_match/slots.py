"""When can a whole panel and the candidate meet? Pure code.

A start time is valid when, for EVERY assessor of the panel:
  - it does not touch a declared unavailability;
  - it is at least `buffer` minutes away from each of their existing interviews;
  - they have fewer than `max_per_day` interviews that (local) day;
and the candidate has no interview within `buffer` minutes. Candidate starts are on a `step`-minute grid,
inside working hours, outside lunch, on working days, at least `min_notice` hours from now.

The backend checks the chosen slot again when the evaluator confirms (it is the authority): this is a proposal.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Iterable, Iterator, Optional

from app.calendar_rules import local_zone, overlaps, working_days

from .config import Rules

Interval = tuple[datetime, datetime]


@dataclass
class AssessorCalendar:
    id: str
    busy: list[Interval] = field(default_factory=list)                         # existing interviews
    unavailable: list[tuple[datetime, datetime, str]] = field(default_factory=list)  # (start, end, reason)


def why_busy(cal: AssessorCalendar, start: datetime, end: datetime, rules: Rules) -> Optional[str]:
    """None if this assessor can take [start, end), else a short machine reason."""
    for u0, u1, reason in cal.unavailable:
        if overlaps(start, end, u0, u1):
            return f"unavailable: {reason}" if reason else "unavailable"
    buf = timedelta(minutes=rules.buffer_minutes)
    if any(overlaps(start - buf, end + buf, b0, b1) for b0, b1 in cal.busy):
        return "another interview too close"
    tz = local_zone(rules.timezone)
    day = start.astimezone(tz).date()
    if sum(1 for b0, _ in cal.busy if b0.astimezone(tz).date() == day) >= rules.max_per_day:
        return f"already {rules.max_per_day} interviews that day"
    return None


def candidate_clash(candidate_busy: Iterable[Interval], start: datetime, end: datetime, rules: Rules) -> bool:
    buf = timedelta(minutes=rules.buffer_minutes)
    return any(overlaps(start - buf, end + buf, b0, b1) for b0, b1 in candidate_busy)


def problems(panel: list[AssessorCalendar], candidate_busy: list[Interval], start: datetime, end: datetime,
             rules: Rules) -> list[str]:
    """Everything wrong with one slot for one panel ([] = valid)."""
    out = [f"{cal.id}: {why}" for cal in panel if (why := why_busy(cal, start, end, rules))]
    if candidate_clash(candidate_busy, start, end, rules):
        out.append("candidate: another interview too close")
    return out


def candidate_starts(now: datetime, duration: timedelta, rules: Rules) -> Iterator[datetime]:
    """Every start on the grid, earliest first, as aware datetimes (local zone)."""
    tz = local_zone(rules.timezone)
    earliest = now + timedelta(hours=rules.min_notice_hours)
    step = timedelta(minutes=rules.step_minutes)
    first_day = earliest.astimezone(tz).date()
    for day in working_days(first_day, rules.horizon_days):
        t = datetime.combine(day, rules.day_start, tzinfo=tz)
        close = datetime.combine(day, rules.day_end, tzinfo=tz)
        lunch0 = datetime.combine(day, rules.lunch_start, tzinfo=tz)
        lunch1 = datetime.combine(day, rules.lunch_end, tzinfo=tz)
        while t + duration <= close:
            if t >= earliest and not overlaps(t, t + duration, lunch0, lunch1):
                yield t
            t += step


def panel_slots(panel: list[AssessorCalendar], candidate_busy: list[Interval], duration: timedelta,
                now: datetime, rules: Rules, k: int = 3, skip_days: Iterable = ()) -> list[Interval]:
    """Up to k valid slots for the whole panel, the earliest of each day, on k different days (UTC).
    `skip_days`: local dates already used by other options."""
    used_days = set(skip_days)
    out: list[Interval] = []
    for start in candidate_starts(now, duration, rules):
        if len(out) >= k:
            break
        day = start.date()
        if day in used_days:
            continue
        end = start + duration
        if not problems(panel, candidate_busy, start, end, rules):
            out.append((start.astimezone(timezone.utc), end.astimezone(timezone.utc)))
            used_days.add(day)
    return out
