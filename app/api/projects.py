from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.models import Project
from app.schemas.schemas import (
    AdjustProjectRequest,
    ProjectCreate,
    ProjectResponse,
    ProjectUpdate,
)
from app.services import audit
from app.services.capacity import CapacityError, adjust_project as svc_adjust, cancel_project as svc_cancel

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(data: ProjectCreate, db: Session = Depends(get_db)):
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
        weights_config=data.weights_config.model_dump() if data.weights_config else None,
    )
    db.add(project)
    db.flush()
    audit.record(db, "project", project.id, "project_created", new_values={"name": project.name})
    db.commit()
    db.refresh(project)
    return project


@router.get("", response_model=list[ProjectResponse])
def list_projects(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    return db.query(Project).order_by(Project.id).offset(skip).limit(limit).all()


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(project_id: int, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="project not found")
    return project


@router.put("/{project_id}", response_model=ProjectResponse)
def update_project(project_id: int, data: ProjectUpdate, db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="project not found")

    update_data = data.model_dump(exclude_unset=True)
    weights = update_data.pop("weights_config", None)
    old_values = {k: str(getattr(project, k)) for k in update_data}
    for k, v in update_data.items():
        setattr(project, k, v)
    if weights is not None:
        project.weights_config = weights

    audit.record(db, "project", project.id, "project_updated", old_values=old_values, new_values=update_data)
    db.commit()
    db.refresh(project)
    return project


@router.post("/{project_id}/cancel", response_model=ProjectResponse)
def cancel_project(project_id: int, db: Session = Depends(get_db)):
    try:
        project = svc_cancel(db, project_id)
        db.commit()
        db.refresh(project)
        return project
    except CapacityError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{project_id}/adjust", response_model=ProjectResponse)
def adjust_project(project_id: int, data: AdjustProjectRequest, db: Session = Depends(get_db)):
    try:
        project = svc_adjust(
            db,
            project_id,
            new_start=data.new_start_date,
            new_end=data.new_end_date,
            new_hours=data.new_estimated_hours,
        )
        db.commit()
        db.refresh(project)
        return project
    except CapacityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc))
