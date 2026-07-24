from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.allocation import Allocation
from app.schemas import AllocationOut, PublishPlanRequest
from app.services.audit import write_audit
from app.services.plans import cancel_allocation_api, publish_plan

router = APIRouter(prefix="/allocations", tags=["allocations"])


@router.post("/publish", response_model=dict)
def publish(payload: PublishPlanRequest, db: Session = Depends(get_db)):
    project_id = payload.project_id
    if payload.match_task_id:
        from app.models.match import MatchTask
        t = db.get(MatchTask, payload.match_task_id)
        if t is None:
            raise HTTPException(404, "match_task_not_found")
        if t.project_id != project_id:
            raise HTTPException(400, "match_task_project_mismatch")
    try:
        result = publish_plan(
            db,
            project_id=project_id,
            match_task_id=payload.match_task_id,
            allocations=[a.model_dump() for a in payload.allocations],
        )
        return result
    except Exception as e:
        raise HTTPException(409, str(e), detail=getattr(e, "failures", None))


@router.get("", response_model=List[AllocationOut])
def list_allocations(talent_id: str | None = None, project_id: str | None = None,
                     status_filter: str | None = None, db: Session = Depends(get_db)):
    stmt = select(Allocation)
    if talent_id:
        stmt = stmt.where(Allocation.talent_id == talent_id)
    if project_id:
        stmt = stmt.where(Allocation.project_id == project_id)
    if status_filter:
        stmt = stmt.where(Allocation.status == status_filter)
    return list(db.scalars(stmt).all())


@router.get("/{allocation_id}", response_model=AllocationOut)
def get_allocation(allocation_id: str, db: Session = Depends(get_db)):
    a = db.get(Allocation, allocation_id)
    if a is None:
        raise HTTPException(404, "allocation_not_found")
    return a


@router.post("/{allocation_id}/cancel", response_model=dict)
def cancel_allocation_endpoint(allocation_id: str, reason: str = "cancelled",
                               db: Session = Depends(get_db)):
    try:
        return cancel_allocation_api(db, allocation_id, reason=reason)
    except Exception as e:
        raise HTTPException(400, str(e))
