"""
Workflow lifecycle: load run, compute ready steps, enqueue with context injection.
Resume score workflow is implemented here; extend for other DAGs.
"""
from typing import Any

from src.engine.dag_parser import WorkflowEngine
from src.state.store import (
    create_task,
    get_task,
    get_workflow_run,
    set_celery_task_id,
    set_workflow_status,
    set_workflow_step_task_id,
)


def _step_states_for_run(definition: dict[str, Any], step_task_ids: dict[str, str]) -> dict[str, str]:
    """Build step_id -> status. Missing step = not started (no task_id yet)."""
    steps = definition.get("steps") or []
    states: dict[str, str] = {}
    for step in steps:
        step_id = step.get("id")
        if not step_id:
            continue
        task_id = step_task_ids.get(step_id)
        if task_id:
            task = get_task(task_id)
            states[step_id] = (task or {}).get("status", "PENDING")
        else:
            states[step_id] = "PENDING"  # not enqueued yet
    return states


def _enqueue_resume_parse(workflow_id: str, step_id: str, inputs: dict[str, Any]) -> None:
    from src.worker.tasks.resume import resume_parse_task

    resume_text = inputs.get("resume_text") or ""
    model = inputs.get("model")
    task_id = create_task(
        {
            "type": "resume_parse",
            "workflow_id": workflow_id,
            "step_id": step_id,
            "resume_text": resume_text,
            "model": model,
        }
    )
    celery_result = resume_parse_task.delay(
        task_id,
        resume_text,
        model_id=model,
        workflow_id=workflow_id,
    )
    set_celery_task_id(task_id, celery_result.id)
    set_workflow_step_task_id(workflow_id, step_id, task_id)


def _enqueue_resume_screen(
    workflow_id: str,
    step_id: str,
    inputs: dict[str, Any],
    step_task_ids: dict[str, str],
) -> None:
    from src.worker.tasks.resume import resume_screen_task

    job_description = inputs.get("job_description") or ""
    model = inputs.get("model")
    # Context: resume_data from parse step result
    parse_task_id = step_task_ids.get("parse")
    if not parse_task_id:
        return
    parse_task = get_task(parse_task_id)
    if not parse_task or parse_task.get("status") != "COMPLETED":
        return
    result = parse_task.get("result") or {}
    resume_data = result.get("ats_data") or {}
    task_id = create_task(
        {
            "type": "resume_screen",
            "workflow_id": workflow_id,
            "step_id": step_id,
            "job_description": job_description,
            "model": model,
        }
    )
    celery_result = resume_screen_task.delay(
        task_id,
        resume_data,
        job_description,
        model_id=model,
        workflow_id=workflow_id,
    )
    set_celery_task_id(task_id, celery_result.id)
    set_workflow_step_task_id(workflow_id, step_id, task_id)


def run_workflow_tick(workflow_id: str) -> None:
    """
    Load workflow run, determine ready steps, enqueue them with context.
    Called after workflow creation and after each step completes.
    """
    run = get_workflow_run(workflow_id)
    if not run or run.get("status") != "RUNNING":
        return
    definition = run.get("definition") or {}
    inputs = run.get("inputs") or {}
    step_task_ids = run.get("step_task_ids") or {}
    step_states = _step_states_for_run(definition, step_task_ids)
    engine = WorkflowEngine(definition, step_states)
    if engine.any_step_failed():
        set_workflow_status(workflow_id, "FAILED")
        return
    if engine.all_steps_completed():
        set_workflow_status(workflow_id, "COMPLETED")
        return
    ready = engine.get_ready_steps()
    for step in ready:
        step_id = step.get("id")
        task_name = step.get("task") or ""
        if task_name == "resume_parse_task" and step_id == "parse":
            _enqueue_resume_parse(workflow_id, step_id, inputs)
        elif task_name == "resume_screen_task" and step_id == "screen":
            _enqueue_resume_screen(workflow_id, step_id, inputs, step_task_ids)
