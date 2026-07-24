from celery import Celery
from app.core.config import settings

celery_app = Celery(
    "talent_engine",
    broker=settings.get_celery_broker(),
    backend=settings.get_celery_backend(),
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=600,
    task_soft_time_limit=480,
)
