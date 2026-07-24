from datetime import date, timedelta

from app.models.allocation import Allocation
from app.models.project import Project
from app.services.capacity import get_active_allocations_for_talent
from app.services.plans import (
    adjust_project,
    cancel_allocation_api,
    cancel_project,
    publish_plan,
)


def _book(db, project, talent, hours):
    return publish_plan(
        db, project_id=project.id,
        allocations=[{"talent_id": talent.id, "total_hours": hours}],
    )


def test_cancel_project_releases_capacity(talent_factory, project_factory, db_session):
    t = talent_factory(weekly_capacity_hours=40)
    p = project_factory(
        start_date=date(2026, 7, 20), end_date=date(2026, 7, 26), estimated_hours=40
    )
    _book(db_session, p, t, 40)
    db_session.commit()
    assert len(get_active_allocations_for_talent(db_session, t.id)) == 1
    cancel_project(db_session, p.id, reason="client_cancelled")
    db_session.commit()
    active = get_active_allocations_for_talent(db_session, t.id)
    assert active == []
    proj = db_session.get(Project, p.id)
    assert proj.status == "cancelled"


def test_cancel_single_allocation_releases_capacity(talent_factory, project_factory, db_session):
    t = talent_factory(weekly_capacity_hours=40)
    p1 = project_factory(name="P1", start_date=date(2026, 7, 20), end_date=date(2026, 7, 26), estimated_hours=20)
    p2 = project_factory(name="P2", start_date=date(2026, 7, 20), end_date=date(2026, 7, 26), estimated_hours=20,
                         client_id="c2")
    _book(db_session, p1, t, 20)
    db_session.commit()
    _book(db_session, p2, t, 20)
    db_session.commit()
    allocs = get_active_allocations_for_talent(db_session, t.id)
    assert len(allocs) == 2
    a1 = next(a for a in allocs if a.project_id == p1.id)
    cancel_allocation_api(db_session, a1.id, reason="pm_decision")
    db_session.commit()
    active = get_active_allocations_for_talent(db_session, t.id)
    assert len(active) == 1
    assert active[0].project_id == p2.id


def test_adjust_project_hours_recalculates(talent_factory, project_factory, db_session):
    t = talent_factory(weekly_capacity_hours=40)
    p = project_factory(
        start_date=date(2026, 7, 20), end_date=date(2026, 8, 2), estimated_hours=40
    )
    _book(db_session, p, t, 40)
    db_session.commit()
    result = adjust_project(db_session, p.id, estimated_hours=20)
    db_session.commit()
    allocs = get_active_allocations_for_talent(db_session, t.id)
    assert len(allocs) == 1
    assert abs(allocs[0].total_hours - 20) < 0.1


def test_adjust_project_extend_dates(talent_factory, project_factory, db_session):
    t = talent_factory(weekly_capacity_hours=40)
    p = project_factory(
        start_date=date(2026, 7, 20), end_date=date(2026, 7, 26), estimated_hours=40
    )
    _book(db_session, p, t, 40)
    db_session.commit()
    new_end = date(2026, 8, 9)
    result = adjust_project(db_session, p.id, end_date=new_end, estimated_hours=80)
    db_session.commit()
    allocs = get_active_allocations_for_talent(db_session, t.id)
    assert len(allocs) == 1
    assert allocs[0].end_date == new_end


def test_adjust_overflow_cancels_allocation(talent_factory, project_factory, db_session):
    """If adjustment pushes a talent over capacity, that allocation is cancelled (flagged for re-match)."""
    t = talent_factory(weekly_capacity_hours=40)
    p1 = project_factory(name="P1", start_date=date(2026, 7, 20), end_date=date(2026, 7, 26), estimated_hours=30)
    p2 = project_factory(name="P2", start_date=date(2026, 7, 20), end_date=date(2026, 7, 26), estimated_hours=20,
                         client_id="c2")
    _book(db_session, p1, t, 30)
    db_session.commit()
    _book(db_session, p2, t, 10)
    db_session.commit()
    result = adjust_project(db_session, p2.id, estimated_hours=30)
    db_session.commit()
    allocation_results = result["allocation_results"]
    assert any(r["status"] == "cancelled" for r in allocation_results)
