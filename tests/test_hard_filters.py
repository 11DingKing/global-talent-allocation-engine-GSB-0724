from datetime import date, timedelta

from app.models.match import MatchTask
from app.services.matching import run_matching


def _run_match(db, project, weights=None):
    w = weights or {
        "domain": 25, "timezone": 20, "budget": 20, "rating": 20, "load_balance": 15
    }
    task = MatchTask(project_id=project.id, weights=w, status="pending")
    db.add(task)
    db.flush()
    run_matching(db, task.id)
    db.commit()
    db.refresh(task)
    return task


def test_language_direction_filter(talent_factory, project_factory, db_session):
    talent_factory(
        directions=[("zh", "ja")],
        native_language="zh",
        certs=[("CATTI", 4, None)],
    )
    p = project_factory(source_language="zh", target_language="en")
    task = _run_match(db_session, p)
    failed = [r for r in task.results if not r.passed]
    assert any("language_direction" in r.filter_failures for r in failed)


def test_certification_filter(talent_factory, project_factory, db_session):
    talent_factory(
        directions=[("zh", "en")],
        certs=[("CATTI", 2, None)],
    )
    p = project_factory(min_certification_level=4)
    task = _run_match(db_session, p)
    failed = [r for r in task.results if not r.passed]
    assert any("certification" in r.filter_failures for r in failed)


def test_expired_certification_filter(talent_factory, project_factory, db_session):
    talent_factory(
        directions=[("zh", "en")],
        certs=[("CATTI", 5, date.today() - timedelta(days=10))],
    )
    p = project_factory(min_certification_level=3)
    task = _run_match(db_session, p)
    failed = [r for r in task.results if not r.passed]
    assert any("certification" in r.filter_failures for r in failed)


def test_conflict_of_interest_filter(talent_factory, project_factory, db_session):
    talent_factory(
        directions=[("zh", "en")],
        certs=[("CATTI", 4, None)],
        blacklist=["client-evil"],
    )
    p = project_factory(client_id="client-evil")
    task = _run_match(db_session, p)
    failed = [r for r in task.results if not r.passed]
    assert any("conflict_of_interest" in r.filter_failures for r in failed)


def test_inactive_talent_filter(talent_factory, project_factory, db_session):
    talent_factory(active=False)
    p = project_factory()
    task = _run_match(db_session, p)
    failed = [r for r in task.results if not r.passed]
    assert any("inactive_talent" in r.filter_failures for r in failed)


def test_passing_candidate(talent_factory, project_factory, db_session):
    talent_factory(
        directions=[("zh", "en")],
        certs=[("CATTI", 5, None)],
        domains=[("tech", 8, 5)],
        historical_rating=4.8,
    )
    p = project_factory(
        min_certification_level=3,
        min_daily_overlap_hours=0.0,
        estimated_hours=10,
        budget_cents=50000,
    )
    task = _run_match(db_session, p)
    passed = [r for r in task.results if r.passed]
    assert passed
    top = max(passed, key=lambda r: r.total_score)
    assert top.total_score > 50
    assert "入选" in top.reason
