from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import Optional

from app.db.session import get_db
from app.models.models import PublishedPlan, AuditLog, CapacityAllocation
from app.schemas.schemas import (
    PublishPlanRequest, PublishPlanResponse, CapacityCalendarResponse,
    AuditLogResponse, MessageResponse
)
from app.services.capacity import (
    CapacityError, publish_plan_atomic, get_capacity_calendar
)

router = APIRouter(prefix="/plans", tags=["plans"])


@router.post("/projects/{project_id}/publish", response_model=PublishPlanResponse, status_code=status.HTTP_201_CREATED)
def publish_plan(project_id: int, data: PublishPlanRequest, db: Session = Depends(get_db)):
    try:
        plan = publish_plan_atomic(db, project_id, data.talent_id, data.match_task_id)
        db.commit()
        db.refresh(plan)
        return plan
    except CapacityError as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e))


@router.get("/projects/{project_id}", response_model=list[PublishPlanResponse])
def list_project_plans(project_id: int, db: Session = Depends(get_db)):
    return db.query(PublishedPlan).filter(
        PublishedPlan.project_id == project_id
    ).order_by(PublishedPlan.id.desc()).all()


@router.get("/talents/{talent_id}/calendar", response_model=CapacityCalendarResponse)
def capacity_calendar(
    talent_id: int,
    weeks_back: int = 4,
    weeks_forward: int = 12,
    db: Session = Depends(get_db)
):
    try:
        return get_capacity_calendar(db, talent_id, weeks_back, weeks_forward)
    except CapacityError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/audit", response_model=list[AuditLogResponse])
def list_audit_logs(
    entity_type: Optional[str] = None,
    entity_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 200,
    db: Session = Depends(get_db)
):
    q = db.query(AuditLog)
    if entity_type:
        q = q.filter(AuditLog.entity_type == entity_type)
    if entity_id:
        q = q.filter(AuditLog.entity_id == entity_id)
    return q.order_by(AuditLog.id.desc()).offset(skip).limit(limit).all()
