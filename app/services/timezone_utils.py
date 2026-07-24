"""Time and IANA-timezone helpers.

All weekly capacity is anchored to ISO Monday. Timezone overlap uses stdlib
``zoneinfo`` (IANA database via the ``tzdata`` package), never fixed offsets, so
DST is handled correctly.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.config import settings
from app.models.constants import cert_rank

__all__ = [
    "iso_week_start",
    "get_mondays_between",
    "week_hours_needed",
    "daily_overlap_hours",
    "validate_iana_timezone",
    "cert_level_rank",
]


def iso_week_start(d: date) -> date:
    """Return the Monday of the ISO week containing ``d``."""
    return d - timedelta(days=d.weekday())


def get_mondays_between(start: date, end: date) -> list[date]:
    """List every Monday of the ISO weeks spanned by ``[start, end]`` inclusive."""
    current = iso_week_start(start)
    mondays: list[date] = []
    while current <= end:
        mondays.append(current)
        current += timedelta(days=7)
    return mondays


def week_hours_needed(week_start: date, proj_start: date, proj_end: date, total_hours: float) -> float:
    """Hours falling in a given ISO week, distributing total effort evenly per day.

    The project's total hours are spread across its calendar days; a week receives
    hours proportional to how many project days overlap that week.
    """
    week_end = week_start + timedelta(days=6)
    overlap_start = max(week_start, proj_start)
    overlap_end = min(week_end, proj_end)
    if overlap_start > overlap_end:
        return 0.0
    total_days = max(1, (proj_end - proj_start).days + 1)
    overlap_days = (overlap_end - overlap_start).days + 1
    return float(total_hours) * (overlap_days / total_days)


def validate_iana_timezone(tz_name: str) -> bool:
    try:
        ZoneInfo(tz_name)
        return True
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        return False


def daily_overlap_hours(
    tz1_name: str,
    tz2_name: str,
    work_start: int | None = None,
    work_end: int | None = None,
    on: date | None = None,
) -> float:
    """Overlapping business hours per day between two IANA timezones.

    Both parties keep local business hours ``[work_start, work_end)``. We anchor
    on a concrete date so that ``zoneinfo`` applies the correct UTC offset
    (including DST) for each zone, then intersect the two windows in UTC.
    """
    if work_start is None:
        work_start = settings.WORK_HOURS_START
    if work_end is None:
        work_end = settings.WORK_HOURS_END
    try:
        tz1 = ZoneInfo(tz1_name)
        tz2 = ZoneInfo(tz2_name)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        return 0.0

    d = on or datetime.now(ZoneInfo("UTC")).date()

    def window(tz: ZoneInfo) -> tuple[datetime, datetime]:
        start = datetime.combine(d, time(work_start), tzinfo=tz)
        end = datetime.combine(d, time(0) if work_end == 24 else time(work_end), tzinfo=tz)
        if work_end == 24:
            end = start.replace(hour=0) + timedelta(days=1)
        return start.astimezone(ZoneInfo("UTC")), end.astimezone(ZoneInfo("UTC"))

    start1, end1 = window(tz1)
    start2, end2 = window(tz2)

    overlap_start = max(start1, start2)
    overlap_end = min(end1, end2)
    if overlap_end <= overlap_start:
        return 0.0
    return (overlap_end - overlap_start).total_seconds() / 3600.0


def cert_level_rank(level: str) -> int:
    """Backward-compatible alias for the certification rank lookup."""
    return cert_rank(level)
