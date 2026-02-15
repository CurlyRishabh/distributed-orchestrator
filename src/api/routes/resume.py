"""
Resume ATS pipeline routes (Option B): parse and screen as separate tasks.
- POST /tasks/resume/parse — enqueue resume parse → returns task_id
- GET  /tasks/resume/resume/parse/{task_id} — get parse result from state
- POST /tasks/resume/screen — enqueue screening → returns task_id
- GET  /tasks/resume/screen/{task_id} — get screening result from state
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.worker.tasks.resume import resume_parse_task, resume_screen_task
from src.state.store import create_task, get_task, set_celery_task_id

router = APIRouter()


def _state_response(task_id: str):
    """Return task status and result from persistent state."""
    state = get_task(task_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return {
        "task_id": state["task_id"],
        "status": state["status"],
        "result": state.get("result"),
        "error": state.get("error"),
        "created_at": state.get("created_at"),
        "updated_at": state.get("updated_at"),
    }


# --- Parse ---


class ResumeParsePayload(BaseModel):
    """Payload for resume parse: raw resume text (e.g. from PDF or paste)."""
    resume_text: str
    model: str | None = None  # optional Gemini model id


@router.post("/parse")
def enqueue_resume_parse(payload: ResumeParsePayload):
    """Enqueue a resume parse task. Returns task_id for polling GET /tasks/resume/parse/{task_id}."""
    task_id = create_task(
        {"type": "resume_parse", "resume_text": payload.resume_text, "model": payload.model}
    )
    celery_result = resume_parse_task.delay(
        task_id,
        payload.resume_text,
        model_id=payload.model,
    )
    set_celery_task_id(task_id, celery_result.id)
    return {"task_id": task_id, "status": "queued"}


@router.get("/parse/{task_id}")
def get_resume_parse_result(task_id: str):
    """Get resume parse task status and result (ATS data) from persistent state."""
    return _state_response(task_id)


# --- Screen ---


class ResumeScreenPayload(BaseModel):
    """Payload for screening: structured resume (e.g. from parse) + job description."""
    resume_data: dict  # structured ATS data (e.g. output of parse task)
    job_description: str
    model: str | None = None  # optional Gemini model id


@router.post("/screen")
def enqueue_resume_screen(payload: ResumeScreenPayload):
    """Enqueue a screening task. Returns task_id for polling GET /tasks/resume/screen/{task_id}."""
    task_id = create_task(
        {
            "type": "resume_screen",
            "resume_data": payload.resume_data,
            "job_description": payload.job_description,
            "model": payload.model,
        }
    )
    celery_result = resume_screen_task.delay(
        task_id,
        payload.resume_data,
        payload.job_description,
        model_id=payload.model,
    )
    set_celery_task_id(task_id, celery_result.id)
    return {"task_id": task_id, "status": "queued"}


@router.get("/screen/{task_id}")
def get_resume_screen_result(task_id: str):
    """Get screening task status and result (score, passed, reason) from persistent state."""
    return _state_response(task_id)
