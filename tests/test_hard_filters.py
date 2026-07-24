"""Hard-filter tests: language direction, certification, conflict of interest, capacity."""
from app.models.models import CapacityAllocation
from app.services.matching import run_matching
from app.services.timezone_utils import get_mondays_between, week_hours_needed
from tests.helpers import make_project, make_talent


def _entry(result, talent_id):
    return next(c for c in result["results"] if c["talent_id"] == talent_id)


def test_language_direction_filter_excludes_wrong_pair(db):
    t = make_talent(db, directions=[("ja", "ko", "expert", 90)])
    p = make_project(db, source_language="en", target_language="zh")
    result = run_matching(db, p.id)
    entry = _entry(result, t.id)
    assert entry["passed"] is False
    assert "no language direction en->zh" in entry["reasons"][0]
    assert result["total_passed"] == 0


def test_certification_below_required_is_excluded(db):
    t = make_talent(db, directions=[("en", "zh", "basic", 50)])
    p = make_project(db, min_certification_level="expert")
    result = run_matching(db, p.id)
    entry = _entry(result, t.id)
    assert entry["passed"] is False
    assert "certification" in entry["reasons"][0]
    assert "below required 'expert'" in entry["reasons"][0]


def test_certification_equal_or_above_passes(db):
    t = make_talent(db, directions=[("en", "zh", "master", 95)])
    p = make_project(db, min_certification_level="expert")
    result = run_matching(db, p.id)
    assert _entry(result, t.id)["passed"] is True


def test_conflict_of_interest_excluded(db):
    t = make_talent(db, blocked_clients=["Acme Corp"])
    p = make_project(db, client_name="Acme Corp")
    result = run_matching(db, p.id)
    entry = _entry(result, t.id)
    assert entry["passed"] is False
    assert "conflict of interest" in entry["reasons"][0]


def test_conflict_of_interest_case_insensitive(db):
    t = make_talent(db, blocked_clients=["ACME CORP"])
    p = make_project(db, client_name="acme corp")
    result = run_matching(db, p.id)
    assert _entry(result, t.id)["passed"] is False


def test_inactive_talent_excluded(db):
    t = make_talent(db, is_active=False)
    p = make_project(db)
    result = run_matching(db, p.id)
    # Inactive talents still evaluated by run_matching hard filter path.
    entry = _entry(result, t.id)
    assert entry["passed"] is False
    assert "inactive" in entry["reasons"][0]


def test_insufficient_remaining_capacity_excluded(db):
    t = make_talent(db, weekly_capacity_hours=40)
    p = make_project(db, estimated_hours=40, start_offset=7, end_offset=13)  # single week
    # Pre-fill the talent's week with an unrelated allocation leaving no room.
    other = make_project(db, name="Other", estimated_hours=10)
    for wk in get_mondays_between(p.start_date, p.end_date):
        hours = week_hours_needed(wk, p.start_date, p.end_date, 40)
        if hours > 0:
            db.add(CapacityAllocation(talent_id=t.id, project_id=other.id, week_start=wk, hours_allocated=38))
    db.commit()
    result = run_matching(db, p.id)
    entry = _entry(result, t.id)
    assert entry["passed"] is False
    assert "insufficient capacity" in entry["reasons"][0]
