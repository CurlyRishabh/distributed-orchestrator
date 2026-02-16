"""
Workflow engine tick: advances a workflow run by enqueuing ready steps.
"""
from src.worker.worker import app
from src.engine.workflow_env import run_workflow_tick


@app.task(name="workflow_tick", bind=True)
def workflow_tick(self, workflow_id: str) -> None:
    """Run one tick for the given workflow: enqueue any steps that are ready."""
    run_workflow_tick(workflow_id)
