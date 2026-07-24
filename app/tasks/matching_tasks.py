from datetime import datetime

from app.celery_app import celery_app
from app.database import SessionLocal
from app.services.matching import run_matching


@celery_app.task(name="matching.run", bind=True, max_retries=2)
def run_matching_task(self, match_task_id: str):
    db = SessionLocal()
    try:
        run_matching(db, match_task_id)
        db.commit()
        return {"match_task_id": match_task_id, "status": "completed"}
    except Exception as exc:
        db.rollback()
        from app.models.match import MatchTask
        task = db.get(MatchTask, match_task_id)
        if task is not None:
            task.status = "failed"
            task.error = str(exc)
            task.completed_at = datetime.utcnow()
            db.commit()
        raise self.retry(exc=exc, countdown=5)
    finally:
        db.close()
