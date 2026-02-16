"""
Resume ATS pipeline routes: parse/screen as separate tasks or as one workflow.
- POST /tasks/resume/parse, GET /tasks/resume/parse/{task_id}
- POST /tasks/resume/screen, GET /tasks/resume/screen/{task_id}
- POST /tasks/resume/score, GET /tasks/resume/score/{workflow_id}  (DAG: parse → screen)
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.worker.tasks.resume import resume_parse_task, resume_screen_task
from src.worker.tasks.workflow import workflow_tick
from src.state.store import create_task, create_workflow_run, get_task, get_workflow_run, set_celery_task_id

router = APIRouter()

# DAG for "resume score": parse then screen (screen uses parse output as context)
RESUME_SCORE_WORKFLOW = {
    "name": "Resume ATS Score",
    "steps": [
        {"id": "parse", "task": "resume_parse_task", "depends_on": []},
        {"id": "screen", "task": "resume_screen_task", "depends_on": ["parse"]},
    ],
}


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


# --- Score (workflow: parse → screen) ---


class ResumeScorePayload(BaseModel):
    """Payload for full resume score workflow: parse then screen in one call."""
    resume_text: str
    job_description: str
    model: str | None = None


@router.post("/score")
def enqueue_resume_score(payload: ResumeScorePayload):
    """
    Start the resume score workflow (parse → screen). Returns workflow_id.
    Poll GET /tasks/resume/score/{workflow_id} for status and final score.
    """
    workflow_id = create_workflow_run(
        name=RESUME_SCORE_WORKFLOW["name"],
        definition=RESUME_SCORE_WORKFLOW,
        inputs={
            "resume_text": payload.resume_text,
            "job_description": payload.job_description,
            "model": payload.model,
        },
    )
    workflow_tick.delay(workflow_id)
    return {"workflow_id": workflow_id, "status": "queued"}


@router.get("/score/{workflow_id}")
def get_resume_score_result(workflow_id: str):
    """
    Get workflow status and result. When status is COMPLETED, result includes
    the screening output (score, passed, reason) from the screen step.
    """
    run = get_workflow_run(workflow_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    step_task_ids = run.get("step_task_ids") or {}
    # Build step results for convenience; final score is in screen step
    steps = {}
    for step_id, task_id in step_task_ids.items():
        task = get_task(task_id)
        if task:
            steps[step_id] = {"status": task.get("status"), "result": task.get("result")}
    response = {
        "workflow_id": run["workflow_id"],
        "status": run["status"],
        "steps": steps,
        "created_at": run.get("created_at"),
        "updated_at": run.get("updated_at"),
    }
    if run["status"] == "COMPLETED" and "screen" in steps:
        screen_result = (steps["screen"].get("result") or {}).get("screening")
        if screen_result:
            response["score"] = screen_result.get("score")
            response["passed"] = screen_result.get("passed")
            response["reason"] = screen_result.get("reason")
    return response
