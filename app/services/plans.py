from datetime import datetime
from typing import Dict, List, Optional
import threading

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.allocation import Allocation
from app.models.audit import AuditLog
from app.models.match import MatchTask
from app.models.project import Project
from app.models.talent import Talent
from app.services.audit import write_audit
from app.services.capacity import (
    CapacityError,
    _BOOK_LOCK,
    book_allocation,
    cancel_allocation,
    recalculate_allocation,
)
from app.services.timeutil import distribute_hours_by_week


class PlanPublishError(Exception):
    def __init__(self, message: str, failures: Optional[List[dict]] = None):
        super().__init__(message)
        self.failures = failures or []


def _snapshot_project(p: Project) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "status": p.status,
        "start_date": p.start_date.isoformat(),
        "end_date": p.end_date.isoformat(),
        "estimated_hours": p.estimated_hours,
        "budget_cents": p.budget_cents,
    }


def publish_plan(
    db: Session,
    *,
    project_id: str,
    allocations: List[dict],
    match_task_id: Optional[str] = None,
    actor: Optional[str] = None,
) -> dict:
    project = db.get(Project, project_id)
    if project is None:
        raise PlanPublishError(f"Project {project_id} not found")
    if project.status == "cancelled":
        raise PlanPublishError("Cannot publish plan for a cancelled project")

    if not allocations:
        raise PlanPublishError("allocations list is empty")

    sorted_allocs = sorted(allocations, key=lambda a: a["talent_id"])

    created: List[Allocation] = []
    failures: List[dict] = []

    with _BOOK_LOCK:
        try:
            for item in sorted_allocs:
                talent_id = item["talent_id"]
                weekly_override = item.get("weekly_hours")
                total_hours = item.get("total_hours") or project.estimated_hours / max(1, len(allocations))
                try:
                    alloc = book_allocation(
                        db,
                        talent_id=talent_id,
                        project_id=project_id,
                        start_date=project.start_date,
                        end_date=project.end_date,
                        total_hours=float(total_hours),
                        match_task_id=match_task_id,
                        weekly_override=weekly_override,
                    )
                    created.append(alloc)
                except CapacityError as e:
                    failures.append({"talent_id": talent_id, **e.detail})
                    raise

            project.status = "published"
            write_audit(
                db,
                entity_type="project",
                entity_id=project_id,
                action="plan_published",
                before=None,
                after={"allocations": [a.id for a in created]},
                actor=actor,
            )
            db.commit()
        except Exception as e:
            db.rollback()
            if failures:
                raise PlanPublishError("Plan publishing failed due to capacity conflicts", failures=failures) from e
            raise PlanPublishError(f"Plan publishing failed: {e}") from e

    return {
        "project_id": project_id,
        "allocation_ids": [a.id for a in created],
        "allocations": [
            {
                "id": a.id,
                "talent_id": a.talent_id,
                "weekly_hours": a.weekly_hours,
                "total_hours": a.total_hours,
            }
            for a in created
        ],
    }


def cancel_project(db: Session, project_id: str, reason: str = "cancelled", actor: Optional[str] = None) -> dict:
    project = db.get(Project, project_id)
    if project is None:
        raise PlanPublishError(f"Project {project_id} not found")

    before = _snapshot_project(project)
    project.status = "cancelled"
    project.cancelled_at = datetime.utcnow()

    stmt = select(Allocation).where(
        Allocation.project_id == project_id, Allocation.status == "active"
    )
    allocs = list(db.scalars(stmt).all())
    for a in allocs:
        cancel_allocation(db, a, reason=reason)

    write_audit(
        db,
        entity_type="project",
        entity_id=project_id,
        action="project_cancelled",
        before=before,
        after=_snapshot_project(project),
        actor=actor,
    )
    db.commit()
    return {
        "project_id": project_id,
        "cancelled_allocations": [a.id for a in allocs],
        "status": "cancelled",
    }


def cancel_allocation_api(db: Session, allocation_id: str, reason: str = "cancelled",
                          actor: Optional[str] = None) -> dict:
    alloc = db.get(Allocation, allocation_id)
    if alloc is None:
        raise PlanPublishError(f"Allocation {allocation_id} not found")
    if alloc.status != "active":
        raise PlanPublishError(f"Allocation {allocation_id} is not active")
    before = {
        "id": alloc.id,
        "status": alloc.status,
        "weekly_hours": alloc.weekly_hours,
    }
    cancel_allocation(db, alloc, reason=reason)
    write_audit(
        db,
        entity_type="allocation",
        entity_id=allocation_id,
        action="allocation_cancelled",
        before=before,
        after={"status": alloc.status, "cancel_reason": alloc.cancel_reason},
        actor=actor,
    )
    db.commit()
    return {"allocation_id": allocation_id, "status": "cancelled", "reason": reason}


def adjust_project(db: Session, project_id: str, *, start_date=None, end_date=None,
                   estimated_hours=None, actor: Optional[str] = None) -> dict:
    project = db.get(Project, project_id)
    if project is None:
        raise PlanPublishError(f"Project {project_id} not found")
    if project.status == "cancelled":
        raise PlanPublishError("Cannot adjust a cancelled project")

    before = _snapshot_project(project)

    new_start = start_date or project.start_date
    new_end = end_date or project.end_date
    new_hours = estimated_hours if estimated_hours is not None else project.estimated_hours

    if new_end < new_start:
        raise PlanPublishError("end_date must be on or after start_date")

    project.start_date = new_start
    project.end_date = new_end
    project.estimated_hours = new_hours

    stmt = select(Allocation).where(
        Allocation.project_id == project_id, Allocation.status == "active"
    )
    allocs = list(db.scalars(stmt).all())

    per_talent_hours = {}
    if allocs:
        remaining = float(new_hours)
        for a in allocs:
            share = a.total_hours / max(0.0001, sum(x.total_hours for x in allocs))
            per_talent_hours[a.id] = round(remaining * share, 4)
        correction = round(new_hours - sum(per_talent_hours.values()), 4)
        if allocs:
            per_talent_hours[allocs[0].id] = round(per_talent_hours[allocs[0].id] + correction, 4)

    results = []
    for a in allocs:
        res = recalculate_allocation(
            db, a, new_start, new_end, per_talent_hours.get(a.id, a.total_hours)
        )
        results.append({"allocation_id": a.id, **res})

    write_audit(
        db,
        entity_type="project",
        entity_id=project_id,
        action="project_adjusted",
        before=before,
        after=_snapshot_project(project),
        actor=actor,
    )
    db.commit()
    return {
        "project_id": project_id,
        "start_date": new_start.isoformat(),
        "end_date": new_end.isoformat(),
        "estimated_hours": new_hours,
        "allocation_results": results,
    }
