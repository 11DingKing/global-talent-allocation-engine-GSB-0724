from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.allocation import Allocation
from app.models.match import MatchResult, MatchTask
from app.models.project import Project
from app.models.talent import Talent
from app.services.capacity import check_capacity_for_weeks, get_active_allocations_for_talent
from app.services.timeutil import average_daily_overlap, distribute_hours_by_week


FILTER_LANGUAGE = "language_direction"
FILTER_CERTIFICATION = "certification"
FILTER_CONFLICT = "conflict_of_interest"
FILTER_CAPACITY = "remaining_capacity"

FILTER_LABELS = {
    FILTER_LANGUAGE: "语言方向不匹配",
    FILTER_CERTIFICATION: "认证等级不满足",
    FILTER_CONFLICT: "存在利益冲突(客户黑名单)",
    FILTER_CAPACITY: "剩余容量不足",
}


def _check_language(talent: Talent, project: Project) -> bool:
    for ld in talent.language_directions:
        if ld.source_language == project.source_language and ld.target_language == project.target_language:
            return True
    return False


def _check_certification(talent: Talent, project: Project) -> bool:
    for c in talent.certifications:
        if c.level >= project.min_certification_level:
            if c.expires_at is None or c.expires_at >= project.start_date:
                return True
    return False


def _check_conflict(talent: Talent, project: Project) -> bool:
    for b in talent.blacklisted_clients:
        if b.client_id == project.client_id:
            return False
    return True


def _domain_score(talent: Talent, project: Project) -> float:
    best = None
    for d in talent.domain_experiences:
        if d.domain == project.domain:
            base = (d.level / 5.0) * 60.0
            years_part = min(d.years, 10.0) / 10.0 * 40.0
            val = base + years_part
            if best is None or val > best:
                best = val
    return round(best if best is not None else 0.0, 2)


def _timezone_score(talent: Talent, project: Project) -> Tuple[float, float]:
    overlap = average_daily_overlap(
        talent.timezone, project.project_timezone, project.start_date, project.end_date
    )
    if overlap < project.min_daily_overlap_hours - 1e-6:
        return 0.0, round(overlap, 2)
    score = min(100.0, (overlap / 8.0) * 100.0)
    return round(score, 2), round(overlap, 2)


def _budget_score(talent: Talent, project: Project) -> float:
    cost_cents = talent.hourly_rate_cents * project.estimated_hours
    if cost_cents <= project.budget_cents:
        return 100.0
    if cost_cents <= 0:
        return 0.0
    return round(max(0.0, 100.0 * project.budget_cents / cost_cents), 2)


def _rating_score(talent: Talent) -> float:
    return round((talent.historical_rating / 5.0) * 100.0, 2)


def _load_balance_score(talent: Talent, project_weeks: list[str], existing: List[Allocation]) -> float:
    capacity = float(talent.weekly_capacity_hours)
    if capacity <= 0:
        return 0.0
    used_by_week: Dict[str, float] = {}
    for a in existing:
        if a.status != "active":
            continue
        for wk, hrs in (a.weekly_hours or {}).items():
            used_by_week[wk] = used_by_week.get(wk, 0.0) + float(hrs)
    utilizations = []
    for wk in project_weeks:
        used = used_by_week.get(wk, 0.0)
        utilizations.append(min(1.0, used / capacity))
    avg = sum(utilizations) / len(utilizations) if utilizations else 0.0
    return round((1.0 - avg) * 100.0, 2)


def evaluate_talent(
    talent: Talent,
    project: Project,
    weekly_needed: Dict[str, float],
    weights: Dict[str, int],
    existing: Optional[List[Allocation]] = None,
) -> Dict[str, Any]:
    failures: List[str] = []
    sub: Dict[str, float] = {}

    if not talent.active:
        failures.append("inactive_talent")

    if not _check_language(talent, project):
        failures.append(FILTER_LANGUAGE)
    if not _check_certification(talent, project):
        failures.append(FILTER_CERTIFICATION)
    if not _check_conflict(talent, project):
        failures.append(FILTER_CONFLICT)

    if existing is None:
        existing = []
    project_weeks = list(weekly_needed.keys())
    ok_capacity, cap_failures = check_capacity_for_weeks(
        float(talent.weekly_capacity_hours), weekly_needed, existing
    )
    if not ok_capacity:
        failures.append(FILTER_CAPACITY)

    sub["domain"] = _domain_score(talent, project)
    tz_score, overlap = _timezone_score(talent, project)
    sub["timezone"] = tz_score
    sub["timezone_overlap_hours"] = overlap
    sub["budget"] = _budget_score(talent, project)
    sub["rating"] = _rating_score(talent)
    sub["load_balance"] = _load_balance_score(talent, project_weeks, existing)

    weighted_total = 0.0
    for key in ("domain", "timezone", "budget", "rating", "load_balance"):
        weighted_total += sub[key] * (weights.get(key, 0) / 100.0)
    weighted_total = round(weighted_total, 2)

    passed = len(failures) == 0

    if passed:
        if overlap < project.min_daily_overlap_hours - 1e-6:
            reason = (
                f"入选: 总分 {weighted_total}/100。时区重叠 {overlap}h 低于最低 "
                f"{project.min_daily_overlap_hours}h, 时区子项为 0, 建议复核。"
            )
        else:
            reason = (
                f"入选: 总分 {weighted_total}/100, "
                f"领域 {sub['domain']}, 时区 {sub['timezone']}(重叠 {overlap}h), "
                f"预算 {sub['budget']}, 评分 {sub['rating']}, 负载 {sub['load_balance']}。"
            )
    else:
        parts = [FILTER_LABELS.get(f, f) for f in failures]
        detail_parts = []
        if FILTER_CAPACITY in failures and cap_failures:
            f0 = cap_failures[0]
            detail_parts.append(
                f"周 {f0['week']} 已占用 {f0['already_allocated']}h, 需 {f0['requested']}h, "
                f"容量 {f0['capacity']}h, 缺口 {f0['shortfall']}h"
            )
        if "inactive_talent" in failures:
            detail_parts.append("人才已停用")
        reason = "排除: " + "; ".join(parts + detail_parts)

    return {
        "talent_id": talent.id,
        "talent_name": talent.name,
        "passed": passed,
        "total_score": weighted_total,
        "sub_scores": sub,
        "filter_failures": failures,
        "reason": reason,
        "capacity_failures": cap_failures if not ok_capacity else [],
    }


def aggregate_no_candidate_reason(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    counter: Counter = Counter()
    capacity_issues = []
    for r in results:
        if r["passed"]:
            continue
        for f in r["filter_failures"]:
            counter[f] += 1
        for cf in r.get("capacity_failures", []):
            capacity_issues.append({"talent_id": r.get("talent_id"), **cf})
    summary = {FILTER_LABELS.get(k, k): v for k, v in counter.items()}
    return {
        "message": "无可行候选人",
        "filter_failure_counts": summary,
        "talents_evaluated": len(results),
        "capacity_issues": capacity_issues[:20],
    }


def run_matching(db: Session, match_task_id: str) -> MatchTask:
    task = db.get(MatchTask, match_task_id)
    if task is None:
        raise ValueError(f"MatchTask {match_task_id} not found")
    from datetime import datetime
    task.status = "running"
    task.started_at = datetime.utcnow()
    db.flush()

    project = db.get(Project, task.project_id)
    if project is None:
        task.status = "failed"
        task.error = "project_not_found"
        db.flush()
        return task

    weights = dict(task.weights)

    weekly_needed = distribute_hours_by_week(project.start_date, project.end_date, project.estimated_hours)

    stmt = select(Talent)
    talents = list(db.scalars(stmt).all())

    result_objs: List[MatchResult] = []
    raw_results: List[Dict[str, Any]] = []

    for talent in talents:
        existing = get_active_allocations_for_talent(db, talent.id)
        eval_result = evaluate_talent(talent, project, weekly_needed, weights, existing=existing)
        raw_results.append(eval_result)
        result_objs.append(
            MatchResult(
                match_task_id=task.id,
                talent_id=talent.id,
                talent_name=talent.name,
                passed=eval_result["passed"],
                total_score=eval_result["total_score"],
                sub_scores=eval_result["sub_scores"],
                filter_failures=eval_result["filter_failures"],
                reason=eval_result["reason"],
            )
        )

    for old in list(task.results):
        db.delete(old)
    db.flush()
    for ro in result_objs:
        db.add(ro)
    db.flush()

    passed_results = [r for r in raw_results if r["passed"]]
    if not passed_results:
        task.no_candidate_reason = aggregate_no_candidate_reason(raw_results)
    else:
        task.no_candidate_reason = None
    task.status = "completed"
    from datetime import datetime
    task.completed_at = datetime.utcnow()
    task.error = None
    db.flush()
    return task
