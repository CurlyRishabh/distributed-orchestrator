"""
Base LLM abstraction: get model for task type and run generation.
Implementations (e.g. Gemini) register models by type and provide generate().
"""
from abc import ABC, abstractmethod
from typing import Any


class BaseLLM(ABC):
    """Base class for LLM providers. Subclasses define model registry and generate()."""

    # Subclasses set this: task_type -> default model id for that type
    TASK_TYPE_DEFAULTS: dict[str, str] = {}

    # Subclasses can set this: all valid model ids (for validation)
    ALL_MODEL_IDS: set[str] = set()

    @classmethod
    def get_model_for_task(cls, task_type: str | None = None, model_id: str | None = None) -> str:
        """
        Resolve model id from task type or explicit model_id.
        - If model_id is given, use it (allows new/experimental models).
        - Else if task_type is given and has a default, use that.
        - Else use the provider's global default (e.g. "text").
        """
        if model_id:
            return model_id
        if task_type and task_type in cls.TASK_TYPE_DEFAULTS:
            return cls.TASK_TYPE_DEFAULTS[task_type]
        return cls.TASK_TYPE_DEFAULTS.get("text") or list(cls.TASK_TYPE_DEFAULTS.values())[0]

    @abstractmethod
    def generate(self, prompt: str, *, model_id: str | None = None, task_type: str | None = None, **kwargs: Any) -> dict[str, Any]:
        """
        Run generation. model_id or task_type selects the model.
        Returns dict with at least "text" and optionally "usage", etc.
        """
        ...
