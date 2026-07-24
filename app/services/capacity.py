from datetime import date, datetime, timedelta
from typing import Optional, Any
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models.models import (
    Talent, Project, CapacityAllocation, PublishedPlan, AuditLog, PROJECT_STATUS_CHOICES
)
from app.services.timezone_utils import (
    get_mondays_between, week_hours_needed, iso_week_start
)


class CapacityError(Exception):
    pass


def _compute_week_allocations(
    db: Session,
    talent_id: int,
    project: Project,
) -> list[tuple[date, float]]:
    weeks = get_mondays_between(project.start_date, project.end_date)
    allocations = []
    for wk in weeks:
        hours = week_hours_needed(wk, project.start_date, project.end_date, project.estimated_hours)
        if hours > 0:
            allocations.append((wk, hours))
    return allocations


def publish_plan_atomic(
    db: Session,
    project_id: int,
    talent_id: int,
    match_task_id: Optional[int] = None,
) -> PublishedPlan:
    talent = db.execute(
        select(Talent).where(Talent.id == talent_id).with_for_update()
    ).scalar_one_or_none()
    if not talent:
        raise CapacityError(f"talent {talent_id} not found")

    project = db.execute(
        select(Project).where(Project.id == project_id).with_for_update()
    ).scalar_one_or_none()
    if not project:
        raise CapacityError(f"project {project_id} not found")

    existing_plan = db.query(PublishedPlan).filter(
        PublishedPlan.project_id == project_id,
        PublishedPlan.status == "active",
    ).first()
    if existing_plan:
        raise CapacityError(f"project {project_id} already has an active plan with talent {existing_plan.talent_id}")

    if project.status not in ("matched", "draft", "matching"):
        raise CapacityError(f"project status '{project.status}' does not allow publishing")

    week_allocs = _compute_week_allocations(db, talent_id, project)

    for wk, hours in week_allocs:
        existing_rows = db.execute(
            select(CapacityAllocation)
            .where(
                and_(
                    CapacityAllocation.talent_id == talent_id,
                    CapacityAllocation.week_start == wk,
                )
            )
            .with_for_update()
        ).scalars().all()
        row = sum(a.hours_allocated for a in existing_rows)

        remaining = talent.weekly_capacity_hours - row
        if remaining < hours:
            raise CapacityError(
                f"insufficient capacity week {wk}: need {hours:.1f}h, remaining {remaining:.1f}h"
            )

    created_allocs = []
    for wk, hours in week_allocs:
        existing = db.query(CapacityAllocation).filter(
            CapacityAllocation.talent_id == talent_id,
            CapacityAllocation.project_id == project_id,
            CapacityAllocation.week_start == wk,
        ).first()
        if existing:
            existing.hours_allocated = hours
            created_allocs.append(existing)
        else:
            alloc = CapacityAllocation(
                talent_id=talent_id,
                project_id=project_id,
                week_start=wk,
                hours_allocated=hours,
            )
            db.add(alloc)
            created_allocs.append(alloc)

    plan = PublishedPlan(
        project_id=project_id,
        talent_id=talent_id,
        match_task_id=match_task_id,
        total_hours=project.estimated_hours,
        status="active",
    )
    db.add(plan)

    old_status = project.status
    project.status = "published"

    db.add(AuditLog(
        entity_type="project",
        entity_id=project_id,
        action="plan_published",
        old_values={"status": old_status},
        new_values={"status": "published", "talent_id": talent_id, "total_hours": project.estimated_hours},
    ))

    db.flush()
    return plan


def cancel_project(db: Session, project_id: int) -> Project:
    project = db.execute(
        select(Project).where(Project.id == project_id).with_for_update()
    ).scalar_one_or_none()
    if not project:
        raise CapacityError(f"project {project_id} not found")
    if project.status == "cancelled":
        return project

    old_status = project.status
    project.status = "cancelled"

    active_plans = db.query(PublishedPlan).filter(
        PublishedPlan.project_id == project_id,
        PublishedPlan.status == "active",
    ).all()

    released_talent_ids = set()
    for plan in active_plans:
        plan.status = "released"
        plan.released_at = datetime.utcnow()
        plan.release_reason = "project_cancelled"
        released_talent_ids.add(plan.talent_id)

    allocs = db.query(CapacityAllocation).filter(
        CapacityAllocation.project_id == project_id,
    ).all()
    for alloc in allocs:
        db.delete(alloc)

    db.add(AuditLog(
        entity_type="project",
        entity_id=project_id,
        action="project_cancelled",
        old_values={"status": old_status},
        new_values={"status": "cancelled", "released_talent_ids": list(released_talent_ids)},
    ))

    db.flush()
    return project


def adjust_project(
    db: Session,
    project_id: int,
    new_start: Optional[date] = None,
    new_end: Optional[date] = None,
    new_hours: Optional[float] = None,
) -> Project:
    project = db.execute(
        select(Project).where(Project.id == project_id).with_for_update()
    ).scalar_one_or_none()
    if not project:
        raise CapacityError(f"project {project_id} not found")
    if project.status == "cancelled":
        raise CapacityError("cannot adjust a cancelled project")

    old_values = {
        "start_date": project.start_date.isoformat(),
        "end_date": project.end_date.isoformat(),
        "estimated_hours": project.estimated_hours,
    }

    if new_start:
        project.start_date = new_start
    if new_end:
        project.end_date = new_end if new_end else project.end_date
    if new_hours is not None:
        project.estimated_hours = new_hours

    if project.end_date < project.start_date:
        raise CapacityError("end_date must be >= start_date")

    active_plans = db.query(PublishedPlan).filter(
        PublishedPlan.project_id == project_id,
        PublishedPlan.status == "active",
    ).all()

    if not active_plans:
        db.add(AuditLog(
            entity_type="project",
            entity_id=project_id,
            action="project_adjusted",
            old_values=old_values,
            new_values={
                "start_date": project.start_date.isoformat(),
                "end_date": project.end_date.isoformat(),
                "estimated_hours": project.estimated_hours,
            },
        ))
        db.flush()
        return project

    new_weeks = _compute_week_allocations(db, active_plans[0].talent_id, project)
    new_week_map = {wk: hrs for wk, hrs in new_weeks}

    for plan in active_plans:
        talent = db.execute(
            select(Talent).where(Talent.id == plan.talent_id).with_for_update()
        ).scalar_one()

        old_allocs = db.query(CapacityAllocation).filter(
            CapacityAllocation.talent_id == plan.talent_id,
            CapacityAllocation.project_id == project_id,
        ).all()
        old_week_map = {a.week_start: a.hours_allocated for a in old_allocs}

        all_affected_weeks = set(old_week_map.keys()) | set(new_week_map.keys())

        for wk in all_affected_weeks:
            old_h = old_week_map.get(wk, 0.0)
            new_h = new_week_map.get(wk, 0.0)
            delta = new_h - old_h
            if delta <= 0:
                continue
            other_rows = db.execute(
                select(CapacityAllocation)
                .where(
                    and_(
                        CapacityAllocation.talent_id == plan.talent_id,
                        CapacityAllocation.week_start == wk,
                        CapacityAllocation.project_id != project_id,
                    )
                )
            ).scalars().all()
            other_used = sum(a.hours_allocated for a in other_rows)
            new_total = other_used + new_h
            if new_total > talent.weekly_capacity_hours:
                remaining = talent.weekly_capacity_hours - other_used - old_h
                raise CapacityError(
                    f"adjustment would overload talent {plan.talent_id} week {wk}: "
                    f"need {delta:+.1f}h additional, but only {remaining:.1f}h available"
                )

        for alloc in old_allocs:
            if alloc.week_start in new_week_map:
                alloc.hours_allocated = new_week_map[alloc.week_start]
            else:
                db.delete(alloc)

        for wk, hrs in new_weeks:
            if wk not in old_week_map:
                db.add(CapacityAllocation(
                    talent_id=plan.talent_id,
                    project_id=project_id,
                    week_start=wk,
                    hours_allocated=hrs,
                ))

        plan.total_hours = project.estimated_hours

    db.add(AuditLog(
        entity_type="project",
        entity_id=project_id,
        action="project_adjusted",
        old_values=old_values,
        new_values={
            "start_date": project.start_date.isoformat(),
            "end_date": project.end_date.isoformat(),
            "estimated_hours": project.estimated_hours,
        },
    ))

    db.flush()
    return project


def get_capacity_calendar(db: Session, talent_id: int, weeks_back: int = 4, weeks_forward: int = 12) -> dict[str, Any]:
    talent = db.query(Talent).filter(Talent.id == talent_id).first()
    if not talent:
        raise CapacityError(f"talent {talent_id} not found")

    today = date.today()
    start_wk = iso_week_start(today) - timedelta(weeks=weeks_back)
    end_wk = iso_week_start(today) + timedelta(weeks=weeks_forward)

    allocs = db.query(CapacityAllocation).filter(
        CapacityAllocation.talent_id == talent_id,
        CapacityAllocation.week_start >= start_wk,
        CapacityAllocation.week_start <= end_wk,
    ).all()

    proj_ids = {a.project_id for a in allocs}
    proj_map = {}
    if proj_ids:
        projs = db.query(Project).filter(Project.id.in_(proj_ids)).all()
        proj_map = {p.id: p.name for p in projs}

    week_data = {}
    for a in allocs:
        wk_str = a.week_start.isoformat()
        if wk_str not in week_data:
            week_data[wk_str] = {"week_start": a.week_start, "total_used": 0.0, "entries": []}
        week_data[wk_str]["total_used"] += a.hours_allocated
        week_data[wk_str]["entries"].append({
            "week_start": a.week_start,
            "hours_allocated": a.hours_allocated,
            "project_id": a.project_id,
            "project_name": proj_map.get(a.project_id, f"project-{a.project_id}"),
        })

    weeks = []
    cur = start_wk
    while cur <= end_wk:
        wk_str = cur.isoformat()
        info = week_data.get(wk_str)
        if info:
            weeks.append(info)
        else:
            weeks.append({"week_start": cur, "total_used": 0.0, "entries": []})
        cur += timedelta(days=7)

    return {
        "talent_id": talent.id,
        "talent_name": talent.name,
        "weekly_capacity_hours": talent.weekly_capacity_hours,
        "weeks": weeks,
    }
