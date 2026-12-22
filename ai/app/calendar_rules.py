"""Calendar facts shared by the scheduling agent (app.assistant) and the assessor matcher (app.assessor_match).

Pure code. Algeria: working days Sunday..Thursday, Africa/Algiers time (UTC+1 all year, no daylight saving).
"""
from datetime import date, datetime, timedelta, timezone, tzinfo

WORKDAYS = {6, 0, 1, 2, 3}          # Python weekday(): Sunday=6, Monday=0 .. Thursday=3
HORIZON_DAYS = 10                   # working days searched before giving up


def local_zone(name: str = "Africa/Algiers") -> tzinfo:
    """The named zone; a fixed UTC+1 if the tz database is missing (Windows without the tzdata package)."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        return timezone(timedelta(hours=1), "UTC+01")


def working_days(start: date, n: int = HORIZON_DAYS, workdays: set[int] = WORKDAYS) -> list[date]:
    """The first n working days from `start` (included)."""
    days, d = [], start
    while len(days) < n:
        if d.weekday() in workdays:
            days.append(d)
        d += timedelta(days=1)
    return days


def overlaps(a0: datetime, a1: datetime, b0: datetime, b1: datetime) -> bool:
    """Half-open intervals [a0, a1) and [b0, b1) share some time."""
    return a0 < b1 and b0 < a1
