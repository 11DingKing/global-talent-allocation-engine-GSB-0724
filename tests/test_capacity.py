"""Cross-week capacity: multi-week distribution and per-week over-allocation limits."""
from app.models.models import CapacityAllocation, PublishedPlan
from app.services.capacity import CapacityError, publish_plan_atomic
from app.services.timezone_utils import get_mondays_between
from tests.helpers import make_project, make_talent, one_week


def _weeks(db, talent_id):
    return {
        a.week_start: float(a.hours_allocated)
        for a in db.query(CapacityAllocation).filter(CapacityAllocation.talent_id == talent_id).all()
    }


def test_publish_spreads_hours_across_weeks(db):
    t = make_talent(db, weekly_capacity_hours=40)
    # 4-week span, 80 hours -> ~20h/week.
    p = make_project(db, estimated_hours=80, start_offset=7, end_offset=34)
    plan = publish_plan_atomic(db, p.id, t.id)
    db.commit()
    allocs = _weeks(db, t.id)
    assert len(allocs) == len(get_mondays_between(p.start_date, p.end_date))
    assert abs(sum(allocs.values()) - 80) < 0.5
    assert plan.status == "active"


def test_same_talent_two_projects_same_week_within_capacity(db):
    t = make_talent(db, weekly_capacity_hours=40)
    ws, we = one_week(1)
    p1 = make_project(db, name="P1", estimated_hours=14, start_date=ws, end_date=we)
    p2 = make_project(db, name="P2", client_name="Other Co", estimated_hours=14, start_date=ws, end_date=we)
    publish_plan_atomic(db, p1.id, t.id)
    publish_plan_atomic(db, p2.id, t.id)
    db.commit()
    allocs = _weeks(db, t.id)
    assert sum(allocs.values()) <= 40


def test_same_talent_overbook_single_week_rejected(db):
    t = make_talent(db, weekly_capacity_hours=40)
    ws, we = one_week(1)
    p1 = make_project(db, name="P1", estimated_hours=30, start_date=ws, end_date=we)
    p2 = make_project(db, name="P2", client_name="Other Co", estimated_hours=30, start_date=ws, end_date=we)
    publish_plan_atomic(db, p1.id, t.id)
    db.commit()
    try:
        publish_plan_atomic(db, p2.id, t.id)
        db.commit()
        assert False, "expected CapacityError"
    except CapacityError as e:
        db.rollback()
        assert "insufficient capacity" in str(e)


def test_overbook_only_blocks_overlapping_week(db):
    """A talent fully booked in one week can still take a project in a different week."""
    t = make_talent(db, weekly_capacity_hours=40)
    ws1, we1 = one_week(1)
    ws3, we3 = one_week(3)
    p1 = make_project(db, name="P1", estimated_hours=40, start_date=ws1, end_date=we1)   # week A
    p2 = make_project(db, name="P2", client_name="Other Co", estimated_hours=40, start_date=ws3, end_date=we3)  # week C
    publish_plan_atomic(db, p1.id, t.id)
    publish_plan_atomic(db, p2.id, t.id)  # different week -> ok
    db.commit()
    assert db.query(PublishedPlan).filter(PublishedPlan.talent_id == t.id, PublishedPlan.status == "active").count() == 2
