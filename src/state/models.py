"""
Task state model for Phase 3. Persisted in PostgreSQL.
"""
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TaskState(Base):
    __tablename__ = "task_state"

    task_id: Mapped[str] = mapped_column(String(36), primary_key=True)  # UUID
    celery_task_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # PENDING, RUNNING, COMPLETED, FAILED
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class WorkflowRun(Base):
    __tablename__ = "workflow_run"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # workflow_id (UUID)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    definition: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)  # steps with id, task, depends_on
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)  # workflow-level inputs
    step_task_ids: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False, default=dict)  # step_id -> task_id
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # RUNNING, COMPLETED, FAILED
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


def new_task_id() -> str:
    return str(uuid.uuid4())
