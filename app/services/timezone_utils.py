from datetime import date, datetime, time, timedelta
from typing import Optional
import pytz

WORK_HOURS_START = 9
WORK_HOURS_END = 18
WORK_WEEKDAYS = {0, 1, 2, 3, 4}


def get_mondays_between(start: date, end: date) -> list[date]:
    days_to_monday = (start.weekday()) % 7
    first_monday = start - timedelta(days=days_to_monday)
    mondays = []
    current = first_monday
    while current <= end:
        mondays.append(current)
        current += timedelta(days=7)
    return mondays


def iso_week_start(d: date) -> date:
    days_to_monday = d.weekday() % 7
    return d - timedelta(days=days_to_monday)


def daily_overlap_hours(tz1_name: str, tz2_name: str, work_start: int = WORK_HOURS_START, work_end: int = WORK_HOURS_END) -> float:
    try:
        tz1 = pytz.timezone(tz1_name)
        tz2 = pytz.timezone(tz2_name)
    except pytz.exceptions.UnknownTimeZoneError:
        return 0.0

    now_utc = datetime.now(pytz.UTC)
    d = now_utc.date()

    start_local_1 = tz1.localize(datetime.combine(d, time(work_start, 0)))
    end_local_1 = tz1.localize(datetime.combine(d, time(work_end, 0)))

    start_local_2 = tz2.localize(datetime.combine(d, time(work_start, 0)))
    end_local_2 = tz2.localize(datetime.combine(d, time(work_end, 0)))

    start_utc_1 = start_local_1.astimezone(pytz.UTC)
    end_utc_1 = end_local_1.astimezone(pytz.UTC)
    start_utc_2 = start_local_2.astimezone(pytz.UTC)
    end_utc_2 = end_local_2.astimezone(pytz.UTC)

    overlap_start = max(start_utc_1, start_utc_2)
    overlap_end = min(end_utc_1, end_utc_2)

    if overlap_end <= overlap_start:
        return 0.0

    delta = overlap_end - overlap_start
    return delta.total_seconds() / 3600.0


def week_hours_needed(week_start: date, proj_start: date, proj_end: date, total_hours: float) -> float:
    week_end = week_start + timedelta(days=6)
    overlap_start = max(week_start, proj_start)
    overlap_end = min(week_end, proj_end)
    if overlap_start > overlap_end:
        return 0.0
    total_days = max(1, (proj_end - proj_start).days + 1)
    overlap_days = (overlap_end - overlap_start).days + 1
    return total_hours * (overlap_days / total_days)


def cert_level_rank(level: str) -> int:
    ranks = {"none": 0, "basic": 1, "professional": 2, "expert": 3, "master": 4}
    return ranks.get(level.lower(), 0)


def validate_iana_timezone(tz_name: str) -> bool:
    try:
        pytz.timezone(tz_name)
        return True
    except pytz.exceptions.UnknownTimeZoneError:
        return False
