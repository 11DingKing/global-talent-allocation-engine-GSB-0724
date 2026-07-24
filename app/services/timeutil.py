from datetime import date, datetime, time, timedelta
from typing import Dict, Iterable
from zoneinfo import ZoneInfo


def iso_week_key(d: date) -> str:
    iso_year, iso_week, _ = d.isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def week_start_for_key(key: str) -> date:
    year_str, week_str = key.split("-W")
    return date.fromisocalendar(int(year_str), int(week_str), 1)


def week_end_for_key(key: str) -> date:
    return week_start_for_key(key) + timedelta(days=6)


def daterange(start: date, end: date) -> Iterable[date]:
    for n in range((end - start).days + 1):
        yield start + timedelta(days=n)


def distribute_hours_by_week(start: date, end: date, total_hours: float) -> Dict[str, float]:
    if end < start or total_hours <= 0:
        return {}
    days = (end - start).days + 1
    per_day = total_hours / days
    weekly: Dict[str, float] = {}
    for d in daterange(start, end):
        k = iso_week_key(d)
        weekly[k] = weekly.get(k, 0.0) + per_day
    return {k: round(v, 4) for k, v in weekly.items()}


def weeks_in_range(start: date, end: date) -> list[str]:
    seen: list[str] = []
    for d in daterange(start, end):
        k = iso_week_key(d)
        if not seen or seen[-1] != k:
            seen.append(k)
    return seen


def utc_offset_hours(tz_name: str, on_date: date | None = None) -> float:
    tz = ZoneInfo(tz_name)
    ref = datetime.combine(on_date or date.today(), time(12, 0), tzinfo=tz)
    return -ref.utcoffset().total_seconds() / 3600.0


def working_window_utc(tz_name: str, on_date: date, start_hour: int = 9, end_hour: int = 17) -> tuple[float, float]:
    offset = utc_offset_hours(tz_name, on_date)
    return start_hour - offset, end_hour - offset


def _overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    return max(0.0, min(a_end, b_end) - max(a_start, b_start))


def daily_overlap_hours(talent_tz: str, project_tz: str, on_date: date) -> float:
    t_win = working_window_utc(talent_tz, on_date)
    p_win = working_window_utc(project_tz, on_date)
    direct = _overlap(t_win[0], t_win[1], p_win[0], p_win[1])
    wrapped = _overlap(t_win[0] + 24, t_win[1] + 24, p_win[0], p_win[1]) + _overlap(
        t_win[0] - 24, t_win[1] - 24, p_win[0], p_win[1]
    )
    return min(8.0, direct + wrapped)


def average_daily_overlap(talent_tz: str, project_tz: str, start: date, end: date) -> float:
    total = 0.0
    n = 0
    for d in daterange(start, end):
        total += daily_overlap_hours(talent_tz, project_tz, d)
        n += 1
    return total / n if n else 0.0
