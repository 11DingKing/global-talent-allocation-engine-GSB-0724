from datetime import date, datetime, timedelta
from typing import Optional, Any
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, selectinload

from app.models.models import (
    Talent, TalentLanguageDirection, TalentDomain, TalentBlockedClient,
    Project, CapacityAllocation, CERT_LEVELS
)
from app.services.timezone_utils import (
    daily_overlap_hours, week_hours_needed, get_mondays_between, cert_level_rank
)
from app.core.config import settings


def _get_weights(project: Project) -> dict[str, int]:
    if project.weights_config:
        return {
            "domain": project.weights_config.get("domain", settings.DEFAULT_WEIGHT_DOMAIN),
            "timezone": project.weights_config.get("timezone", settings.DEFAULT_WEIGHT_TIMEZONE),
            "budget": project.weights_config.get("budget", settings.DEFAULT_WEIGHT_BUDGET),
            "rating": project.weights_config.get("rating", settings.DEFAULT_WEIGHT_RATING),
            "load": project.weights_config.get("load", settings.DEFAULT_WEIGHT_LOAD),
        }
    return settings.get_default_weights()


def _score_domain(talent: Talent, project_domain: str) -> tuple[int, list[str]]:
    reasons = []
    best_years = 0.0
    matching_domains = []
    for d in talent.domains:
        if d.domain_name.lower().strip() == project_domain.lower().strip():
            best_years = max(best_years, d.experience_years)
            matching_domains.append(f"{d.domain_name}({d.experience_years}yr)")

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
    reasons.append(f"domain match: {', '.join(matching_domains)} -> score {score}")
    return score, reasons


def _score_timezone(talent: Talent, project_tz: str, min_overlap: float) -> tuple[int, bool, list[str]]:
    reasons = []
    overlap = daily_overlap_hours(talent.timezone, project_tz)
    if overlap < min_overlap:
        reasons.append(f"timezone overlap {overlap:.1f}h < required {min_overlap:.1f}h")
        return 0, False, reasons
    if overlap >= 8:
        score = 100
    elif overlap >= 6:
        score = 85
    elif overlap >= 4:
        score = 70
    elif overlap >= min_overlap:
        score = 50
    else:
        score = 0
    reasons.append(f"timezone overlap {overlap:.1f}h -> score {score}")
    return score, True, reasons


def _score_budget(talent_rate_cents: int, project_budget_cents: int, est_hours: float) -> tuple[int, list[str]]:
    reasons = []
    total_cost = talent_rate_cents * est_hours
    if total_cost <= project_budget_cents:
        ratio = total_cost / project_budget_cents if project_budget_cents > 0 else 0
        if ratio <= 0.6:
            score = 100
        elif ratio <= 0.8:
            score = 90
        elif ratio <= 0.95:
            score = 75
        else:
            score = 60
        reasons.append(f"budget fit: {total_cost}/{project_budget_cents} cents ({ratio:.0%}) -> score {score}")
        return score, reasons
    else:
        over = total_cost - project_budget_cents
        reasons.append(f"budget overrun: {total_cost} > {project_budget_cents} cents (over by {over})")
        return 0, reasons


def _score_rating(talent: Talent) -> tuple[int, list[str]]:
    score = talent.historical_rating
    return score, [f"historical rating {score}"]


def _score_load(db: Session, talent: Talent, project_weeks: list[date], project: Project) -> tuple[int, list[str]]:
    reasons = []
    total_capacity = talent.weekly_capacity_hours
    max_load_ratio = 0.0
    max_week = None

    for wk in project_weeks:
        hours_needed = week_hours_needed(wk, project.start_date, project.end_date, project.estimated_hours)
        if hours_needed <= 0:
            continue
        used = db.query(func.coalesce(func.sum(CapacityAllocation.hours_allocated), 0)).filter(
            CapacityAllocation.talent_id == talent.id,
            CapacityAllocation.week_start == wk,
        ).scalar() or 0.0
        used += hours_needed
        ratio = used / total_capacity if total_capacity > 0 else 1.0
        if ratio > max_load_ratio:
            max_load_ratio = ratio
            max_week = wk

    if max_load_ratio > 1.0:
        reasons.append(f"week starting {max_week}: capacity would be {max_load_ratio:.0%} (overloaded)")
        return 0, reasons

    if max_load_ratio <= 0.3:
        score = 100
    elif max_load_ratio <= 0.5:
        score = 80
    elif max_load_ratio <= 0.75:
        score = 60
    elif max_load_ratio <= 0.9:
        score = 40
    else:
        score = 20
    reasons.append(f"peak load {max_load_ratio:.0%} (week of {max_week}) -> score {score}")
    return score, reasons


def _check_hard_filters(
    db: Session,
    talent: Talent,
    project: Project,
    project_weeks: list[date],
) -> tuple[bool, list[str], dict[str, float]]:
    reasons = []

    dir_match = None
    for d in talent.language_directions:
        if (d.source_language == project.source_language and
                d.target_language == project.target_language):
            dir_match = d
            break
    if dir_match is None:
        reasons.append(
            f"no language direction {project.source_language}->{project.target_language}"
        )
        return False, reasons, {}

    if cert_level_rank(dir_match.certification_level) < cert_level_rank(project.min_certification_level):
        reasons.append(
            f"certification '{dir_match.certification_level}' below required '{project.min_certification_level}'"
        )
        return False, reasons, {}

    for blocked in talent.blocked_clients:
        if blocked.client_name.lower().strip() == project.client_name.lower().strip():
            reasons.append(f"conflict of interest: blocked client '{project.client_name}'")
            return False, reasons, {}

    week_allocations = {}
    total_capacity = talent.weekly_capacity_hours
    for wk in project_weeks:
        hours_needed = week_hours_needed(wk, project.start_date, project.end_date, project.estimated_hours)
        if hours_needed <= 0:
            week_allocations[wk.isoformat()] = 0.0
            continue
        used = db.query(func.coalesce(func.sum(CapacityAllocation.hours_allocated), 0)).filter(
            CapacityAllocation.talent_id == talent.id,
            CapacityAllocation.week_start == wk,
        ).scalar() or 0.0
        remaining = total_capacity - used
        if remaining < hours_needed:
            reasons.append(
                f"insufficient capacity week {wk}: need {hours_needed:.1f}h, "
                f"used {used:.1f}h, capacity {total_capacity:.1f}h, remaining {remaining:.1f}h"
            )
            return False, reasons, {}
        week_allocations[wk.isoformat()] = hours_needed

    if not talent.is_active:
        reasons.append("talent is inactive")
        return False, reasons, {}

    return True, reasons, week_allocations


def run_matching(db: Session, project_id: int) -> dict[str, Any]:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        return {"error": "project not found", "results": [], "unmet_conditions": ["project does not exist"]}

    weights = _get_weights(project)
    project_weeks = get_mondays_between(project.start_date, project.end_date)

    talents = db.query(Talent).options(
        selectinload(Talent.language_directions),
        selectinload(Talent.domains),
        selectinload(Talent.blocked_clients),
    ).filter(Talent.is_active == True).all()

    candidates = []
    all_fail_reasons = []

    for talent in talents:
        passed, hard_reasons, week_alloc = _check_hard_filters(db, talent, project, project_weeks)

        if not passed:
            entry = {
                "talent_id": talent.id,
                "talent_name": talent.name,
                "passed": False,
                "score": 0,
                "score_breakdown": {"domain": 0, "timezone": 0, "budget": 0, "rating": 0, "load": 0, "total": 0},
                "reasons": hard_reasons,
                "week_allocations": week_alloc,
            }
            candidates.append(entry)
            all_fail_reasons.extend(hard_reasons)
            continue

        reasons = []
        d_score, d_reasons = _score_domain(talent, project.domain)
        reasons.extend(d_reasons)
        tz_score, tz_ok, tz_reasons = _score_timezone(
            talent, project.timezone, project.min_daily_overlap_hours
        )
        reasons.extend(tz_reasons)
        b_score, b_reasons = _score_budget(talent.hourly_rate_cents, project.budget_cents, project.estimated_hours)
        reasons.extend(b_reasons)
        r_score, r_reasons = _score_rating(talent)
        reasons.extend(r_reasons)
        l_score, l_reasons = _score_load(db, talent, project_weeks, project)
        reasons.extend(l_reasons)

        total = (
            d_score * weights["domain"]
            + tz_score * weights["timezone"]
            + b_score * weights["budget"]
            + r_score * weights["rating"]
            + l_score * weights["load"]
        ) // 100

        passed_final = tz_ok and b_score > 0 and l_score > 0
        if not passed_final:
            all_fail_reasons.extend([r for r in reasons if "overlap" in r or "overrun" in r or "overload" in r])

        entry = {
            "talent_id": talent.id,
            "talent_name": talent.name,
            "passed": passed_final,
            "score": total,
            "score_breakdown": {
                "domain": d_score,
                "timezone": tz_score,
                "budget": b_score,
                "rating": r_score,
                "load": l_score,
                "total": total,
                "weights": weights,
            },
            "reasons": reasons,
            "week_allocations": week_alloc,
        }
        candidates.append(entry)

    candidates.sort(key=lambda x: (not x["passed"], -x["score"]))

    passed_candidates = [c for c in candidates if c["passed"]]
    unmet = []
    if not passed_candidates:
        seen = set()
        for r in all_fail_reasons:
            key = r.split(":")[0] if ":" in r else r
            if key not in seen:
                seen.add(key)
                unmet.append(r)
        if not unmet:
            unmet.append("no candidates passed all filters")

    return {
        "results": candidates,
        "unmet_conditions": unmet if not passed_candidates else [],
        "total_candidates_evaluated": len(candidates),
        "total_passed": len(passed_candidates),
    }
