"""Result explanation: every candidate has reasons + breakdown; no empty results.

When nobody is eligible, the engine returns concrete unmet conditions instead of
an empty array.
"""
from app.models.constants import SCORE_DIMENSIONS
from app.services.matching import run_matching
from tests.helpers import make_project, make_talent


def test_every_candidate_has_breakdown_and_reasons(db):
    make_talent(db, name="A", directions=[("en", "zh", "expert", 90)], domains=[("technology", 5)])
    make_talent(db, name="B", directions=[("ja", "ko", "expert", 90)])  # wrong direction
    p = make_project(db, source_language="en", target_language="zh", domain="technology")
    result = run_matching(db, p.id)

    assert len(result["results"]) == 2
    for entry in result["results"]:
        assert "reasons" in entry and len(entry["reasons"]) >= 1
        bd = entry["score_breakdown"]
        for dim in SCORE_DIMENSIONS:
            assert dim in bd
        assert "total" in bd
        assert "passed" in entry


def test_passed_candidate_has_positive_score_and_weights(db):
    t = make_talent(db, historical_rating=90, domains=[("technology", 10)])
    p = make_project(db, domain="technology")
    result = run_matching(db, p.id)
    entry = next(c for c in result["results"] if c["talent_id"] == t.id)
    assert entry["passed"] is True
    assert 0 < entry["score"] <= 100
    assert entry["score_breakdown"]["weights"] is not None


def test_no_candidates_returns_unmet_conditions_not_empty(db):
    # Talent exists but cannot serve this direction/certification.
    make_talent(db, directions=[("en", "zh", "basic", 40)])
    p = make_project(db, min_certification_level="master")
    result = run_matching(db, p.id)
    assert result["total_passed"] == 0
    assert result["unmet_conditions"], "unmet_conditions must be populated"
    assert any("certification" in c for c in result["unmet_conditions"])
    # results still lists the excluded candidate with a reason (not an empty array)
    assert len(result["results"]) == 1


def test_no_talents_at_all_returns_reason(db):
    p = make_project(db)
    result = run_matching(db, p.id)
    assert result["total_passed"] == 0
    assert result["unmet_conditions"]


def test_score_is_bounded_0_100(db):
    t = make_talent(db, historical_rating=100, domains=[("technology", 20)], hourly_rate_cents=100)
    p = make_project(db, domain="technology", budget_cents=100000000)
    result = run_matching(db, p.id)
    entry = next(c for c in result["results"] if c["talent_id"] == t.id)
    assert 0 <= entry["score"] <= 100
