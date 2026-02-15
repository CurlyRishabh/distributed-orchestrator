from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.worker.worker import app as celery_app, hello_task
from src.worker.tasks.llm import llm_task
from src.state.store import create_task, get_task, set_celery_task_id

router = APIRouter()


def _task_response(task_id: str, result):
    """Common shape for task status/result."""
    if result.state == "PENDING":
        return {"task_id": task_id, "status": "PENDING", "result": None}
    if result.state == "SUCCESS":
        return {"task_id": task_id, "status": "SUCCESS", "result": result.result}
    if result.state == "FAILURE":
        raise HTTPException(
            status_code=500,
            detail={"task_id": task_id, "status": "FAILURE", "error": str(result.result)},
        )
    return {"task_id": task_id, "status": result.state, "result": result.result}


class HelloPayload(BaseModel):
    name: str = "World"


@router.post("/hello")
def enqueue_hello(payload: HelloPayload):
    """Enqueue a hello task. Worker will wait 5s then return 'Received Task: {name}'."""
    task = hello_task.delay(payload.name)
    return {"task_id": task.id, "status": "queued"}


@router.get("/hello/{task_id}")
def get_hello_result(task_id: str):
    """Get the result of a hello task by task_id. Returns result when ready."""
    result = celery_app.AsyncResult(task_id)
    return _task_response(task_id, result)


class LLMPayload(BaseModel):
    prompt: str
    task_type: str | None = None  # text, lite, gemma, tts, image, video, embedding, audio, specialized
    model: str | None = None  # explicit Gemini model id (e.g. gemini-2.5-flash)


@router.post("/llm")
def enqueue_llm(payload: LLMPayload):
    """Create task in state (PENDING), enqueue worker. Returns our task_id for GET /llm/{task_id}."""
    task_id = create_task({
        "prompt": payload.prompt,
        "task_type": payload.task_type,
        "model": payload.model,
    })
    celery_result = llm_task.delay(
        payload.prompt,
        task_id,
        task_type=payload.task_type,
        model_id=payload.model,
    )
    set_celery_task_id(task_id, celery_result.id)
    return {"task_id": task_id, "status": "queued"}


@router.get("/llm/{task_id}")
def get_llm_result(task_id: str):
    """Get task status and result from persistent state (Phase 3)."""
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
