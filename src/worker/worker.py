import time

from celery import Celery

from config.settings import settings

app = Celery(
    "orchestrator",
    broker=settings.celery_broker_url,
    backend=settings.redis_url,
    include=["src.worker.tasks.llm", "src.worker.tasks.resume", "src.worker.tasks.workflow"],
)

app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
)


@app.task(bind=True, name="hello_task")
def hello_task(self, name: str = "World") -> str:
    """Wait 5 seconds then return a received message. Used for Phase 1 validation."""
    time.sleep(5)
    return f"Received Task: {name}"
