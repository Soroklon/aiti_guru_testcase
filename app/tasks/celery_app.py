from celery import Celery

from app.config import settings

celery_app = Celery(
    "payment_service",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.tasks.acquiring"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,           # ack only after the task succeeds
    worker_prefetch_multiplier=1,  # one task at a time per worker process
)

celery_app.conf.beat_schedule = {
    "sync-pending-acquiring": {
        "task": "app.tasks.acquiring.sync_pending_acquiring_payments",
        "schedule": settings.acquiring_sync_interval,
    },
    "reconcile-completed-acquiring": {
        "task": "app.tasks.acquiring.reconcile_completed_acquiring_payments",
        "schedule": settings.acquiring_sync_interval * 5,
    },
}
