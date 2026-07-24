from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.models import MatchTask, PublishedPlan
from app.schemas.schemas import PublishPlanRequest, PublishPlanResponse
from app.services.capacity import CapacityError, publish_plan_atomic

router = APIRouter(prefix="/plans", tags=["plans"])


@router.post(
    "/projects/{project_id}/publish",
    response_model=PublishPlanResponse,
    status_code=status.HTTP_201_CREATED,
)
def publish_plan(project_id: int, data: PublishPlanRequest, db: Session = Depends(get_db)):
    """Publish a matching decision, atomically reserving the talent's capacity."""
    score = None
    if data.match_task_id:
        task = db.query(MatchTask).filter(MatchTask.id == data.match_task_id).first()
        if task and task.results:
            for c in task.results:
                if c.get("talent_id") == data.talent_id:
                    score = c.get("score")
                    break
    try:
        plan = publish_plan_atomic(db, project_id, data.talent_id, data.match_task_id, score=score)
        db.commit()
        db.refresh(plan)
        return plan
    except CapacityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/projects/{project_id}", response_model=list[PublishPlanResponse])
def list_project_plans(project_id: int, db: Session = Depends(get_db)):
    return (
        db.query(PublishedPlan)
        .filter(PublishedPlan.project_id == project_id)
        .order_by(PublishedPlan.id.desc())
        .all()
    )
