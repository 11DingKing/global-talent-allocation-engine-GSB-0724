from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.match import MatchTask
from app.schemas import DEFAULT_WEIGHTS, MatchRequest, MatchTaskOut, MatchWeights
from app.services.audit import write_audit
from app.tasks.matching_tasks import run_matching_task

router = APIRouter(prefix="/matches", tags=["matches"])


@router.post("", response_model=MatchTaskOut, status_code=status.HTTP_202_ACCEPTED)
def create_match(payload: MatchRequest, db: Session = Depends(get_db)):
    from app.models.project import Project
    p = db.get(Project, payload.project_id)
    if p is None:
        raise HTTPException(404, "project_not_found")
    weights = (payload.weights or MatchWeights()).model_dump()
    task = MatchTask(project_id=payload.project_id, weights=weights, status="pending")
    db.add(task)
    db.flush()
    write_audit(
        db,
        "match_task",
        task.id,
        "created",
        after={"project_id": payload.project_id, "weights": weights},
    )
    db.commit()
    db.refresh(task)
    try:
        run_matching_task.delay(task.id)
    except Exception:
        pass
    return task


@router.get("", response_model=List[MatchTaskOut])
def list_match_tasks(project_id: str | None = None, db: Session = Depends(get_db)):
    from sqlalchemy import select
    stmt = select(MatchTask)
    if project_id:
        stmt = stmt.where(MatchTask.project_id == project_id).order_by(MatchTask.created_at.desc())
    return list(db.scalars(stmt).all())


@router.get("/{task_id}", response_model=MatchTaskOut)
def get_match(task_id: str, db: Session = Depends(get_db)):
    t = db.get(MatchTask, task_id)
    if t is None:
        raise HTTPException(404, "match_task_not_found")
    return t


@router.post("/{task_id}/run", response_model=MatchTaskOut)
def run_match_synchronously(task_id: str, db: Session = Depends(get_db)):
    from app.services.matching import run_matching
    t = db.get(MatchTask, task_id)
    if t is None:
        raise HTTPException(404, "match_task_not_found")
    try:
        run_matching(db, task_id)
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(400, f"matching_failed: {e}")
    db.refresh(t)
    return t
