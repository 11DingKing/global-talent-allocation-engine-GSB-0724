from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.project import Project
from app.schemas import (
    AllocationOut,
    ProjectAdjustRequest,
    ProjectCreate,
    ProjectOut,
    ProjectUpdate,
)
from app.services.audit import write_audit
from app.services.plans import adjust_project, cancel_project

router = APIRouter(prefix="/projects", tags=["projects"])


def _snapshot(p: Project) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "status": p.status,
        "start_date": p.start_date.isoformat(),
        "end_date": p.end_date.isoformat(),
        "estimated_hours": p.estimated_hours,
        "budget_cents": p.budget_cents,
    }


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)):
    p = Project(**payload.model_dump())
    db.add(p)
    db.flush()
    write_audit(db, "project", p.id, "created", after=_snapshot(p))
    db.commit()
    db.refresh(p)
    return p


@router.get("", response_model=List[ProjectOut])
def list_projects(status_filter: str | None = None, db: Session = Depends(get_db)):
    stmt = select(Project)
    if status_filter:
        stmt = stmt.where(Project.status == status_filter)
    return list(db.scalars(stmt).all())


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: str, db: Session = Depends(get_db)):
    p = db.get(Project, project_id)
    if p is None:
        raise HTTPException(404, "project_not_found")
    return p


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(project_id: str, payload: ProjectUpdate, db: Session = Depends(get_db)):
    p = db.get(Project, project_id)
    if p is None:
        raise HTTPException(404, "project_not_found")
    before = _snapshot(p)
    data = payload.model_dump(exclude_unset=True)
    if "project_timezone" in data:
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo(data["project_timezone"])
        except Exception:
            raise HTTPException(400, "invalid_project_timezone")
    for k, v in data.items():
        setattr(p, k, v)
    write_audit(db, "project", project_id, "updated", before=before, after=_snapshot(p))
    db.commit()
    db.refresh(p)
    return p


@router.post("/{project_id}/cancel", response_model=dict)
def cancel_project_endpoint(project_id: str, reason: str = "cancelled", db: Session = Depends(get_db)):
    try:
        return cancel_project(db, project_id, reason=reason)
    except Exception as e:
        raise HTTPException(400, str(e))


@router.post("/{project_id}/adjust", response_model=dict)
def adjust_project_endpoint(project_id: str, payload: ProjectAdjustRequest, db: Session = Depends(get_db)):
    try:
        return adjust_project(
            db,
            project_id,
            start_date=payload.start_date,
            end_date=payload.end_date,
            estimated_hours=payload.estimated_hours,
        )
    except Exception as e:
        raise HTTPException(400, str(e))


@router.get("/{project_id}/allocations", response_model=List[AllocationOut])
def list_project_allocations(project_id: str, db: Session = Depends(get_db)):
    from app.models.allocation import Allocation
    p = db.get(Project, project_id)
    if p is None:
        raise HTTPException(404, "project_not_found")
    stmt = select(Allocation).where(Allocation.project_id == project_id)
    return list(db.scalars(stmt).all())
