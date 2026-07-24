from datetime import date, timedelta

import pytest

from app.models.allocation import Allocation
from app.services.capacity import (
    CapacityError,
    book_allocation,
    get_active_allocations_for_talent,
    get_talent_calendar,
    sum_weekly_allocated,
)
from app.services.timeutil import distribute_hours_by_week, iso_week_key


def test_book_within_capacity(talent_factory, project_factory, db_session):
    t = talent_factory(weekly_capacity_hours=40)
    p = project_factory(start_date=date(2026, 7, 20), end_date=date(2026, 7, 26), estimated_hours=20)
    alloc = book_allocation(
        db_session,
        talent_id=t.id, project_id=p.id,
        start_date=p.start_date, end_date=p.end_date, total_hours=20,
    )
    db_session.commit()
    assert alloc.status == "active"
    assert abs(alloc.total_hours - 20) < 0.01


def test_book_over_capacity_raises(talent_factory, project_factory, db_session):
    t = talent_factory(weekly_capacity_hours=10)
    p = project_factory(start_date=date(2026, 7, 20), end_date=date(2026, 7, 26), estimated_hours=40)
    with pytest.raises(CapacityError) as ei:
        book_allocation(
            db_session,
            talent_id=t.id, project_id=p.id,
            start_date=p.start_date, end_date=p.end_date, total_hours=40,
        )
    assert ei.value.week == iso_week_key(date(2026, 7, 20))
    db_session.rollback()


def test_cross_week_accumulation(talent_factory, project_factory, db_session):
    """Two consecutive single-week bookings should each fit; a third in the same week must fail."""
    t = talent_factory(weekly_capacity_hours=40)
    p1 = project_factory(start_date=date(2026, 7, 20), end_date=date(2026, 7, 26), estimated_hours=30)
    p2 = project_factory(start_date=date(2026, 7, 27), end_date=date(2026, 8, 2), estimated_hours=30)
    a1 = book_allocation(db_session, talent_id=t.id, project_id=p1.id,
                         start_date=p1.start_date, end_date=p1.end_date, total_hours=30)
    a2 = book_allocation(db_session, talent_id=t.id, project_id=p2.id,
                         start_date=p2.start_date, end_date=p2.end_date, total_hours=30)
    db_session.commit()
    assert a1.status == "active"
    assert a2.status == "active"
    p3 = project_factory(start_date=date(2026, 7, 22), end_date=date(2026, 7, 25), estimated_hours=20)
    with pytest.raises(CapacityError):
        book_allocation(db_session, talent_id=t.id, project_id=p3.id,
                        start_date=p3.start_date, end_date=p3.end_date, total_hours=20)
    db_session.rollback()


def test_no_natural_week_exceeds_capacity(talent_factory, project_factory, db_session):
    """Two overlapping projects must not push any single ISO week over capacity."""
    t = talent_factory(weekly_capacity_hours=40)
    p1 = project_factory(start_date=date(2026, 7, 20), end_date=date(2026, 8, 2), estimated_hours=60)
    a1 = book_allocation(db_session, talent_id=t.id, project_id=p1.id,
                         start_date=p1.start_date, end_date=p1.end_date, total_hours=60)
    db_session.commit()
    # p1 uses 30h per week across 2 weeks
    used = sum_weekly_allocated(get_active_allocations_for_talent(db_session, t.id))
    for wk, hrs in used.items():
        assert hrs <= 40.0 + 1e-6
    # second project adding 15h per week should be fine
    p2 = project_factory(start_date=date(2026, 7, 20), end_date=date(2026, 8, 2), estimated_hours=20)
    a2 = book_allocation(db_session, talent_id=t.id, project_id=p2.id,
                         start_date=p2.start_date, end_date=p2.end_date, total_hours=20)
    db_session.commit()
    assert a2.status == "active"
    used2 = sum_weekly_allocated(get_active_allocations_for_talent(db_session, t.id))
    for wk, hrs in used2.items():
        assert hrs <= 40.0 + 1e-6


def test_calendar_reflects_allocations(talent_factory, project_factory, db_session):
    t = talent_factory(weekly_capacity_hours=40)
    p = project_factory(start_date=date(2026, 7, 20), end_date=date(2026, 7, 26), estimated_hours=20)
    book_allocation(db_session, talent_id=t.id, project_id=p.id,
                    start_date=p.start_date, end_date=p.end_date, total_hours=20)
    db_session.commit()
    from app.models.talent import Talent
    talent = db_session.get(Talent, t.id)
    entries = get_talent_calendar(db_session, talent,
                                  start=date(2026, 7, 20), end=date(2026, 7, 26))
    wk = iso_week_key(date(2026, 7, 20))
    entry = next(e for e in entries if e["week"] == wk)
    assert entry["allocated_hours"] == 20.0
    assert entry["available_hours"] == 20.0
