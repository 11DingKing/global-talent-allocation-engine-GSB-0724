"""Matching engine.

Pipeline per candidate talent:

1. **Hard filters** (pass/fail, short-circuit): language direction, certification,
   conflict of interest, active flag, and remaining weekly capacity.
2. **Soft scoring** (0-100 per dimension): domain experience, timezone overlap,
   budget fit, historical rating and load balancing. These are combined with the
   project's configurable weights (which must sum to 100) into a 0-100 total.

Every evaluated talent is returned with pass/exclude status, per-dimension scores
and human-readable reasons. When nobody passes, the caller receives the concrete
unmet conditions rather than an empty list.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.models.constants import SCORE_DIMENSIONS
from app.models.models import CapacityAllocation, Project, Talent
from app.services.timezone_utils import (
    cert_level_rank,
    daily_overlap_hours,
    get_mondays_between,
    week_hours_needed,
)


# --------------------------------------------------------------------------- #
# Weights
# --------------------------------------------------------------------------- #
def resolve_weights(project: Project) -> dict[str, int]:
    """Return the effective weights for a project, falling back to defaults.

    Raises ValueError if a stored custom config does not sum to 100.
    """
    if project.weights_config:
        weights = {dim: int(project.weights_config.get(dim, 0)) for dim in SCORE_DIMENSIONS}
        total = sum(weights.values())
        if total != 100:
            raise ValueError(f"weights must sum to 100, got {total}")
        return weights
    return settings.get_default_weights()


# --------------------------------------------------------------------------- #
# Hard filters
# --------------------------------------------------------------------------- #
def _find_direction(talent: Talent, project: Project):
    for d in talent.language_directions:
        if d.source_language == project.source_language and d.target_language == project.target_language:
            return d
    return None


def check_hard_filters(
    db: Session,
    talent: Talent,
    project: Project,
    project_weeks: list[date],
) -> tuple[bool, list[str], dict[str, float]]:
    """Return (passed, reasons, per-week hours required).

    Fails fast on the first unmet hard condition so the reason list pinpoints the
    single blocking constraint.
    """
    if not talent.is_active:
        return False, ["talent is inactive"], {}

    direction = _find_direction(talent, project)
    if direction is None:
        return False, [
            f"no language direction {project.source_language}->{project.target_language}"
        ], {}

    if cert_level_rank(direction.certification_level) < cert_level_rank(project.min_certification_level):
        return False, [
            f"certification '{direction.certification_level}' below required "
            f"'{project.min_certification_level}'"
        ], {}

    proj_client = project.client_name.lower().strip()
    for blocked in talent.blocked_clients:
        if blocked.client_name.lower().strip() == proj_client:
            return False, [f"conflict of interest: blocked client '{project.client_name}'"], {}

    # Remaining capacity in every ISO week the project spans.
    capacity = float(talent.weekly_capacity_hours)
    week_alloc: dict[str, float] = {}
    for wk in project_weeks:
        needed = week_hours_needed(wk, project.start_date, project.end_date, float(project.estimated_hours))
        if needed <= 0:
            continue
        used = float(
            db.query(func.coalesce(func.sum(CapacityAllocation.hours_allocated), 0))
            .filter(
                CapacityAllocation.talent_id == talent.id,
                CapacityAllocation.week_start == wk,
            )
            .scalar()
            or 0.0
        )
        remaining = capacity - used
        if remaining + 1e-6 < needed:
            return False, [
                f"insufficient capacity week {wk}: need {needed:.1f}h, used {used:.1f}h, "
                f"capacity {capacity:.1f}h, remaining {remaining:.1f}h"
            ], {}
        week_alloc[wk.isoformat()] = round(needed, 2)

    return True, [], week_alloc


# --------------------------------------------------------------------------- #
# Soft scores (each returns 0-100 and reasons)
# --------------------------------------------------------------------------- #
def score_domain(talent: Talent, project_domain: str) -> tuple[int, list[str]]:
    target = project_domain.lower().strip()
    best_years = 0.0
    matched = []
    for d in talent.domains:
        if d.domain_name.lower().strip() == target:
            best_years = max(best_years, float(d.experience_years))
            matched.append(f"{d.domain_name}({d.experience_years}yr)")
    if best_years == 0:
        return 0, [f"no experience in domain '{project_domain}'"]
    if best_years >= 10:
        score = 100
    elif best_years >= 5:
        score = 80
    elif best_years >= 3:
        score = 60
    elif best_years >= 1:
        score = 40
    else:
        score = 20
    return score, [f"domain match: {', '.join(matched)} -> score {score}"]


def score_timezone(talent: Talent, project_tz: str, min_overlap: float) -> tuple[int, bool, list[str]]:
    overlap = daily_overlap_hours(talent.timezone, project_tz)
    if overlap + 1e-6 < min_overlap:
        return 0, False, [
            f"timezone overlap {overlap:.1f}h < required {min_overlap:.1f}h "
            f"({talent.timezone} vs {project_tz})"
        ]
    if overlap >= 8:
        score = 100
    elif overlap >= 6:
        score = 85
    elif overlap >= 4:
        score = 70
    else:
        score = 50
    return score, True, [f"timezone overlap {overlap:.1f}h -> score {score}"]


def score_budget(rate_cents: int, budget_cents: int, est_hours: float) -> tuple[int, bool, list[str]]:
    total_cost = int(round(rate_cents * est_hours))
    if total_cost > budget_cents:
        over = total_cost - budget_cents
        return 0, False, [
            f"budget overrun: cost {total_cost} > budget {budget_cents} cents (over by {over})"
        ]
    ratio = (total_cost / budget_cents) if budget_cents > 0 else 0.0
    if ratio <= 0.6:
        score = 100
    elif ratio <= 0.8:
        score = 90
    elif ratio <= 0.95:
        score = 75
    else:
        score = 60
    return score, True, [f"budget fit: {total_cost}/{budget_cents} cents ({ratio:.0%}) -> score {score}"]


def score_rating(talent: Talent) -> tuple[int, list[str]]:
    return talent.historical_rating, [f"historical rating {talent.historical_rating}"]


def score_load(
    db: Session, talent: Talent, project_weeks: list[date], project: Project
) -> tuple[int, bool, list[str]]:
    capacity = float(talent.weekly_capacity_hours)
    peak_ratio = 0.0
    peak_week = None
    for wk in project_weeks:
        needed = week_hours_needed(wk, project.start_date, project.end_date, float(project.estimated_hours))
        if needed <= 0:
            continue
        used = float(
            db.query(func.coalesce(func.sum(CapacityAllocation.hours_allocated), 0))
            .filter(
                CapacityAllocation.talent_id == talent.id,
                CapacityAllocation.week_start == wk,
            )
            .scalar()
            or 0.0
        )
        ratio = (used + needed) / capacity if capacity > 0 else 1.0
        if ratio > peak_ratio:
            peak_ratio, peak_week = ratio, wk
    if peak_ratio > 1.0 + 1e-6:
        return 0, False, [f"week of {peak_week}: projected load {peak_ratio:.0%} (overloaded)"]
    if peak_ratio <= 0.3:
        score = 100
    elif peak_ratio <= 0.5:
        score = 80
    elif peak_ratio <= 0.75:
        score = 60
    elif peak_ratio <= 0.9:
        score = 40
    else:
        score = 20
    return score, True, [f"peak load {peak_ratio:.0%} (week of {peak_week}) -> score {score}"]


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #
def run_matching(db: Session, project_id: int) -> dict[str, Any]:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        return {
            "results": [],
            "unmet_conditions": ["project does not exist"],
            "weights": None,
            "total_evaluated": 0,
            "total_passed": 0,
        }

    weights = resolve_weights(project)
    project_weeks = get_mondays_between(project.start_date, project.end_date)

    talents = (
        db.query(Talent)
        .options(
            selectinload(Talent.language_directions),
            selectinload(Talent.domains),
            selectinload(Talent.blocked_clients),
        )
        .all()
    )

    results: list[dict[str, Any]] = []
    fail_reasons: list[str] = []

    for talent in talents:
        passed_hard, hard_reasons, week_alloc = check_hard_filters(db, talent, project, project_weeks)
        if not passed_hard:
            results.append(
                {
                    "talent_id": talent.id,
                    "talent_name": talent.name,
                    "passed": False,
                    "score": 0,
                    "score_breakdown": {dim: 0 for dim in SCORE_DIMENSIONS}
                    | {"total": 0, "weights": weights},
                    "reasons": hard_reasons,
                    "week_allocations": {},
                }
            )
            fail_reasons.extend(hard_reasons)
            continue

        reasons: list[str] = []
        d_score, r = score_domain(talent, project.domain); reasons += r
        tz_score, tz_ok, r = score_timezone(talent, project.timezone, float(project.min_daily_overlap_hours)); reasons += r
        b_score, b_ok, r = score_budget(talent.hourly_rate_cents, project.budget_cents, float(project.estimated_hours)); reasons += r
        rt_score, r = score_rating(talent); reasons += r
        l_score, l_ok, r = score_load(db, talent, project_weeks, project); reasons += r

        raw = {
            "domain": d_score,
            "timezone": tz_score,
            "budget": b_score,
            "rating": rt_score,
            "load": l_score,
        }
        total = sum(raw[dim] * weights[dim] for dim in SCORE_DIMENSIONS) // 100

        # A candidate is eligible only if soft constraints that also gate feasibility
        # (overlap, budget, load) hold. These map back to concrete unmet conditions.
        passed = tz_ok and b_ok and l_ok
        if not passed:
            fail_reasons.extend(
                r for r in reasons if any(k in r for k in ("overlap", "overrun", "overloaded"))
            )

        results.append(
            {
                "talent_id": talent.id,
                "talent_name": talent.name,
                "passed": passed,
                "score": int(total),
                "score_breakdown": {**raw, "total": int(total), "weights": weights},
                "reasons": reasons,
                "week_allocations": week_alloc,
            }
        )

    # Passed first, then by descending score; excluded candidates keep their order after.
    results.sort(key=lambda x: (not x["passed"], -x["score"]))

    passed_candidates = [c for c in results if c["passed"]]
    unmet: list[str] = []
    if not passed_candidates:
        seen = set()
        for reason in fail_reasons:
            key = reason.split(":")[0]
            if key not in seen:
                seen.add(key)
                unmet.append(reason)
        if not unmet:
            unmet.append("no active talents available to evaluate")

    return {
        "results": results,
        "unmet_conditions": unmet,
        "weights": weights,
        "total_evaluated": len(results),
        "total_passed": len(passed_candidates),
    }
