from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import Optional

from app.db.session import get_db
from app.models.models import Project, AuditLog
from app.schemas.schemas import (
    ProjectCreate, ProjectUpdate, ProjectResponse, MessageResponse,
    AdjustProjectRequest
)
from app.services.capacity import (
    CapacityError, cancel_project as svc_cancel, adjust_project as svc_adjust
)

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(data: ProjectCreate, db: Session = Depends(get_db)):
    weights = data.weights_config.model_dump() if data.weights_config else None
    project = Project(
        name=data.name,
        client_name=data.client_name,
        source_language=data.source_language,
        target_language=data.target_language,
        domain=data.domain,
        start_date=data.start_date,
        end_date=data.end_date,
        estimated_hours=data.estimated_hours,
        budget_cents=data.budget_cents,
        required_role=data.required_role,
        min_certification_level=data.min_certification_level,
        min_daily_overlap_hours=data.min_daily_overlap_hours,
        timezone=data.timezone,
        weights_config=weights,
    )
    db.add(project)
    db.flush()
    db.add(AuditLog(
        entity_type="project",
        entity_id=project.id,
        action="project_created",
        new_values={"name": project.name},
    ))
    db.commit()
    db.refresh(project)
    return project


@router.get("", response_model=list[ProjectResponse])
def list_projects(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    return db.query(Project).offset(skip).limit(limit).all()


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(project_id: int, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="project not found")
    return p


@router.put("/{project_id}", response_model=ProjectResponse)
def update_project(project_id: int, data: ProjectUpdate, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == project_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="project not found")
    old_values = {}
    update_data = data.model_dump(exclude_unset=True)
    for k, v in update_data.items():
        old_values[k] = str(getattr(p, k))
        setattr(p, k, v)
    db.add(AuditLog(
        entity_type="project", entity_id=p.id, action="project_updated",
        old_values=old_values, new_values=update_data,
    ))
    db.commit()
    db.refresh(p)
    return p


@router.post("/{project_id}/cancel", response_model=ProjectResponse)
def cancel_project(project_id: int, db: Session = Depends(get_db)):
    try:
        p = svc_cancel(db, project_id)
        db.commit()
        return p
    except CapacityError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{project_id}/adjust", response_model=ProjectResponse)
def adjust_project(project_id: int, data: AdjustProjectRequest, db: Session = Depends(get_db)):
    try:
        p = svc_adjust(
            db, project_id,
            new_start=data.new_start_date,
            new_end=data.new_end_date,
            new_hours=data.new_estimated_hours,
        )
        db.commit()
        return p
    except CapacityError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
