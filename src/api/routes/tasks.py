from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.worker.worker import app as celery_app, hello_task
from src.worker.tasks.llm import llm_task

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


@router.post("/llm")
def enqueue_llm(payload: LLMPayload):
    """Enqueue an LLM task. Worker acquires rate-limit token then calls the configured model."""
    task = llm_task.delay(payload.prompt, task_id=None)
    return {"task_id": task.id, "status": "queued"}


@router.get("/llm/{task_id}")
def get_llm_result(task_id: str):
    """Get the result of an LLM task (text + usage)."""
    result = celery_app.AsyncResult(task_id)
    return _task_response(task_id, result)
