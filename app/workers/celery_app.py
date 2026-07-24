from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "talent_engine",
    broker=settings.get_celery_broker(),
    backend=settings.get_celery_backend(),
    include=["app.workers.tasks"],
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
    # When true (e.g. in tests), tasks run inline instead of via a worker.
    task_always_eager=settings.CELERY_TASK_ALWAYS_EAGER,
    task_eager_propagates=settings.CELERY_TASK_ALWAYS_EAGER,
)
