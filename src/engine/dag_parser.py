"""
DAG parser: given a workflow definition and step states, returns which steps are ready to run.
"""
from typing import Any


class WorkflowEngine:
    """
    Determines which workflow steps are ready based on dependencies and current state.
    """

    def __init__(self, workflow_definition: dict[str, Any], step_states: dict[str, str]):
        """
        workflow_definition: dict with "steps" list; each step has id, task, depends_on.
        step_states: map step_id -> status (PENDING, RUNNING, COMPLETED, FAILED).
                     Missing step_id means not started yet.
        """
        self.workflow = workflow_definition
        self.states = step_states

    def get_ready_steps(self) -> list[dict[str, Any]]:
        """Returns steps that have all dependencies completed and are not yet running/done."""
        steps = self.workflow.get("steps") or []
        ready = []
        for step in steps:
            step_id = step.get("id")
            if not step_id:
                continue
            status = self.states.get(step_id)
            if status in ("COMPLETED", "RUNNING"):
                continue
            deps = step.get("depends_on") or []
            if all(self.states.get(d) == "COMPLETED" for d in deps):
                ready.append(step)
        return ready

    def all_steps_completed(self) -> bool:
        """True if every step is COMPLETED."""
        steps = self.workflow.get("steps") or []
        return all(self.states.get(s.get("id")) == "COMPLETED" for s in steps if s.get("id"))

    def any_step_failed(self) -> bool:
        """True if any step is FAILED."""
        return any(s == "FAILED" for s in self.states.values())
