"""Capacity reservation and plan lifecycle.

Concurrency model: every mutation of a talent's weekly capacity takes a
``SELECT ... FOR UPDATE`` row lock on the talent row first, then re-reads the
week's existing allocations under that lock. Two concurrent publishes that target
the same talent therefore serialize, so a natural week can never be over-committed
and two projects cannot double-book the same capacity. A partial unique index also
guarantees at most one active plan per project.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Optional

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models.models import (
    AuditLog,
    CapacityAllocation,
    Project,
    PublishedPlan,
    Talent,
)
from app.services.timezone_utils import get_mondays_between, iso_week_start, week_hours_needed

EPS = 1e-6


class CapacityError(Exception):
    """Raised when a capacity/plan invariant would be violated."""


def _weekly_plan(project: Project) -> list[tuple[date, float]]:
    """Hours the project needs in each ISO week it spans (skipping empty weeks)."""
    plan = []
    for wk in get_mondays_between(project.start_date, project.end_date):
        hours = week_hours_needed(wk, project.start_date, project.end_date, float(project.estimated_hours))
        if hours > EPS:
            plan.append((wk, round(hours, 2)))
    return plan


def _used_by_others(db: Session, talent_id: int, week_start: date, exclude_project_id: Optional[int]) -> float:
    """Sum of a talent's allocated hours in a week, optionally excluding one project.

    Must be called while holding the talent row lock.
    """
    q = select(func.coalesce(func.sum(CapacityAllocation.hours_allocated), 0)).where(
        CapacityAllocation.talent_id == talent_id,
        CapacityAllocation.week_start == week_start,
    )
    if exclude_project_id is not None:
        q = q.where(CapacityAllocation.project_id != exclude_project_id)
    return float(db.execute(q).scalar_one() or 0.0)


# --------------------------------------------------------------------------- #
# Publish
# --------------------------------------------------------------------------- #
def publish_plan_atomic(
    db: Session,
    project_id: int,
    talent_id: int,
    match_task_id: Optional[int] = None,
    score: Optional[int] = None,
) -> PublishedPlan:
    """Atomically reserve capacity and publish a plan for (project, talent)."""
    # Lock talent first, then project, in a stable order to avoid deadlocks.
    talent = db.execute(
        select(Talent).where(Talent.id == talent_id).with_for_update()
    ).scalar_one_or_none()
    if not talent:
        raise CapacityError(f"talent {talent_id} not found")
    if not talent.is_active:
        raise CapacityError(f"talent {talent_id} is inactive")

    project = db.execute(
        select(Project).where(Project.id == project_id).with_for_update()
    ).scalar_one_or_none()
    if not project:
        raise CapacityError(f"project {project_id} not found")

    if project.status not in ("draft", "matching", "matched"):
        raise CapacityError(f"project status '{project.status}' does not allow publishing")

    existing = db.execute(
        select(PublishedPlan).where(
            PublishedPlan.project_id == project_id,
            PublishedPlan.status == "active",
        )
    ).scalar_one_or_none()
    if existing:
        raise CapacityError(
            f"project {project_id} already has an active plan with talent {existing.talent_id}"
        )

    capacity = float(talent.weekly_capacity_hours)
    weekly = _weekly_plan(project)

    # Pre-check every week under the lock before writing anything.
    for wk, hours in weekly:
        used = _used_by_others(db, talent_id, wk, exclude_project_id=project_id)
        if used + hours > capacity + EPS:
            raise CapacityError(
                f"insufficient capacity week {wk}: need {hours:.1f}h, "
                f"used {used:.1f}h, capacity {capacity:.1f}h"
            )

    for wk, hours in weekly:
        row = db.execute(
            select(CapacityAllocation).where(
                and_(
                    CapacityAllocation.talent_id == talent_id,
                    CapacityAllocation.project_id == project_id,
                    CapacityAllocation.week_start == wk,
                )
            )
        ).scalar_one_or_none()
        if row:
            row.hours_allocated = hours
        else:
            db.add(
                CapacityAllocation(
                    talent_id=talent_id,
                    project_id=project_id,
                    week_start=wk,
                    hours_allocated=hours,
                )
            )

    plan = PublishedPlan(
        project_id=project_id,
        talent_id=talent_id,
        match_task_id=match_task_id,
        total_hours=float(project.estimated_hours),
        score=score,
        status="active",
    )
    db.add(plan)

    old_status = project.status
    project.status = "published"
    db.add(
        AuditLog(
            entity_type="project",
            entity_id=project_id,
            action="plan_published",
            old_values={"status": old_status},
            new_values={
                "status": "published",
                "talent_id": talent_id,
                "total_hours": float(project.estimated_hours),
                "weeks": [wk.isoformat() for wk, _ in weekly],
            },
        )
    )
    db.flush()
    return plan


# --------------------------------------------------------------------------- #
# Cancel
# --------------------------------------------------------------------------- #
def cancel_project(db: Session, project_id: int) -> Project:
    """Cancel a project, releasing any active plan and freeing its capacity."""
    project = db.execute(
        select(Project).where(Project.id == project_id).with_for_update()
    ).scalar_one_or_none()
    if not project:
        raise CapacityError(f"project {project_id} not found")
    if project.status == "cancelled":
        return project

    old_status = project.status
    project.status = "cancelled"

    active_plans = db.execute(
        select(PublishedPlan).where(
            PublishedPlan.project_id == project_id,
            PublishedPlan.status == "active",
        )
    ).scalars().all()

    released_talents = []
    for plan in active_plans:
        # Lock talent so capacity release serializes against concurrent publishes.
        db.execute(select(Talent).where(Talent.id == plan.talent_id).with_for_update())
        plan.status = "released"
        plan.released_at = datetime.utcnow()
        plan.release_reason = "project_cancelled"
        released_talents.append(plan.talent_id)

    allocs = db.execute(
        select(CapacityAllocation).where(CapacityAllocation.project_id == project_id)
    ).scalars().all()
    for alloc in allocs:
        db.delete(alloc)

    db.add(
        AuditLog(
            entity_type="project",
            entity_id=project_id,
            action="project_cancelled",
            old_values={"status": old_status},
            new_values={"status": "cancelled", "released_talent_ids": released_talents},
        )
    )
    db.flush()
    return project


# --------------------------------------------------------------------------- #
# Adjust (dates / hours) with recomputed reservations
# --------------------------------------------------------------------------- #
def adjust_project(
    db: Session,
    project_id: int,
    new_start: Optional[date] = None,
    new_end: Optional[date] = None,
    new_hours: Optional[float] = None,
) -> Project:
    """Re-schedule or re-scope a project and recompute any active reservations.

    Validates that the new per-week demand still fits alongside the talent's other
    commitments; if it would overload any week, the whole adjustment is rejected.
    """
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
        "estimated_hours": float(project.estimated_hours),
    }

    if new_start is not None:
        project.start_date = new_start
    if new_end is not None:
        project.end_date = new_end
    if new_hours is not None:
        project.estimated_hours = new_hours
    if project.end_date < project.start_date:
        raise CapacityError("end_date must be >= start_date")

    new_values = {
        "start_date": project.start_date.isoformat(),
        "end_date": project.end_date.isoformat(),
        "estimated_hours": float(project.estimated_hours),
    }

    active_plans = db.execute(
        select(PublishedPlan).where(
            PublishedPlan.project_id == project_id,
            PublishedPlan.status == "active",
        )
    ).scalars().all()

    if active_plans:
        new_weekly = dict(_weekly_plan(project))
        for plan in active_plans:
            talent = db.execute(
                select(Talent).where(Talent.id == plan.talent_id).with_for_update()
            ).scalar_one()
            capacity = float(talent.weekly_capacity_hours)

            existing = db.execute(
                select(CapacityAllocation).where(
                    CapacityAllocation.talent_id == plan.talent_id,
                    CapacityAllocation.project_id == project_id,
                )
            ).scalars().all()
            old_weekly = {a.week_start: float(a.hours_allocated) for a in existing}

            # Validate every affected week against other projects' usage.
            for wk in set(old_weekly) | set(new_weekly):
                new_h = new_weekly.get(wk, 0.0)
                if new_h <= 0:
                    continue
                used_others = _used_by_others(db, plan.talent_id, wk, exclude_project_id=project_id)
                if used_others + new_h > capacity + EPS:
                    raise CapacityError(
                        f"adjustment would overload talent {plan.talent_id} week {wk}: "
                        f"need {new_h:.1f}h, others use {used_others:.1f}h, capacity {capacity:.1f}h"
                    )

            # Apply: update/keep, delete removed weeks, insert new weeks.
            for alloc in existing:
                if alloc.week_start in new_weekly:
                    alloc.hours_allocated = new_weekly[alloc.week_start]
                else:
                    db.delete(alloc)
            for wk, hours in new_weekly.items():
                if wk not in old_weekly:
                    db.add(
                        CapacityAllocation(
                            talent_id=plan.talent_id,
                            project_id=project_id,
                            week_start=wk,
                            hours_allocated=hours,
                        )
                    )
            plan.total_hours = float(project.estimated_hours)

    db.add(
        AuditLog(
            entity_type="project",
            entity_id=project_id,
            action="project_adjusted",
            old_values=old_values,
            new_values=new_values,
        )
    )
    db.flush()
    return project


# --------------------------------------------------------------------------- #
# Capacity calendar
# --------------------------------------------------------------------------- #
def get_capacity_calendar(
    db: Session, talent_id: int, weeks_back: int = 4, weeks_forward: int = 12
) -> dict[str, Any]:
    talent = db.query(Talent).filter(Talent.id == talent_id).first()
    if not talent:
        raise CapacityError(f"talent {talent_id} not found")

    capacity = float(talent.weekly_capacity_hours)
    start_wk = iso_week_start(date.today()) - timedelta(weeks=weeks_back)
    end_wk = iso_week_start(date.today()) + timedelta(weeks=weeks_forward)

    allocs = (
        db.query(CapacityAllocation)
        .filter(
            CapacityAllocation.talent_id == talent_id,
            CapacityAllocation.week_start >= start_wk,
            CapacityAllocation.week_start <= end_wk,
        )
        .all()
    )
    project_ids = {a.project_id for a in allocs}
    names = {
        p.id: p.name
        for p in (db.query(Project).filter(Project.id.in_(project_ids)).all() if project_ids else [])
    }

    by_week: dict[date, dict[str, Any]] = {}
    for a in allocs:
        info = by_week.setdefault(a.week_start, {"total_used": 0.0, "entries": []})
        info["total_used"] += float(a.hours_allocated)
        info["entries"].append(
            {
                "hours_allocated": float(a.hours_allocated),
                "project_id": a.project_id,
                "project_name": names.get(a.project_id, f"project-{a.project_id}"),
            }
        )

    weeks = []
    cur = start_wk
    while cur <= end_wk:
        info = by_week.get(cur, {"total_used": 0.0, "entries": []})
        weeks.append(
            {
                "week_start": cur,
                "total_used": round(info["total_used"], 2),
                "remaining": round(capacity - info["total_used"], 2),
                "entries": info["entries"],
            }
        )
        cur += timedelta(days=7)

    return {
        "talent_id": talent.id,
        "talent_name": talent.name,
        "weekly_capacity_hours": capacity,
        "weeks": weeks,
    }
