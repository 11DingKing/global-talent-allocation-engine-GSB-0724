from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.models import MatchTask, Project
from app.schemas.schemas import MatchTaskResponse
from app.services import audit
from app.workers.tasks import run_match_task

router = APIRouter(prefix="/matches", tags=["matching"])


@router.post("/projects/{project_id}", response_model=MatchTaskResponse, status_code=status.HTTP_202_ACCEPTED)
def create_match_task(project_id: int, db: Session = Depends(get_db)):
    """Queue a background matching run for the project."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="project not found")
    if project.status == "cancelled":
        raise HTTPException(status_code=400, detail="cannot match a cancelled project")

    if project.weights_config:
        total = sum(int(v) for v in project.weights_config.values())
        if total != 100:
            raise HTTPException(status_code=400, detail=f"weights must sum to 100, got {total}")

    project.status = "matching"
    task = MatchTask(project_id=project_id, status="pending")
    db.add(task)
    db.flush()
    audit.record(db, "match_task", task.id, "match_task_created", new_values={"project_id": project_id})
    db.commit()
    db.refresh(task)

    run_match_task.delay(task.id)
    return task


@router.get("/tasks/{task_id}", response_model=MatchTaskResponse)
def get_match_task(task_id: int, db: Session = Depends(get_db)):
    task = db.query(MatchTask).filter(MatchTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="match task not found")
    return task


@router.get("/tasks", response_model=list[MatchTaskResponse])
def list_match_tasks(
    project_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    q = db.query(MatchTask)
    if project_id:
        q = q.filter(MatchTask.project_id == project_id)
    return q.order_by(MatchTask.id.desc()).offset(skip).limit(limit).all()
