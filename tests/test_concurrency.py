"""Concurrent publish: two projects racing for the same talent capacity.

Uses real threads with independent DB sessions so the ``SELECT ... FOR UPDATE``
row lock on the talent actually serializes the two transactions. Exactly one
publish must win when both cannot fit in the same week.
"""
import threading

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.models import CapacityAllocation, PublishedPlan
from app.services.capacity import CapacityError, publish_plan_atomic
from tests.conftest import TEST_DATABASE_URL
from tests.helpers import make_project, make_talent, one_week

# Dedicated engine so each thread gets its own real connection (no shared session).
_engine = create_engine(TEST_DATABASE_URL, pool_size=10, max_overflow=10, future=True)
_Session = sessionmaker(bind=_engine, future=True)


def _publish_worker(project_id, talent_id, results, idx, barrier):
    session = _Session()
    try:
        barrier.wait(timeout=10)  # release both threads together
        publish_plan_atomic(session, project_id, talent_id)
        session.commit()
        results[idx] = "ok"
    except CapacityError as e:
        session.rollback()
        results[idx] = f"rejected: {e}"
    except Exception as e:  # noqa: BLE001
        session.rollback()
        results[idx] = f"error: {e}"
    finally:
        session.close()


def test_concurrent_publish_same_week_only_one_wins(db):
    t = make_talent(db, weekly_capacity_hours=40)
    ws, we = one_week(1)
    # Each project needs 30h in the SAME single week -> only one can fit.
    p1 = make_project(db, name="P1", estimated_hours=30, start_date=ws, end_date=we)
    p2 = make_project(db, name="P2", client_name="Other Co", estimated_hours=30, start_date=ws, end_date=we)

    results: dict[int, str] = {}
    barrier = threading.Barrier(2)
    threads = [
        threading.Thread(target=_publish_worker, args=(p1.id, t.id, results, 0, barrier)),
        threading.Thread(target=_publish_worker, args=(p2.id, t.id, results, 1, barrier)),
    ]
    for th in threads:
        th.start()
    for th in threads:
        th.join(timeout=15)

    oks = [v for v in results.values() if v == "ok"]
    rejected = [v for v in results.values() if v.startswith("rejected")]
    assert len(oks) == 1, f"expected exactly one success, got {results}"
    assert len(rejected) == 1, f"expected one rejection, got {results}"

    # Exactly one active plan and total allocation within capacity.
    active = db.query(PublishedPlan).filter(PublishedPlan.talent_id == t.id, PublishedPlan.status == "active").count()
    assert active == 1
    total = sum(float(a.hours_allocated) for a in db.query(CapacityAllocation).filter(CapacityAllocation.talent_id == t.id).all())
    assert total <= 40


def test_concurrent_publish_disjoint_weeks_both_win(db):
    t = make_talent(db, weekly_capacity_hours=40)
    ws1, we1 = one_week(1)
    ws3, we3 = one_week(3)
    p1 = make_project(db, name="P1", estimated_hours=30, start_date=ws1, end_date=we1)
    p2 = make_project(db, name="P2", client_name="Other Co", estimated_hours=30, start_date=ws3, end_date=we3)

    results: dict[int, str] = {}
    barrier = threading.Barrier(2)
    threads = [
        threading.Thread(target=_publish_worker, args=(p1.id, t.id, results, 0, barrier)),
        threading.Thread(target=_publish_worker, args=(p2.id, t.id, results, 1, barrier)),
    ]
    for th in threads:
        th.start()
    for th in threads:
        th.join(timeout=15)

    assert all(v == "ok" for v in results.values()), results
