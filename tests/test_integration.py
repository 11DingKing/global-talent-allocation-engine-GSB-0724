import pytest
import threading
import time
from datetime import date, timedelta

from app.models.models import (
    Talent, TalentLanguageDirection, TalentDomain, TalentBlockedClient,
    Project, CapacityAllocation, MatchTask, PublishedPlan, AuditLog,
)
from app.services.matching import run_matching
from app.services.capacity import publish_plan_atomic, cancel_project, adjust_project, CapacityError
from tests.helpers import make_talent, make_project


pytestmark = pytest.mark.integration


def next_monday(d: date = None) -> date:
    if d is None:
        d = date.today()
    days_ahead = (7 - d.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return d + timedelta(days=days_ahead)


class TestPostgresHardFilters:
    def test_language_direction_filter_pg(self, pg_db):
        make_talent(
            pg_db, name="EnZh Translator",
            directions=[("en", "zh", "professional", 80)],
            timezone="Asia/Shanghai", hourly_rate_cents=20000, weekly_capacity_hours=40,
        )
        make_talent(
            pg_db, name="JaZh Translator",
            directions=[("ja", "zh", "professional", 80)],
            timezone="Asia/Shanghai", hourly_rate_cents=20000, weekly_capacity_hours=40,
        )
        p = make_project(pg_db, source_language="en", target_language="zh",
                         min_certification_level="professional", budget_cents=5000000,
                         start_date=next_monday(), end_date=next_monday() + timedelta(days=6))
        pg_db.commit()
        result = run_matching(pg_db, p.id)
        en_zh = [c for c in result["results"] if c["talent_name"] == "EnZh Translator"][0]
        ja_zh = [c for c in result["results"] if c["talent_name"] == "JaZh Translator"][0]
        assert en_zh["passed"] is True
        assert ja_zh["passed"] is False
        assert any("no language direction" in r for r in ja_zh["reasons"])

    def test_certification_filter_pg(self, pg_db):
        make_talent(
            pg_db, name="Basic", directions=[("en", "zh", "basic", 60)],
            timezone="Asia/Shanghai", hourly_rate_cents=20000, weekly_capacity_hours=40,
        )
        make_talent(
            pg_db, name="Expert", directions=[("en", "zh", "expert", 90)],
            timezone="Asia/Shanghai", hourly_rate_cents=20000, weekly_capacity_hours=40,
        )
        p = make_project(pg_db, min_certification_level="professional",
                         budget_cents=5000000, start_date=next_monday(),
                         end_date=next_monday() + timedelta(days=6))
        pg_db.commit()
        result = run_matching(pg_db, p.id)
        basic = [c for c in result["results"] if c["talent_name"] == "Basic"][0]
        expert = [c for c in result["results"] if c["talent_name"] == "Expert"][0]
        assert basic["passed"] is False
        assert any("below required" in r for r in basic["reasons"])
        assert expert["passed"] is True

    def test_conflict_of_interest_pg(self, pg_db):
        make_talent(
            pg_db, name="Blocked", blocked_clients=["EvilCorp"],
            directions=[("en", "zh", "professional", 80)],
            timezone="Asia/Shanghai", hourly_rate_cents=20000, weekly_capacity_hours=40,
        )
        make_talent(
            pg_db, name="Clean",
            directions=[("en", "zh", "professional", 80)],
            timezone="Asia/Shanghai", hourly_rate_cents=20000, weekly_capacity_hours=40,
        )
        p = make_project(pg_db, client_name="EvilCorp", budget_cents=5000000,
                         start_date=next_monday(), end_date=next_monday() + timedelta(days=6))
        pg_db.commit()
        result = run_matching(pg_db, p.id)
        blocked = [c for c in result["results"] if c["talent_name"] == "Blocked"][0]
        clean = [c for c in result["results"] if c["talent_name"] == "Clean"][0]
        assert blocked["passed"] is False
        assert any("conflict of interest" in r for r in blocked["reasons"])
        assert clean["passed"] is True

    def test_inactive_talent_filter_pg(self, pg_db):
        make_talent(pg_db, name="Inactive", is_active=False,
                    directions=[("en", "zh", "professional", 80)],
                    timezone="Asia/Shanghai", hourly_rate_cents=20000, weekly_capacity_hours=40)
        p = make_project(pg_db, budget_cents=5000000, start_date=next_monday(),
                         end_date=next_monday() + timedelta(days=6))
        pg_db.commit()
        result = run_matching(pg_db, p.id)
        assert result["total_candidates_evaluated"] == 0
        assert len(result["unmet_conditions"]) > 0


class TestPostgresWeightValidation:
    def test_weights_used_in_scoring_pg(self, pg_db):
        make_talent(
            pg_db, name="T1",
            directions=[("en", "zh", "professional", 80)],
            domains=[("technology", 8)], timezone="Asia/Shanghai",
            hourly_rate_cents=20000, weekly_capacity_hours=40, historical_rating=90,
        )
        p = make_project(
            pg_db, domain="technology", budget_cents=5000000,
            weights_config={"domain": 50, "timezone": 10, "budget": 10, "rating": 20, "load": 10},
            min_daily_overlap_hours=1,
            start_date=next_monday(), end_date=next_monday() + timedelta(days=6),
        )
        pg_db.commit()
        result = run_matching(pg_db, p.id)
        c = result["results"][0]
        assert c["passed"] is True
        assert c["score_breakdown"]["weights"]["domain"] == 50
        expected_total = (
            c["score_breakdown"]["domain"] * 50
            + c["score_breakdown"]["timezone"] * 10
            + c["score_breakdown"]["budget"] * 10
            + c["score_breakdown"]["rating"] * 20
            + c["score_breakdown"]["load"] * 10
        ) // 100
        assert c["score"] == expected_total


class TestPostgresCrossWeekCapacity:
    def test_cross_week_allocation_pg(self, pg_db):
        t = make_talent(pg_db, directions=[("en", "zh", "professional", 80)],
                        timezone="Asia/Shanghai", hourly_rate_cents=20000,
                        weekly_capacity_hours=40)
        monday = next_monday()
        p = make_project(pg_db, start_date=monday, end_date=monday + timedelta(days=20),
                         estimated_hours=80, budget_cents=5000000)
        pg_db.commit()
        plan = publish_plan_atomic(pg_db, p.id, t.id)
        pg_db.commit()
        allocs = pg_db.query(CapacityAllocation).filter(
            CapacityAllocation.talent_id == t.id
        ).order_by(CapacityAllocation.week_start).all()
        assert len(allocs) >= 2
        total = sum(a.hours_allocated for a in allocs)
        assert abs(total - 80) < 0.1

    def test_per_week_capacity_enforced_pg(self, pg_db):
        t = make_talent(pg_db, directions=[("en", "zh", "professional", 80)],
                        timezone="Asia/Shanghai", hourly_rate_cents=20000,
                        weekly_capacity_hours=20)
        monday = next_monday()
        p = make_project(pg_db, start_date=monday, end_date=monday + timedelta(days=6),
                         estimated_hours=30, budget_cents=5000000)
        pg_db.commit()
        with pytest.raises(CapacityError, match="insufficient capacity"):
            publish_plan_atomic(pg_db, p.id, t.id)
            pg_db.commit()

    def test_two_projects_different_weeks_succeed_pg(self, pg_db):
        t = make_talent(pg_db, directions=[("en", "zh", "professional", 80)],
                        timezone="Asia/Shanghai", hourly_rate_cents=20000,
                        weekly_capacity_hours=40)
        m1 = next_monday()
        m2 = m1 + timedelta(days=7)
        p1 = make_project(pg_db, name="P1", start_date=m1, end_date=m1 + timedelta(days=6),
                          estimated_hours=35, budget_cents=5000000)
        p2 = make_project(pg_db, name="P2", start_date=m2, end_date=m2 + timedelta(days=6),
                          estimated_hours=35, budget_cents=5000000)
        pg_db.commit()
        publish_plan_atomic(pg_db, p1.id, t.id)
        publish_plan_atomic(pg_db, p2.id, t.id)
        pg_db.commit()
        active_plans = pg_db.query(PublishedPlan).filter(PublishedPlan.status == "active").all()
        assert len(active_plans) == 2

    def test_two_projects_same_week_over_capacity_fails_pg(self, pg_db):
        t = make_talent(pg_db, directions=[("en", "zh", "professional", 80)],
                        timezone="Asia/Shanghai", hourly_rate_cents=20000,
                        weekly_capacity_hours=40)
        monday = next_monday()
        p1 = make_project(pg_db, name="P1", start_date=monday, end_date=monday + timedelta(days=6),
                          estimated_hours=30, budget_cents=5000000)
        p2 = make_project(pg_db, name="P2", start_date=monday, end_date=monday + timedelta(days=6),
                          estimated_hours=20, budget_cents=5000000)
        pg_db.commit()
        publish_plan_atomic(pg_db, p1.id, t.id)
        pg_db.commit()
        with pytest.raises(CapacityError, match="insufficient capacity"):
            publish_plan_atomic(pg_db, p2.id, t.id)
            pg_db.commit()


class TestPostgresConcurrentPublishing:
    def test_concurrent_publish_same_talent_only_one_succeeds_pg(self, pg_engine):
        from sqlalchemy.orm import sessionmaker
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)

        def make_session_data(s: SessionLocal):
            t = Talent(name="Concurrent Talent", native_language="zh", timezone="Asia/Shanghai",
                       hourly_rate_cents=20000, weekly_capacity_hours=40, historical_rating=80)
            s.add(t)
            s.flush()
            s.add(TalentLanguageDirection(talent_id=t.id, source_language="en", target_language="zh",
                                          certification_level="professional", certification_score=80))
            monday = next_monday()
            p1 = Project(name="CP1", client_name="C", source_language="en", target_language="zh",
                         domain="tech", start_date=monday, end_date=monday + timedelta(days=6),
                         estimated_hours=30, budget_cents=5000000, min_certification_level="professional")
            p2 = Project(name="CP2", client_name="C", source_language="en", target_language="zh",
                         domain="tech", start_date=monday, end_date=monday + timedelta(days=6),
                         estimated_hours=30, budget_cents=5000000, min_certification_level="professional")
            s.add(p1)
            s.add(p2)
            s.commit()
            return t.id, p1.id, p2.id

        setup = SessionLocal()
        try:
            tid, pid1, pid2 = make_session_data(setup)
        finally:
            setup.close()

        results = {"success": [], "error": []}
        lock = threading.Lock()

        def try_publish(proj_id):
            s = SessionLocal()
            try:
                publish_plan_atomic(s, proj_id, tid)
                s.commit()
                with lock:
                    results["success"].append(proj_id)
            except Exception as e:
                s.rollback()
                with lock:
                    results["error"].append((proj_id, str(e)))
            finally:
                s.close()

        t1 = threading.Thread(target=try_publish, args=(pid1,))
        t2 = threading.Thread(target=try_publish, args=(pid2,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert len(results["success"]) == 1, f"both succeeded or both failed: {results}"
        assert len(results["error"]) == 1

        verify = SessionLocal()
        try:
            active = verify.query(PublishedPlan).filter(PublishedPlan.status == "active").all()
            assert len(active) == 1
        finally:
            verify.close()


class TestPostgresCancelRelease:
    def test_cancel_releases_capacity_pg(self, pg_db):
        t = make_talent(pg_db, directions=[("en", "zh", "professional", 80)],
                        timezone="Asia/Shanghai", hourly_rate_cents=20000,
                        weekly_capacity_hours=40)
        monday = next_monday()
        p1 = make_project(pg_db, name="P1", start_date=monday, end_date=monday + timedelta(days=6),
                          estimated_hours=35, budget_cents=5000000)
        p2 = make_project(pg_db, name="P2", start_date=monday, end_date=monday + timedelta(days=6),
                          estimated_hours=35, budget_cents=5000000)
        pg_db.commit()
        publish_plan_atomic(pg_db, p1.id, t.id)
        pg_db.commit()

        with pytest.raises(CapacityError):
            publish_plan_atomic(pg_db, p2.id, t.id)
            pg_db.commit()
        pg_db.rollback()

        cancel_project(pg_db, p1.id)
        pg_db.commit()

        allocs = pg_db.query(CapacityAllocation).filter(
            CapacityAllocation.project_id == p1.id
        ).all()
        assert len(allocs) == 0

        plans = pg_db.query(PublishedPlan).filter(PublishedPlan.project_id == p1.id).all()
        assert all(pl.status == "released" for pl in plans)

        publish_plan_atomic(pg_db, p2.id, t.id)
        pg_db.commit()

    def test_cancel_writes_audit_log_pg(self, pg_db):
        t = make_talent(pg_db, directions=[("en", "zh", "professional", 80)],
                        timezone="Asia/Shanghai", hourly_rate_cents=20000,
                        weekly_capacity_hours=40)
        monday = next_monday()
        p = make_project(pg_db, start_date=monday, end_date=monday + timedelta(days=6),
                         estimated_hours=35, budget_cents=5000000)
        pg_db.commit()
        publish_plan_atomic(pg_db, p.id, t.id)
        pg_db.commit()
        cancel_project(pg_db, p.id)
        pg_db.commit()
        logs = pg_db.query(AuditLog).filter(AuditLog.action == "project_cancelled").all()
        assert len(logs) == 1
        assert logs[0].entity_id == p.id
        assert "released_talent_ids" in logs[0].new_values


class TestPostgresAdjustProject:
    def test_extend_end_date_recalculates_pg(self, pg_db):
        t = make_talent(pg_db, directions=[("en", "zh", "professional", 80)],
                        timezone="Asia/Shanghai", hourly_rate_cents=20000,
                        weekly_capacity_hours=40)
        monday = next_monday()
        p = make_project(pg_db, start_date=monday, end_date=monday + timedelta(days=6),
                         estimated_hours=40, budget_cents=5000000)
        pg_db.commit()
        publish_plan_atomic(pg_db, p.id, t.id)
        pg_db.commit()
        allocs_before = pg_db.query(CapacityAllocation).filter(
            CapacityAllocation.project_id == p.id
        ).all()
        assert len(allocs_before) == 1

        new_end = monday + timedelta(days=13)
        adjust_project(pg_db, p.id, new_end=new_end)
        pg_db.commit()
        allocs_after = pg_db.query(CapacityAllocation).filter(
            CapacityAllocation.project_id == p.id
        ).order_by(CapacityAllocation.week_start).all()
        assert len(allocs_after) == 2

    def test_increase_hours_over_capacity_fails_pg(self, pg_db):
        t = make_talent(pg_db, directions=[("en", "zh", "professional", 80)],
                        timezone="Asia/Shanghai", hourly_rate_cents=20000,
                        weekly_capacity_hours=40)
        monday = next_monday()
        p = make_project(pg_db, start_date=monday, end_date=monday + timedelta(days=6),
                         estimated_hours=35, budget_cents=5000000)
        pg_db.commit()
        publish_plan_atomic(pg_db, p.id, t.id)
        pg_db.commit()
        with pytest.raises(CapacityError, match="overload"):
            adjust_project(pg_db, p.id, new_hours=50)
            pg_db.commit()
        pg_db.rollback()
        allocs = pg_db.query(CapacityAllocation).filter(
            CapacityAllocation.project_id == p.id
        ).all()
        assert abs(allocs[0].hours_allocated - 35) < 0.1

    def test_reduce_hours_frees_capacity_pg(self, pg_db):
        t = make_talent(pg_db, directions=[("en", "zh", "professional", 80)],
                        timezone="Asia/Shanghai", hourly_rate_cents=20000,
                        weekly_capacity_hours=40)
        monday = next_monday()
        p1 = make_project(pg_db, name="P1", start_date=monday, end_date=monday + timedelta(days=6),
                          estimated_hours=35, budget_cents=5000000)
        p2 = make_project(pg_db, name="P2", start_date=monday, end_date=monday + timedelta(days=6),
                          estimated_hours=20, budget_cents=5000000)
        pg_db.commit()
        publish_plan_atomic(pg_db, p1.id, t.id)
        pg_db.commit()
        with pytest.raises(CapacityError):
            publish_plan_atomic(pg_db, p2.id, t.id)
            pg_db.commit()
        pg_db.rollback()

        adjust_project(pg_db, p1.id, new_hours=15)
        pg_db.commit()

        publish_plan_atomic(pg_db, p2.id, t.id)
        pg_db.commit()
        active = pg_db.query(PublishedPlan).filter(PublishedPlan.status == "active").all()
        assert len(active) == 2


class TestPostgresTimezoneOverlap:
    def test_shanghai_london_overlap_scored_pg(self, pg_db):
        make_talent(
            pg_db, name="Shanghai", timezone="Asia/Shanghai",
            directions=[("en", "zh", "professional", 80)],
            domains=[("technology", 5)], hourly_rate_cents=20000,
            weekly_capacity_hours=40, historical_rating=85,
        )
        p = make_project(pg_db, timezone="Europe/London", min_daily_overlap_hours=1,
                         budget_cents=5000000, start_date=next_monday(),
                         end_date=next_monday() + timedelta(days=6))
        pg_db.commit()
        result = run_matching(pg_db, p.id)
        c = result["results"][0]
        assert c["passed"] is True
        assert c["score_breakdown"]["timezone"] > 0
        assert any("timezone overlap" in r for r in c["reasons"])


class TestCeleryRedisMatching:
    def test_async_matching_via_celery_redis(self, pg_db, celery_worker, redis_client):
        from app.workers.tasks import run_match_task

        t = make_talent(
            pg_db, name="Async Talent",
            directions=[("en", "zh", "expert", 95)],
            domains=[("technology", 6)],
            timezone="Asia/Shanghai", hourly_rate_cents=25000,
            weekly_capacity_hours=40, historical_rating=88,
        )
        monday = next_monday()
        p = make_project(pg_db, name="Async Project", start_date=monday,
                         end_date=monday + timedelta(days=13), estimated_hours=50,
                         budget_cents=3000000, min_daily_overlap_hours=1)
        pg_db.commit()

        p.status = "matching"
        task = MatchTask(project_id=p.id, status="pending")
        pg_db.add(task)
        pg_db.commit()
        task_id = task.id

        async_result = run_match_task.apply_async(args=[task_id], queue="celery")
        result = async_result.get(timeout=30)

        pg_db.expire_all()
        updated_task = pg_db.query(MatchTask).filter(MatchTask.id == task_id).first()
        assert updated_task.status == "completed"
        assert updated_task.results is not None
        assert len(updated_task.results) >= 1
        assert updated_task.completed_at is not None

        assert result["total_candidates_evaluated"] >= 1
        assert result["total_passed"] >= 1

        proj = pg_db.query(Project).filter(Project.id == p.id).first()
        assert proj.status == "matched"

        audit = pg_db.query(AuditLog).filter(AuditLog.action == "match_completed").first()
        assert audit is not None
        assert audit.entity_id == task_id

    def test_async_matching_nonexistent_task_returns_error(self, pg_db, celery_worker, redis_client):
        from app.workers.tasks import run_match_task

        async_result = run_match_task.apply_async(args=[999999], queue="celery")
        result = async_result.get(timeout=30)
        assert "error" in result
        assert "not found" in result["error"]

    def test_redis_broker_receives_task(self, pg_db, celery_worker, redis_client):
        from app.workers.tasks import run_match_task

        t = make_talent(
            pg_db, directions=[("en", "zh", "professional", 80)],
            timezone="Asia/Shanghai", hourly_rate_cents=20000, weekly_capacity_hours=40,
        )
        monday = next_monday()
        p = make_project(pg_db, start_date=monday, end_date=monday + timedelta(days=6),
                         budget_cents=5000000, min_daily_overlap_hours=1)
        pg_db.commit()

        task = MatchTask(project_id=p.id, status="pending")
        pg_db.add(task)
        pg_db.commit()

        queue_depth_before = redis_client.llen("celery")
        async_result = run_match_task.apply_async(args=[task.id], queue="celery")
        result = async_result.get(timeout=30)
        assert result["total_passed"] >= 1
