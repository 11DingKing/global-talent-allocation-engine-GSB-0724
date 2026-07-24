from datetime import datetime

from app.db.session import SessionLocal
from app.models.models import AuditLog, MatchTask, Project
from app.services.matching import run_matching
from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.run_match_task", bind=True)
def run_match_task(self, task_id: int) -> dict:
    """Execute matching for a queued MatchTask and persist the outcome."""
    db = SessionLocal()
    try:
        task = db.query(MatchTask).filter(MatchTask.id == task_id).first()
        if not task:
            return {"error": f"task {task_id} not found"}

        task.status = "processing"
        db.commit()

        try:
            result = run_matching(db, task.project_id)

            task.status = "completed"
            task.results = result["results"]
            task.unmet_conditions = result["unmet_conditions"]
            task.weights_used = result["weights"]
            task.total_evaluated = result["total_evaluated"]
            task.total_passed = result["total_passed"]
            task.completed_at = datetime.utcnow()

            project = db.query(Project).filter(Project.id == task.project_id).first()
            if project and project.status == "matching":
                project.status = "matched" if result["total_passed"] > 0 else "draft"

            db.add(
                AuditLog(
                    entity_type="match_task",
                    entity_id=task.id,
                    action="match_completed",
                    new_values={
                        "evaluated": result["total_evaluated"],
                        "passed": result["total_passed"],
                    },
                )
            )
            db.commit()
            return {
                "task_id": task.id,
                "total_evaluated": result["total_evaluated"],
                "total_passed": result["total_passed"],
            }
        except Exception as exc:  # noqa: BLE001 - record failure, don't crash the worker
            db.rollback()
            task = db.query(MatchTask).filter(MatchTask.id == task_id).first()
            if task:
                task.status = "failed"
                task.error_message = str(exc)
                task.completed_at = datetime.utcnow()
                db.commit()
            return {"error": str(exc)}
    finally:
        db.close()
