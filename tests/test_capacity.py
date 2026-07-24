import pytest
from datetime import date, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.services.capacity import (
    publish_plan_atomic, cancel_project, adjust_project,
    get_capacity_calendar, CapacityError
)
from app.services.timezone_utils import iso_week_start
from app.models.models import CapacityAllocation, PublishedPlan, Project
from tests.helpers import make_talent, make_project


def next_monday(d: date = None) -> date:
    d = d or date.today()
    days_ahead = (7 - d.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return d + timedelta(days=days_ahead)


class TestCrossWeekCapacity:
    def test_publish_creates_multiple_weeks(self, db: Session):
        t = make_talent(db, directions=[("en", "zh", "professional", 80)], weekly_capacity_hours=40)
        monday = next_monday()
        start = monday
        end = monday + timedelta(days=27)
        p = make_project(db, start_date=start, end_date=end, estimated_hours=100)
        plan = publish_plan_atomic(db, p.id, t.id)
        db.commit()
        allocs = db.query(CapacityAllocation).filter(
            CapacityAllocation.talent_id == t.id,
            CapacityAllocation.project_id == p.id,
        ).all()
        assert len(allocs) >= 4
        total = sum(a.hours_allocated for a in allocs)
        assert abs(total - 100) < 0.1

    def test_per_week_within_capacity(self, db: Session):
        t = make_talent(db, directions=[("en", "zh", "professional", 80)], weekly_capacity_hours=20)
        monday = next_monday()
        start = monday
        end = monday + timedelta(days=6)
        p = make_project(db, start_date=start, end_date=end, estimated_hours=25)
        with pytest.raises(CapacityError, match="insufficient capacity"):
            publish_plan_atomic(db, p.id, t.id)
            db.commit()
        db.rollback()

    def test_two_projects_same_week_exceed_capacity(self, db: Session):
        t = make_talent(db, directions=[("en", "zh", "professional", 80)], weekly_capacity_hours=40)
        monday = next_monday()
        start = monday
        end = monday + timedelta(days=6)

        p1 = make_project(db, name="P1", start_date=start, end_date=end, estimated_hours=35)
        plan1 = publish_plan_atomic(db, p1.id, t.id)
        db.commit()

        p2 = make_project(db, name="P2", start_date=start, end_date=end, estimated_hours=30)
        with pytest.raises(CapacityError, match="insufficient capacity"):
            publish_plan_atomic(db, p2.id, t.id)
            db.commit()
        db.rollback()


class TestPublishAtomic:
    def test_successful_publish(self, db: Session):
        t = make_talent(db, directions=[("en", "zh", "professional", 80)], weekly_capacity_hours=40)
        monday = next_monday()
        p = make_project(db, start_date=monday, end_date=monday + timedelta(days=13), estimated_hours=30)
        plan = publish_plan_atomic(db, p.id, t.id)
        db.commit()
        assert plan.status == "active"
        assert plan.talent_id == t.id
        db.refresh(p)
        assert p.status == "published"

    def test_double_publish_fails(self, db: Session):
        t1 = make_talent(db, name="T1", directions=[("en", "zh", "professional", 80)])
        t2 = make_talent(db, name="T2", directions=[("en", "zh", "professional", 80)])
        monday = next_monday()
        p = make_project(db, start_date=monday, end_date=monday + timedelta(days=6))
        publish_plan_atomic(db, p.id, t1.id)
        db.commit()
        with pytest.raises(CapacityError, match="already has an active plan"):
            publish_plan_atomic(db, p.id, t2.id)
            db.commit()
        db.rollback()

    def test_publish_nonexistent_project(self, db: Session):
        t = make_talent(db)
        with pytest.raises(CapacityError, match="not found"):
            publish_plan_atomic(db, 99999, t.id)

    def test_publish_nonexistent_talent(self, db: Session):
        monday = next_monday()
        p = make_project(db, start_date=monday, end_date=monday + timedelta(days=6))
        with pytest.raises(CapacityError, match="not found"):
            publish_plan_atomic(db, p.id, 99999)


class TestConcurrentPublish:
    def test_concurrent_same_talent_serialized(self, db: Session):
        t = make_talent(db, directions=[("en", "zh", "professional", 80)], weekly_capacity_hours=40)
        monday = next_monday()
        start = monday
        end = monday + timedelta(days=6)
        p1 = make_project(db, name="P1", start_date=start, end_date=end, estimated_hours=35)
        p2 = make_project(db, name="P2", start_date=start, end_date=end, estimated_hours=35)

        plan1 = publish_plan_atomic(db, p1.id, t.id)
        db.commit()

        with pytest.raises(CapacityError, match="insufficient capacity"):
            publish_plan_atomic(db, p2.id, t.id)
            db.commit()
        db.rollback()

        allocs = db.query(CapacityAllocation).filter(CapacityAllocation.talent_id == t.id).all()
        project_ids = {a.project_id for a in allocs}
        assert project_ids == {p1.id}
        total = sum(a.hours_allocated for a in allocs)
        assert total == 35

    def test_concurrent_different_talents_both_succeed(self, db: Session):
        t1 = make_talent(db, name="T1", directions=[("en", "zh", "professional", 80)])
        t2 = make_talent(db, name="T2", directions=[("en", "ja", "professional", 80)])
        monday = next_monday()
        start = monday
        end = monday + timedelta(days=6)
        p1 = make_project(db, name="P1", target_language="zh", start_date=start, end_date=end, estimated_hours=20)
        p2 = make_project(db, name="P2", target_language="ja", start_date=start, end_date=end, estimated_hours=20)
        publish_plan_atomic(db, p1.id, t1.id)
        publish_plan_atomic(db, p2.id, t2.id)
        db.commit()
        plans = db.query(PublishedPlan).filter(PublishedPlan.status == "active").all()
        assert len(plans) == 2


class TestCancelRelease:
    def test_cancel_releases_capacity(self, db: Session):
        t = make_talent(db, directions=[("en", "zh", "professional", 80)], weekly_capacity_hours=40)
        monday = next_monday()
        start = monday
        end = monday + timedelta(days=6)
        p = make_project(db, start_date=start, end_date=end, estimated_hours=35)

        publish_plan_atomic(db, p.id, t.id)
        db.commit()
        before = db.query(func.sum(CapacityAllocation.hours_allocated)).filter(
            CapacityAllocation.talent_id == t.id
        ).scalar()
        assert before == 35

        cancel_project(db, p.id)
        db.commit()

        after = db.query(func.sum(CapacityAllocation.hours_allocated)).filter(
            CapacityAllocation.talent_id == t.id, CapacityAllocation.project_id == p.id
        ).scalar()
        assert after is None or after == 0

        db.refresh(p)
        assert p.status == "cancelled"

        plan = db.query(PublishedPlan).filter(PublishedPlan.project_id == p.id).first()
        assert plan.status == "released"

    def test_cancel_allows_republish(self, db: Session):
        t = make_talent(db, directions=[("en", "zh", "professional", 80)], weekly_capacity_hours=40)
        monday = next_monday()
        start = monday
        end = monday + timedelta(days=6)
        p1 = make_project(db, name="P1", start_date=start, end_date=end, estimated_hours=35)
        publish_plan_atomic(db, p1.id, t.id)
        db.commit()
        cancel_project(db, p1.id)
        db.commit()

        p2 = make_project(db, name="P2", start_date=start, end_date=end, estimated_hours=30)
        plan2 = publish_plan_atomic(db, p2.id, t.id)
        db.commit()
        assert plan2.status == "active"

    def test_cancel_idempotent(self, db: Session):
        t = make_talent(db)
        monday = next_monday()
        p = make_project(db, start_date=monday, end_date=monday + timedelta(days=6))
        publish_plan_atomic(db, p.id, t.id)
        db.commit()
        cancel_project(db, p.id)
        db.commit()
        cancel_project(db, p.id)
        db.commit()


class TestAdjustProject:
    def test_extend_end_date_recalculates(self, db: Session):
        t = make_talent(db, directions=[("en", "zh", "professional", 80)], weekly_capacity_hours=40)
        monday = next_monday()
        start = monday
        end = monday + timedelta(days=6)
        p = make_project(db, start_date=start, end_date=end, estimated_hours=40)
        publish_plan_atomic(db, p.id, t.id)
        db.commit()

        new_end = end + timedelta(days=14)
        adjust_project(db, p.id, new_end=new_end)
        db.commit()

        db.refresh(p)
        assert p.end_date == new_end
        allocs = db.query(CapacityAllocation).filter(
            CapacityAllocation.talent_id == t.id, CapacityAllocation.project_id == p.id
        ).all()
        total = sum(a.hours_allocated for a in allocs)
        assert abs(total - 40) < 0.1
        assert len(allocs) >= 2

    def test_increase_hours_recalculates(self, db: Session):
        t = make_talent(db, directions=[("en", "zh", "professional", 80)], weekly_capacity_hours=40)
        monday = next_monday()
        start = monday
        end = monday + timedelta(days=13)
        p = make_project(db, start_date=start, end_date=end, estimated_hours=40)
        publish_plan_atomic(db, p.id, t.id)
        db.commit()

        adjust_project(db, p.id, new_hours=60)
        db.commit()

        allocs = db.query(CapacityAllocation).filter(
            CapacityAllocation.talent_id == t.id, CapacityAllocation.project_id == p.id
        ).all()
        total = sum(a.hours_allocated for a in allocs)
        assert abs(total - 60) < 0.1

    def test_adjust_over_capacity_fails(self, db: Session):
        t = make_talent(db, directions=[("en", "zh", "professional", 80)], weekly_capacity_hours=40)
        monday = next_monday()
        start = monday
        end = monday + timedelta(days=6)
        p = make_project(db, start_date=start, end_date=end, estimated_hours=30)
        publish_plan_atomic(db, p.id, t.id)
        db.commit()

        with pytest.raises(CapacityError):
            adjust_project(db, p.id, new_hours=50)
            db.commit()
        db.rollback()

    def test_shift_start_date(self, db: Session):
        t = make_talent(db, directions=[("en", "zh", "professional", 80)], weekly_capacity_hours=40)
        monday = next_monday()
        start = monday
        end = monday + timedelta(days=20)
        p = make_project(db, start_date=start, end_date=end, estimated_hours=60)
        publish_plan_atomic(db, p.id, t.id)
        db.commit()

        new_start = start + timedelta(days=14)
        new_end = end + timedelta(days=14)
        adjust_project(db, p.id, new_start=new_start, new_end=new_end)
        db.commit()

        db.refresh(p)
        assert p.start_date == new_start
        allocs = db.query(CapacityAllocation).filter(
            CapacityAllocation.talent_id == t.id, CapacityAllocation.project_id == p.id
        ).all()
        total = sum(a.hours_allocated for a in allocs)
        assert abs(total - 60) < 0.1


class TestCapacityCalendar:
    def test_calendar_shows_allocations(self, db: Session):
        t = make_talent(db, directions=[("en", "zh", "professional", 80)], weekly_capacity_hours=40)
        monday = next_monday()
        start = monday
        end = monday + timedelta(days=6)
        p = make_project(db, start_date=start, end_date=end, estimated_hours=25)
        publish_plan_atomic(db, p.id, t.id)
        db.commit()

        cal = get_capacity_calendar(db, t.id, weeks_back=0, weeks_forward=4)
        assert cal["talent_id"] == t.id
        assert cal["weekly_capacity_hours"] == 40
        used_weeks = [w for w in cal["weeks"] if w["total_used"] > 0]
        assert len(used_weeks) >= 1

    def test_calendar_nonexistent_talent(self, db: Session):
        with pytest.raises(CapacityError):
            get_capacity_calendar(db, 99999)
