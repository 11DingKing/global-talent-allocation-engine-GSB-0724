from datetime import date, timedelta

from app.models.match import MatchTask
from app.services.matching import aggregate_no_candidate_reason, run_matching


def _match(db, project, weights=None):
    w = weights or {"domain": 25, "timezone": 20, "budget": 20, "rating": 20, "load_balance": 15}
    task = MatchTask(project_id=project.id, weights=w, status="pending")
    db.add(task); db.flush()
    run_matching(db, task.id)
    db.commit(); db.refresh(task)
    return task


def test_no_candidates_returns_specific_reasons(talent_factory, project_factory, db_session):
    talent_factory(
        directions=[("zh", "ja")],  # wrong direction
        certs=[("CATTI", 2, None)],
    )
    talent_factory(
        directions=[("zh", "en")],
        certs=[],  # no cert
        blacklist=["client-x"],
    )
    p = project_factory(
        source_language="zh", target_language="en",
        min_certification_level=5, client_id="client-x",
        min_daily_overlap_hours=0.0,
    )
    task = _match(db_session, p)
    assert task.no_candidate_reason is not None
    reason = task.no_candidate_reason
    assert reason["message"] == "无可行候选人"
    assert reason["talents_evaluated"] == 2
    counts = reason["filter_failure_counts"]
    assert any("语言方向" in k or "认证" in k or "利益冲突" in k for k in counts)
    for r in task.results:
        assert r.passed is False
        assert r.reason.startswith("排除")
        assert r.filter_failures


def test_each_candidate_has_sub_scores_and_reason(talent_factory, project_factory, db_session):
    talent_factory(
        directions=[("zh", "en")], certs=[("CATTI", 5, None)],
        domains=[("tech", 7, 5)], historical_rating=4.5,
        hourly_rate_cents=4000,
    )
    talent_factory(
        directions=[("en", "zh")], certs=[("CATTI", 4, None)],
        domains=[("tech", 3, 3)], historical_rating=4.0,
        hourly_rate_cents=6000,
    )
    p = project_factory(
        source_language="zh", target_language="en", domain="tech",
        estimated_hours=40, budget_cents=200000,
        min_certification_level=3, min_daily_overlap_hours=0.0,
    )
    task = _match(db_session, p)
    assert len(task.results) == 2
    for r in task.results:
        for key in ("domain", "timezone", "budget", "rating", "load_balance"):
            assert key in r.sub_scores
        assert 0.0 <= r.total_score <= 100.0
        assert r.reason


def test_aggregate_reason_structure():
    results = [
        {"passed": False, "filter_failures": ["language_direction", "certification"],
         "capacity_failures": []},
        {"passed": False, "filter_failures": ["remaining_capacity"],
         "capacity_failures": [{"week": "2026-W30", "capacity": 40,
                                "already_allocated": 35, "requested": 10, "shortfall": 5}]},
    ]
    agg = aggregate_no_candidate_reason(results)
    assert agg["talents_evaluated"] == 2
    counts = agg["filter_failure_counts"]
    assert "语言方向不匹配" in counts
    assert "认证等级不满足" in counts
    assert "剩余容量不足" in counts
