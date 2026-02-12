"""
Task state store: create, update, get by task_id. Phase 3.
"""
from datetime import datetime, timezone
from typing import Any

from src.state.database import get_session
from src.state.models import TaskState, new_task_id


def create_task(
    payload: dict[str, Any],
    *,
    task_id: str | None = None,
    celery_task_id: str | None = None,
) -> str:
    """Create a task in PENDING state. Returns task_id."""
    task_id = task_id or new_task_id()
    with get_session() as session:
        row = TaskState(
            task_id=task_id,
            celery_task_id=celery_task_id,
            status="PENDING",
            payload=payload,
        )
        session.add(row)
        session.commit()
    return task_id


def set_running(task_id: str) -> None:
    """Mark task as RUNNING."""
    with get_session() as session:
        row = session.get(TaskState, task_id)
        if row:
            row.status = "RUNNING"
            row.updated_at = datetime.now(timezone.utc)
            session.commit()


def set_completed(task_id: str, result: dict[str, Any]) -> None:
    """Mark task as COMPLETED and store result."""
    with get_session() as session:
        row = session.get(TaskState, task_id)
        if row:
            row.status = "COMPLETED"
            row.result = result
            row.error = None
            row.updated_at = datetime.now(timezone.utc)
            session.commit()


def set_failed(task_id: str, error: str) -> None:
    """Mark task as FAILED and store error message."""
    with get_session() as session:
        row = session.get(TaskState, task_id)
        if row:
            row.status = "FAILED"
            row.error = error
            row.updated_at = datetime.now(timezone.utc)
            session.commit()


def set_celery_task_id(task_id: str, celery_task_id: str) -> None:
    """Store Celery task id for debugging (optional)."""
    with get_session() as session:
        row = session.get(TaskState, task_id)
        if row:
            row.celery_task_id = celery_task_id
            session.commit()


def get_task(task_id: str) -> dict[str, Any] | None:
    """Get task by task_id. Returns dict with status, result, error, etc. or None."""
    with get_session() as session:
        row = session.get(TaskState, task_id)
        if not row:
            return None
        return {
            "task_id": row.task_id,
            "celery_task_id": row.celery_task_id,
            "status": row.status,
            "payload": row.payload,
            "result": row.result,
            "error": row.error,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
