from datetime import datetime
from celery import shared_task
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.models.models import MatchTask, Project, AuditLog
from app.services.matching import run_matching

engine = create_engine(settings.get_database_url(), pool_pre_ping=True, pool_size=5)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@shared_task(name="app.workers.tasks.run_match_task")
def run_match_task(task_id: int) -> dict:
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
            task.results = result.get("results", [])
            task.unmet_conditions = result.get("unmet_conditions", [])
            task.completed_at = datetime.utcnow()

            project = db.query(Project).filter(Project.id == task.project_id).first()
            if project and project.status == "matching":
                if result.get("total_passed", 0) > 0:
                    project.status = "matched"
                else:
                    project.status = "draft"

            db.add(AuditLog(
                entity_type="match_task",
                entity_id=task.id,
                action="match_completed",
                new_values={
                    "candidates": result.get("total_candidates_evaluated", 0),
                    "passed": result.get("total_passed", 0),
                },
            ))
            db.commit()
            return result
        except Exception as e:
            task.status = "failed"
            task.error_message = str(e)
            task.completed_at = datetime.utcnow()
            db.commit()
            return {"error": str(e)}
    finally:
        db.close()
