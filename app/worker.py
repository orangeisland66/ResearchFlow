from celery import Celery

from app.core.config import get_settings
from app.services.research_service import execute_task

settings = get_settings()
celery_app = Celery("researchflow", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=settings.task_timeout,
    broker_connection_retry_on_startup=True,
)


@celery_app.task(name="researchflow.research")
def research_task(run_id, resume=False):
    execute_task(run_id, resume)
