import pytest
from datetime import date, timedelta
from sqlalchemy.orm import Session

from app.services.matching import run_matching
from app.services.timezone_utils import (
    daily_overlap_hours, get_mondays_between, cert_level_rank, iso_week_start,
    week_hours_needed
)
from tests.helpers import make_talent, make_project


class TestTimezoneUtils:
    def test_same_timezone_overlap(self):
        overlap = daily_overlap_hours("Asia/Shanghai", "Asia/Shanghai")
        assert overlap == 9.0

    def test_shanghai_tokyo_overlap(self):
        overlap = daily_overlap_hours("Asia/Shanghai", "Asia/Tokyo")
        assert overlap == 8.0

    def test_shanghai_newyork_minimal_overlap(self):
        overlap = daily_overlap_hours("Asia/Shanghai", "America/New_York")
        assert overlap < 3.0

    def test_invalid_timezone_returns_zero(self):
        assert daily_overlap_hours("Invalid/Zone", "Asia/Shanghai") == 0.0

    def test_cert_level_rank(self):
        assert cert_level_rank("none") < cert_level_rank("basic")
        assert cert_level_rank("basic") < cert_level_rank("professional")
        assert cert_level_rank("professional") < cert_level_rank("expert")
        assert cert_level_rank("expert") < cert_level_rank("master")

    def test_get_mondays_between(self):
        start = date(2026, 7, 24)
        end = date(2026, 8, 10)
        mondays = get_mondays_between(start, end)
        assert date(2026, 7, 20) in mondays
        assert date(2026, 7, 27) in mondays
        assert date(2026, 8, 3) in mondays
        assert date(2026, 8, 10) in mondays

    def test_iso_week_start(self):
        d = date(2026, 7, 24)
        wk = iso_week_start(d)
        assert wk.weekday() == 0
        assert wk == date(2026, 7, 20)

    def test_week_hours_needed_partial(self):
        week_start = date(2026, 7, 20)
        proj_start = date(2026, 7, 22)
        proj_end = date(2026, 8, 2)
        h = week_hours_needed(week_start, proj_start, proj_end, 70)
        assert 0 < h < 70


class TestHardFilters:
    def test_language_direction_filter(self, db: Session):
        make_talent(db, directions=[("en", "ja", "professional", 80)])
        p = make_project(db, source_language="en", target_language="zh")
        result = run_matching(db, p.id)
        assert result["total_passed"] == 0
        failed = result["results"][0]
        assert not failed["passed"]
        assert any("language direction" in r for r in failed["reasons"])

    def test_certification_filter(self, db: Session):
        make_talent(db, directions=[("en", "zh", "basic", 60)])
        p = make_project(db, min_certification_level="expert")
        result = run_matching(db, p.id)
        assert result["total_passed"] == 0
        failed = result["results"][0]
        assert not failed["passed"]
        assert any("certification" in r for r in failed["reasons"])

    def test_conflict_of_interest_filter(self, db: Session):
        make_talent(
            db, directions=[("en", "zh", "professional", 80)],
            blocked_clients=["BlockedCorp"],
        )
        p = make_project(db, client_name="BlockedCorp")
        result = run_matching(db, p.id)
        assert result["total_passed"] == 0
        failed = result["results"][0]
        assert any("conflict of interest" in r for r in failed["reasons"])

    def test_inactive_talent_filter(self, db: Session):
        make_talent(
            db, directions=[("en", "zh", "professional", 80)],
            is_active=False,
        )
        p = make_project(db)
        result = run_matching(db, p.id)
        assert result["total_passed"] == 0
        assert len(result["results"]) == 0

    def test_capacity_filter_when_overbooked(self, db: Session):
        t = make_talent(db, directions=[("en", "zh", "professional", 80)], weekly_capacity_hours=40)
        start = date.today() + timedelta(days=7)
        end = start + timedelta(days=6)
        wk = iso_week_start(start)

        dummy = make_project(db, name="Dummy", estimated_hours=1)
        from app.models.models import CapacityAllocation
        db.add(CapacityAllocation(
            talent_id=t.id, project_id=dummy.id, week_start=wk, hours_allocated=38
        ))
        db.commit()

        p = make_project(db, start_date=start, end_date=end, estimated_hours=40)
        result = run_matching(db, p.id)
        assert result["total_passed"] == 0
        assert any("insufficient capacity" in r for r in result["results"][0]["reasons"])

    def test_passes_all_hard_filters(self, db: Session):
        make_talent(
            db, directions=[("en", "zh", "expert", 90)],
            domains=[("technology", 6)],
            timezone="Asia/Shanghai",
        )
        p = make_project(db, budget_cents=3000000, min_daily_overlap_hours=1)
        result = run_matching(db, p.id)
        assert result["total_passed"] == 1
        assert result["results"][0]["passed"]


class TestWeightValidation:
    def test_weights_must_sum_to_100(self, db: Session):
        bad_weights = {"domain": 30, "timezone": 30, "budget": 30, "rating": 30, "load": 30}
        p = make_project(db, weights_config=bad_weights)
        from app.schemas.schemas import WeightsConfig
        with pytest.raises(ValueError, match="sum to 100"):
            WeightsConfig(**bad_weights)

    def test_custom_weights_applied(self, db: Session):
        make_talent(
            db, directions=[("en", "zh", "expert", 90)],
            domains=[("technology", 10)],
            timezone="Asia/Shanghai",
            historical_rating=100,
            hourly_rate_cents=10000,
            weekly_capacity_hours=40,
        )
        custom = {"domain": 40, "timezone": 10, "budget": 10, "rating": 30, "load": 10}
        p = make_project(db, weights_config=custom, budget_cents=5000000, min_daily_overlap_hours=1)
        result = run_matching(db, p.id)
        passed = result["results"][0]
        assert passed["passed"]
        weights_in_result = passed["score_breakdown"]["weights"]
        assert weights_in_result == custom
        bd = passed["score_breakdown"]
        expected = (bd["domain"] * 40 + bd["timezone"] * 10 + bd["budget"] * 10 +
                    bd["rating"] * 30 + bd["load"] * 10) // 100
        assert bd["total"] == expected

    def test_default_weights_applied(self, db: Session):
        make_talent(
            db, directions=[("en", "zh", "expert", 90)],
            domains=[("technology", 10)],
            timezone="Asia/Shanghai",
            hourly_rate_cents=10000,
            weekly_capacity_hours=40,
        )
        p = make_project(db, weights_config=None, budget_cents=5000000, min_daily_overlap_hours=1)
        result = run_matching(db, p.id)
        weights_in_result = result["results"][0]["score_breakdown"]["weights"]
        assert weights_in_result["domain"] == 25
        assert weights_in_result["timezone"] == 20
        assert weights_in_result["budget"] == 20
        assert weights_in_result["rating"] == 20
        assert weights_in_result["load"] == 15


class TestSoftScoring:
    def test_budget_overrun_excludes(self, db: Session):
        make_talent(
            db, directions=[("en", "zh", "professional", 80)],
            domains=[("technology", 5)],
            hourly_rate_cents=100000,
            timezone="Asia/Shanghai",
        )
        p = make_project(db, estimated_hours=40, budget_cents=100000, min_daily_overlap_hours=1)
        result = run_matching(db, p.id)
        assert result["total_passed"] == 0
        assert any("budget overrun" in r for r in result["results"][0]["reasons"])

    def test_domain_score_experienced(self, db: Session):
        make_talent(
            db, directions=[("en", "zh", "professional", 80)],
            domains=[("technology", 8)],
            timezone="Asia/Shanghai",
            hourly_rate_cents=20000,
            weekly_capacity_hours=40,
        )
        p = make_project(db, budget_cents=5000000, min_daily_overlap_hours=1)
        result = run_matching(db, p.id)
        assert result["results"][0]["score_breakdown"]["domain"] == 80

    def test_domain_score_no_experience(self, db: Session):
        t = make_talent(
            db, directions=[("en", "zh", "professional", 80)],
            domains=[("legal", 5)],
            timezone="Asia/Shanghai",
            hourly_rate_cents=20000,
            weekly_capacity_hours=40,
        )
        make_talent(
            db, name="Experienced", directions=[("en", "zh", "professional", 80)],
            domains=[("technology", 8)],
            timezone="Asia/Shanghai",
            hourly_rate_cents=20000,
            weekly_capacity_hours=40,
        )
        p = make_project(db, domain="technology", budget_cents=5000000, min_daily_overlap_hours=1)
        result = run_matching(db, p.id)
        no_exp = [c for c in result["results"] if c["talent_id"] == t.id][0]
        assert no_exp["score_breakdown"]["domain"] == 0
        experienced = [c for c in result["results"] if c["talent_name"] == "Experienced"][0]
        assert experienced["score_breakdown"]["domain"] == 80
        assert experienced["score"] > no_exp["score"]


class TestResultExplanation:
    def test_unmet_conditions_when_no_candidates(self, db: Session):
        p = make_project(db, source_language="en", target_language="zh")
        result = run_matching(db, p.id)
        assert result["total_passed"] == 0
        assert len(result["unmet_conditions"]) > 0
        assert len(result["unmet_conditions"][0]) > 0

    def test_every_candidate_has_reasons(self, db: Session):
        make_talent(db, name="A", directions=[("en", "zh", "professional", 80)],
                    domains=[("tech", 5)], timezone="Asia/Shanghai", hourly_rate_cents=30000, weekly_capacity_hours=40)
        make_talent(db, name="B", directions=[("en", "ja", "professional", 80)])
        p = make_project(db, budget_cents=5000000, min_daily_overlap_hours=1)
        result = run_matching(db, p.id)
        for c in result["results"]:
            assert isinstance(c["reasons"], list)
            assert len(c["reasons"]) > 0

    def test_score_breakdown_all_fields(self, db: Session):
        make_talent(
            db, directions=[("en", "zh", "expert", 90)],
            domains=[("technology", 6)],
            timezone="Asia/Shanghai",
            hourly_rate_cents=25000,
            weekly_capacity_hours=40,
            historical_rating=88,
        )
        p = make_project(db, budget_cents=3000000, min_daily_overlap_hours=1)
        result = run_matching(db, p.id)
        bd = result["results"][0]["score_breakdown"]
        for key in ["domain", "timezone", "budget", "rating", "load", "total"]:
            assert key in bd
        assert 0 <= bd["total"] <= 100
