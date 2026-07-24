"""Cancel and adjust: capacity is released / recomputed correctly."""
from app.models.models import CapacityAllocation, Project, PublishedPlan
from app.services.capacity import (
    CapacityError,
    adjust_project,
    cancel_project,
    publish_plan_atomic,
)
from tests.helpers import make_project, make_talent, one_week


def _alloc_total(db, talent_id, project_id=None):
    q = db.query(CapacityAllocation).filter(CapacityAllocation.talent_id == talent_id)
    if project_id:
        q = q.filter(CapacityAllocation.project_id == project_id)
    return sum(float(a.hours_allocated) for a in q.all())


def test_cancel_releases_capacity(db):
    t = make_talent(db, weekly_capacity_hours=40)
    p = make_project(db, estimated_hours=30, start_offset=7, end_offset=13)
    publish_plan_atomic(db, p.id, t.id)
    db.commit()
    assert _alloc_total(db, t.id) > 0

    cancel_project(db, p.id)
    db.commit()

    assert _alloc_total(db, t.id) == 0
    plan = db.query(PublishedPlan).filter(PublishedPlan.project_id == p.id).first()
    assert plan.status == "released"
    assert plan.release_reason == "project_cancelled"
    assert db.query(Project).get(p.id).status == "cancelled"


def test_cancel_frees_capacity_for_new_publish(db):
    t = make_talent(db, weekly_capacity_hours=40)
    ws, we = one_week(1)
    p1 = make_project(db, name="P1", estimated_hours=40, start_date=ws, end_date=we)
    p2 = make_project(db, name="P2", client_name="Other", estimated_hours=40, start_date=ws, end_date=we)
    publish_plan_atomic(db, p1.id, t.id)
    db.commit()
    # Full week -> p2 cannot be published yet.
    try:
        publish_plan_atomic(db, p2.id, t.id)
        db.commit()
        assert False
    except CapacityError:
        db.rollback()
    # Cancel p1, then p2 fits.
    cancel_project(db, p1.id)
    db.commit()
    publish_plan_atomic(db, p2.id, t.id)
    db.commit()
    assert _alloc_total(db, t.id, p2.id) > 0


def test_adjust_reducing_hours_recomputes_allocation(db):
    t = make_talent(db, weekly_capacity_hours=40)
    p = make_project(db, estimated_hours=40, start_offset=7, end_offset=13)
    publish_plan_atomic(db, p.id, t.id)
    db.commit()
    before = _alloc_total(db, t.id, p.id)
    assert abs(before - 40) < 0.5

    adjust_project(db, p.id, new_hours=20)
    db.commit()
    after = _alloc_total(db, t.id, p.id)
    assert abs(after - 20) < 0.5


def test_adjust_extending_dates_adds_weeks(db):
    t = make_talent(db, weekly_capacity_hours=40)
    p = make_project(db, estimated_hours=20, start_offset=7, end_offset=13)  # 1 week
    publish_plan_atomic(db, p.id, t.id)
    db.commit()
    weeks_before = db.query(CapacityAllocation).filter(CapacityAllocation.project_id == p.id).count()

    # Extend the project span by ~2 weeks.
    from datetime import timedelta
    adjust_project(db, p.id, new_end=p.start_date + timedelta(days=20))
    db.commit()
    weeks_after = db.query(CapacityAllocation).filter(CapacityAllocation.project_id == p.id).count()
    assert weeks_after > weeks_before


def test_adjust_overload_rejected(db):
    t = make_talent(db, weekly_capacity_hours=40)
    ws, we = one_week(1)
    p1 = make_project(db, name="P1", estimated_hours=20, start_date=ws, end_date=we)
    p2 = make_project(db, name="P2", client_name="Other", estimated_hours=20, start_date=ws, end_date=we)
    publish_plan_atomic(db, p1.id, t.id)
    publish_plan_atomic(db, p2.id, t.id)
    db.commit()
    # Now bump p1 to 30h in the same single week: 30 + 20 > 40 -> reject.
    try:
        adjust_project(db, p1.id, new_hours=30)
        db.commit()
        assert False, "expected CapacityError"
    except CapacityError as e:
        db.rollback()
        assert "overload" in str(e)
