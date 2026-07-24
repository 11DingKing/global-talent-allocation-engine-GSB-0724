import pytest
import threading
import os
import tempfile
from datetime import date, timedelta
from sqlalchemy import create_engine, event, func, text
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

from app.db.session import Base
from app.models.models import Talent, TalentLanguageDirection, Project, CapacityAllocation, PublishedPlan
from app.services.capacity import publish_plan_atomic, CapacityError


@pytest.fixture(scope="function")
def shared_engine():
    db_fd, db_path = tempfile.mkstemp(suffix=".db")
    db_url = f"sqlite:///{db_path}"
    engine = create_engine(
        db_url,
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        dbapi_connection.isolation_level = None
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    yield engine, db_url
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    os.close(db_fd)
    os.unlink(db_path)


def _make_talent_direct(session, weekly_capacity=40):
    t = Talent(
        name="Concurrent Talent", native_language="zh", timezone="Asia/Shanghai",
        hourly_rate_cents=30000, weekly_capacity_hours=weekly_capacity, historical_rating=85,
    )
    session.add(t)
    session.flush()
    session.add(TalentLanguageDirection(
        talent_id=t.id, source_language="en", target_language="zh",
        certification_level="professional", certification_score=80,
    ))
    session.flush()
    return t.id


def _make_project_direct(session, idx, start, end, hours):
    p = Project(
        name=f"Concurrent-{idx}", client_name="ConcurrentClient",
        source_language="en", target_language="zh", domain="tech",
        start_date=start, end_date=end, estimated_hours=hours,
        budget_cents=5000000, min_certification_level="professional",
    )
    session.add(p)
    session.flush()
    return p.id


def next_monday(d=None):
    d = d or date.today()
    days_ahead = (7 - d.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return d + timedelta(days=days_ahead)


class TestConcurrentPublishing:
    def test_two_threads_same_talent_only_one_succeeds(self, shared_engine):
        engine, db_url = shared_engine
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db0 = SessionLocal()
        start = next_monday()
        end = start + timedelta(days=6)
        tid = _make_talent_direct(db0, weekly_capacity=40)
        pid1 = _make_project_direct(db0, 1, start, end, 35)
        pid2 = _make_project_direct(db0, 2, start, end, 35)
        db0.commit()
        db0.close()

        results = {"success": [], "error": []}
        lock = threading.Lock()

        def try_publish(proj_id):
            db = SessionLocal()
            try:
                db.execute(text("BEGIN IMMEDIATE"))
                publish_plan_atomic(db, proj_id, tid)
                db.commit()
                with lock:
                    results["success"].append(proj_id)
            except Exception as e:
                db.rollback()
                with lock:
                    results["error"].append((proj_id, str(e)))
            finally:
                db.close()

        t1 = threading.Thread(target=try_publish, args=(pid1,))
        t2 = threading.Thread(target=try_publish, args=(pid2,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert len(results["success"]) == 1
        assert len(results["error"]) == 1

        db = SessionLocal()
        active_plans = db.query(PublishedPlan).filter(PublishedPlan.status == "active").all()
        assert len(active_plans) == 1
        allocs = db.query(CapacityAllocation).filter(CapacityAllocation.talent_id == tid).all()
        total = sum(a.hours_allocated for a in allocs)
        assert total == 35
        db.close()

    def test_two_projects_different_weeks_both_succeed(self, shared_engine):
        engine, db_url = shared_engine
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db0 = SessionLocal()
        m1 = next_monday()
        start1 = m1
        end1 = m1 + timedelta(days=6)
        start2 = end1 + timedelta(days=1)
        end2 = start2 + timedelta(days=6)
        tid = _make_talent_direct(db0, weekly_capacity=40)
        pid1 = _make_project_direct(db0, 1, start1, end1, 30)
        pid2 = _make_project_direct(db0, 2, start2, end2, 30)
        db0.commit()
        db0.close()

        results = {"success": [], "error": []}
        lock = threading.Lock()

        def try_publish(proj_id):
            db = SessionLocal()
            try:
                db.execute(text("BEGIN IMMEDIATE"))
                publish_plan_atomic(db, proj_id, tid)
                db.commit()
                with lock:
                    results["success"].append(proj_id)
            except Exception as e:
                db.rollback()
                with lock:
                    results["error"].append((proj_id, str(e)))
            finally:
                db.close()

        t1 = threading.Thread(target=try_publish, args=(pid1,))
        t2 = threading.Thread(target=try_publish, args=(pid2,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert len(results["success"]) == 2, f"errors: {results['error']}"
        db = SessionLocal()
        active = db.query(PublishedPlan).filter(PublishedPlan.status == "active").all()
        assert len(active) == 2
        db.close()
