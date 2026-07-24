from datetime import date

from app.services.timeutil import (
    average_daily_overlap,
    daily_overlap_hours,
    distribute_hours_by_week,
    iso_week_key,
    weeks_in_range,
)


def test_shanghai_london_overlap():
    # Shanghai UTC+8, London UTC+0 (or +1 in summer)
    # Shanghai 9-17 local = 1-9 UTC; London 9-17 local = 9-17 UTC
    # Overlap ~ 0-1 hour depending on DST
    overlap = daily_overlap_hours("Asia/Shanghai", "Europe/London", date(2026, 3, 2))
    assert 0.0 <= overlap <= 2.0


def test_shanghai_newyork_overlap_small():
    overlap = daily_overlap_hours("Asia/Shanghai", "America/New_York", date(2026, 3, 2))
    assert overlap < 4.0


def test_identical_timezone_full_overlap():
    overlap = daily_overlap_hours("Asia/Shanghai", "Asia/Shanghai", date(2026, 3, 2))
    assert overlap == 8.0


def test_distribute_hours_cross_week_boundary():
    # Mon 2026-07-20 to Sun 2026-07-26 is one week
    # then next week starts 2026-07-27
    start = date(2026, 7, 20)
    end = date(2026, 8, 2)  # spans two ISO weeks
    weekly = distribute_hours_by_week(start, end, 140.0)  # 14 days * 10 hours
    assert iso_week_key(date(2026, 7, 20)) in weekly
    assert iso_week_key(date(2026, 7, 27)) in weekly
    # First week has 7 days (7*10=70), second week 7 days (7*10=70)
    assert abs(weekly[iso_week_key(date(2026, 7, 20))] - 70.0) < 0.01
    assert abs(weekly[iso_week_key(date(2026, 7, 27))] - 70.0) < 0.01


def test_partial_week_distribution():
    # Wed to Sun = 5 days in first partial week
    start = date(2026, 7, 22)  # Wed
    end = date(2026, 7, 28)    # Tue (next week)
    weekly = distribute_hours_by_week(start, end, 70.0)  # 7 days * 10
    first_week = iso_week_key(date(2026, 7, 22))
    second_week = iso_week_key(date(2026, 7, 27))
    assert abs(weekly[first_week] - 50.0) < 0.01  # 5 days * 10
    assert abs(weekly[second_week] - 20.0) < 0.01  # 2 days * 10


def test_weeks_in_range_unique():
    weeks = weeks_in_range(date(2026, 7, 22), date(2026, 8, 5))
    assert len(weeks) == len(set(weeks))


def test_average_daily_overlap_two_weeks():
    avg = average_daily_overlap("Asia/Shanghai", "Asia/Shanghai", date(2026, 7, 1), date(2026, 7, 14))
    assert avg == 8.0


def test_shanghai_tokyo_overlap_seven_hours():
    avg = average_daily_overlap("Asia/Shanghai", "Asia/Tokyo", date(2026, 7, 1), date(2026, 7, 14))
    assert avg == 7.0
