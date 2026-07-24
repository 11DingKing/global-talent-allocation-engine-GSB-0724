import threading
from datetime import date, timedelta

import pytest
from sqlalchemy.orm import sessionmaker

from app.models.project import Project
from app.models.talent import Talent
from app.services.capacity import get_active_allocations_for_talent, sum_weekly_allocated
from app.services.plans import PlanPublishError, publish_plan


def _make_project(db, name, hours, start, end, client="client-c"):
    p = Project(
        name=name, client_id=client, source_language="zh", target_language="en",
        domain="tech", start_date=start, end_date=end, estimated_hours=hours,
        budget_cents=500000, required_role="translator", min_certification_level=1,
        min_daily_overlap_hours=0.0, project_timezone="Asia/Shanghai",
    )
    db.add(p); db.flush(); return p


def _try_publish(engine, project_id, talent_id, hours, result, errors):
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    db = Session()
    try:
        out = publish_plan(
            db, project_id=project_id,
            allocations=[{"talent_id": talent_id, "total_hours": hours}],
        )
        result["ok"] = True
        result["allocation_ids"] = out["allocation_ids"]
    except PlanPublishError as e:
        try:
            db.rollback()
        except Exception:
            pass
        result["ok"] = False
        errors.append(str(e))
    except Exception as e:
        try:
            db.rollback()
        except Exception:
            pass
        result["ok"] = False
        errors.append(f"unexpected: {e}")
    finally:
        try:
            db.close()
        except Exception:
            pass


def test_concurrent_publish_same_talent_no_double_booking(talent_factory, engine, db_session):
    t = talent_factory(weekly_capacity_hours=40)
    start = date(2026, 7, 20)
    end = date(2026, 7, 26)
    p1 = _make_project(db_session, "P1", 30, start, end, client="c1")
    p2 = _make_project(db_session, "P2", 30, start, end, client="c2")
    db_session.commit()

    r1, r2 = {}, {}
    errors: list[str] = []
    barrier = threading.Barrier(2)

    def run1():
        barrier.wait()
        _try_publish(engine, p1.id, t.id, 30, r1, errors)

    def run2():
        barrier.wait()
        _try_publish(engine, p2.id, t.id, 30, r2, errors)

    th1 = threading.Thread(target=run1)
    th2 = threading.Thread(target=run2)
    th1.start(); th2.start()
    th1.join(); th2.join()

    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    db = Session()
    try:
        allocs = get_active_allocations_for_talent(db, t.id)
        used = sum_weekly_allocated(allocs)
        for wk, hrs in used.items():
            assert hrs <= 40.0 + 1e-6, f"week {wk} over capacity: {hrs}"
        active = [a for a in allocs if a.status == "active"]
        assert len(active) == 1
        assert (r1.get("ok") or r2.get("ok"))
        assert not (r1.get("ok") and r2.get("ok"))
    finally:
        db.close()


def test_concurrent_publish_different_talents_both_succeed(talent_factory, engine, db_session):
    t1 = talent_factory(name="T1", weekly_capacity_hours=40)
    t2 = talent_factory(name="T2", weekly_capacity_hours=40)
    start = date(2026, 7, 20); end = date(2026, 7, 26)
    p1 = _make_project(db_session, "P1", 20, start, end, client="c1")
    p2 = _make_project(db_session, "P2", 20, start, end, client="c2")
    db_session.commit()

    results = {}
    errors = []
    barrier = threading.Barrier(2)

    def run(pid, tid, key, hours):
        barrier.wait()
        _try_publish(engine, pid, tid, hours, results.setdefault(key, {}), errors)

    threads = [
        threading.Thread(target=run, args=(p1.id, t1.id, "a", 20)),
        threading.Thread(target=run, args=(p2.id, t2.id, "b", 20)),
    ]
    for th in threads: th.start()
    for th in threads: th.join()

    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    db = Session()
    try:
        for tid in (t1.id, t2.id):
            allocs = get_active_allocations_for_talent(db, tid)
            assert len([a for a in allocs if a.status == "active"]) == 1
    finally:
        db.close()
