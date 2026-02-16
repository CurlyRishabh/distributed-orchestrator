"""
Task state store: create, update, get by task_id. Phase 3.
"""
from datetime import datetime, timezone
from typing import Any

from src.state.database import get_session
from src.state.models import TaskState, WorkflowRun, new_task_id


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


# --- Workflow run (engine) ---


def create_workflow_run(
    name: str,
    definition: dict[str, Any],
    inputs: dict[str, Any],
    *,
    workflow_id: str | None = None,
) -> str:
    """Create a workflow run in RUNNING state. Returns workflow_id."""
    workflow_id = workflow_id or new_task_id()
    with get_session() as session:
        row = WorkflowRun(
            id=workflow_id,
            name=name,
            definition=definition,
            inputs=inputs,
            step_task_ids={},
            status="RUNNING",
        )
        session.add(row)
        session.commit()
    return workflow_id


def get_workflow_run(workflow_id: str) -> dict[str, Any] | None:
    """Get workflow run by id. Returns dict or None."""
    with get_session() as session:
        row = session.get(WorkflowRun, workflow_id)
        if not row:
            return None
        return {
            "workflow_id": row.id,
            "name": row.name,
            "definition": row.definition,
            "inputs": row.inputs,
            "step_task_ids": dict(row.step_task_ids) if row.step_task_ids else {},
            "status": row.status,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }


def set_workflow_step_task_id(workflow_id: str, step_id: str, task_id: str) -> None:
    """Record the task_id for a step (when we enqueue it)."""
    with get_session() as session:
        row = session.get(WorkflowRun, workflow_id)
        if row:
            ids = dict(row.step_task_ids) if row.step_task_ids else {}
            ids[step_id] = task_id
            row.step_task_ids = ids
            row.updated_at = datetime.now(timezone.utc)
            session.commit()


def set_workflow_status(workflow_id: str, status: str) -> None:
    """Set workflow run status (COMPLETED, FAILED)."""
    with get_session() as session:
        row = session.get(WorkflowRun, workflow_id)
        if row:
            row.status = status
            row.updated_at = datetime.now(timezone.utc)
            session.commit()
