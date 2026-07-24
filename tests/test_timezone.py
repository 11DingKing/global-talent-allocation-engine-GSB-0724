"""Timezone overlap tests using real IANA zones via zoneinfo."""
from app.services.matching import run_matching, score_timezone
from app.services.timezone_utils import daily_overlap_hours
from tests.helpers import make_project, make_talent


def test_same_timezone_full_overlap():
    # 9-18 business hours => 9 hours overlap within the same zone.
    assert daily_overlap_hours("Asia/Shanghai", "Asia/Shanghai") == 9.0


def test_shanghai_tokyo_high_overlap():
    # Only 1h apart -> 8h overlap of a 9h window.
    assert daily_overlap_hours("Asia/Shanghai", "Asia/Tokyo") == 8.0


def test_shanghai_newyork_no_overlap():
    # 12-13h apart -> business hours do not intersect.
    assert daily_overlap_hours("Asia/Shanghai", "America/New_York") == 0.0


def test_timezone_below_min_overlap_excluded(db):
    t = make_talent(db, timezone="America/New_York", directions=[("en", "zh", "expert", 90)])
    p = make_project(db, timezone="Asia/Shanghai", min_daily_overlap_hours=3)
    result = run_matching(db, p.id)
    entry = next(c for c in result["results"] if c["talent_id"] == t.id)
    assert entry["passed"] is False
    assert any("timezone overlap" in r for r in entry["reasons"])


def test_timezone_meets_min_overlap_passes(db):
    t = make_talent(db, timezone="Asia/Tokyo", directions=[("en", "zh", "expert", 90)])
    p = make_project(db, timezone="Asia/Shanghai", min_daily_overlap_hours=3)
    result = run_matching(db, p.id)
    entry = next(c for c in result["results"] if c["talent_id"] == t.id)
    assert entry["passed"] is True


def test_score_timezone_gate():
    class T:
        timezone = "America/New_York"
    score, ok, reasons = score_timezone(T(), "Asia/Shanghai", 2.0)
    assert ok is False and score == 0
