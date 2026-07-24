from datetime import datetime
from typing import Dict, List, Optional
import threading

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.allocation import Allocation
from app.models.talent import Talent
from app.services.timeutil import distribute_hours_by_week, weeks_in_range


_BOOK_LOCK = threading.RLock()


class CapacityError(Exception):
    def __init__(self, message: str, week: Optional[str] = None, used: Optional[float] = None,
                 requested: Optional[float] = None, capacity: Optional[float] = None):
        super().__init__(message)
        self.week = week
        self.used = used
        self.requested = requested
        self.capacity = capacity
        self.detail = {
            "message": message,
            "week": week,
            "used": used,
            "requested": requested,
            "capacity": capacity,
        }


def get_active_allocations_for_talent(db: Session, talent_id: str) -> List[Allocation]:
    stmt = select(Allocation).where(
        Allocation.talent_id == talent_id,
        Allocation.status == "active",
    )
    return list(db.scalars(stmt).all())


def sum_weekly_allocated(allocations: List[Allocation], weeks: Optional[List[str]] = None,
                         exclude_allocation_id: Optional[str] = None) -> Dict[str, float]:
    weekly: Dict[str, float] = {}
    for a in allocations:
        if exclude_allocation_id and a.id == exclude_allocation_id:
            continue
        if a.status != "active":
            continue
        for wk, hrs in (a.weekly_hours or {}).items():
            if weeks is not None and wk not in weeks:
                continue
            weekly[wk] = weekly.get(wk, 0.0) + float(hrs)
    return weekly


def get_talent_calendar(db: Session, talent: Talent, start: Optional = None, end: Optional = None):
    allocations = get_active_allocations_for_talent(db, talent.id)
    weeks = set()
    for a in allocations:
        weeks.update((a.weekly_hours or {}).keys())
    if start and end:
        weeks.update(weeks_in_range(start, end))
    weekly_alloc = sum_weekly_allocated(allocations)
    entries = []
    for wk in sorted(weeks):
        used = round(weekly_alloc.get(wk, 0.0), 4)
        capacity = float(talent.weekly_capacity_hours)
        entries.append({
            "week": wk,
            "capacity_hours": capacity,
            "allocated_hours": used,
            "available_hours": round(max(0.0, capacity - used), 4),
            "allocations": [
                {"project_id": a.project_id, "hours": a.weekly_hours.get(wk, 0.0), "allocation_id": a.id}
                for a in allocations if wk in (a.weekly_hours or {})
            ],
        })
    return entries


def check_capacity_for_weeks(
    weekly_capacity: float,
    new_weekly: Dict[str, float],
    existing_allocations: List[Allocation],
    exclude_allocation_id: Optional[str] = None,
) -> tuple[bool, List[dict]]:
    weeks = list(new_weekly.keys())
    used = sum_weekly_allocated(existing_allocations, weeks=weeks, exclude_allocation_id=exclude_allocation_id)
    failures = []
    ok = True
    for wk, req in new_weekly.items():
        cur = used.get(wk, 0.0)
        if cur + req > weekly_capacity + 1e-6:
            ok = False
            failures.append({
                "week": wk,
                "capacity": weekly_capacity,
                "already_allocated": round(cur, 4),
                "requested": round(req, 4),
                "shortfall": round(cur + req - weekly_capacity, 4),
            })
    return ok, failures


def book_allocation(
    db: Session,
    *,
    talent_id: str,
    project_id: str,
    start_date,
    end_date,
    total_hours: float,
    match_task_id: Optional[str] = None,
    weekly_override: Optional[Dict[str, float]] = None,
) -> Allocation:
    with _BOOK_LOCK:
        talent = db.get(Talent, talent_id)
        if talent is None:
            raise CapacityError(f"Talent {talent_id} not found")

        weekly = weekly_override or distribute_hours_by_week(start_date, end_date, total_hours)

        stmt = select(Talent).where(Talent.id == talent_id).with_for_update()
        talent = db.scalar(stmt)

        existing = get_active_allocations_for_talent(db, talent_id)
        ok, failures = check_capacity_for_weeks(float(talent.weekly_capacity_hours), weekly, existing)
        if not ok:
            f = failures[0]
            raise CapacityError(
                f"Capacity exceeded in week {f['week']}",
                week=f["week"], used=f["already_allocated"], requested=f["requested"], capacity=f["capacity"],
            )

        alloc = Allocation(
            project_id=project_id,
            talent_id=talent_id,
            match_task_id=match_task_id,
            start_date=start_date,
            end_date=end_date,
            weekly_hours=weekly,
            total_hours=total_hours,
            status="active",
        )
        db.add(alloc)
        db.flush()
        return alloc


def cancel_allocation(db: Session, allocation: Allocation, reason: str = "cancelled") -> None:
    allocation.status = "cancelled"
    allocation.cancelled_at = datetime.utcnow()
    allocation.cancel_reason = reason


def recalculate_allocation(db: Session, allocation: Allocation, new_start, new_end, new_total_hours) -> dict:
    talent = db.get(Talent, allocation.talent_id)
    if talent is None:
        return {"status": "error", "message": "talent_missing"}
    new_weekly = distribute_hours_by_week(new_start, new_end, new_total_hours)
    stmt = select(Talent).where(Talent.id == talent.id).with_for_update()
    db.scalar(stmt)
    existing = get_active_allocations_for_talent(db, talent.id)
    ok, failures = check_capacity_for_weeks(
        float(talent.weekly_capacity_hours), new_weekly, existing, exclude_allocation_id=allocation.id
    )
    if not ok:
        cancel_allocation(db, allocation, reason="capacity_over_after_adjustment")
        return {"status": "cancelled", "failures": failures}
    allocation.start_date = new_start
    allocation.end_date = new_end
    allocation.weekly_hours = new_weekly
    allocation.total_hours = new_total_hours
    return {"status": "updated", "weekly_hours": new_weekly}
