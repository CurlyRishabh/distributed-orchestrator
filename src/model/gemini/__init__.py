"""
Gemini LLM: model registry by type and client using BaseLLM.
Import model lists from type-specific modules; resolve model for task_type or model_id.
"""
from typing import Any

from google import genai
from google.genai import types as genai_types
from pydantic import BaseModel as PydanticBaseModel

from src.model.base import BaseLLM

from src.model.gemini.text import TEXT_MODELS, DEFAULT_TEXT_MODEL
from src.model.gemini.lite import LITE_MODELS, DEFAULT_LITE_MODEL
from src.model.gemini.gemma import GEMMA_MODELS, DEFAULT_GEMMA_MODEL
from src.model.gemini.tts import TTS_MODELS, DEFAULT_TTS_MODEL
from src.model.gemini.image import IMAGE_MODELS, DEFAULT_IMAGE_MODEL
from src.model.gemini.video import VIDEO_MODELS, DEFAULT_VIDEO_MODEL
from src.model.gemini.embedding import EMBEDDING_MODELS, DEFAULT_EMBEDDING_MODEL
from src.model.gemini.audio import AUDIO_MODELS, DEFAULT_AUDIO_MODEL
from src.model.gemini.specialized import SPECIALIZED_MODELS, DEFAULT_SPECIALIZED_MODEL

# Registry: task_type -> default model id
TASK_TYPE_DEFAULTS = {
    "text": DEFAULT_TEXT_MODEL,
    "lite": DEFAULT_LITE_MODEL,
    "gemma": DEFAULT_GEMMA_MODEL,
    "tts": DEFAULT_TTS_MODEL,
    "image": DEFAULT_IMAGE_MODEL,
    "video": DEFAULT_VIDEO_MODEL,
    "embedding": DEFAULT_EMBEDDING_MODEL,
    "audio": DEFAULT_AUDIO_MODEL,
    "specialized": DEFAULT_SPECIALIZED_MODEL,
}

ALL_GEMINI_MODEL_IDS = set(
    TEXT_MODELS
    + LITE_MODELS
    + GEMMA_MODELS
    + TTS_MODELS
    + IMAGE_MODELS
    + VIDEO_MODELS
    + EMBEDDING_MODELS
    + AUDIO_MODELS
    + SPECIALIZED_MODELS
)


def get_model_for_task(
    task_type: str | None = None,
    model_id: str | None = None,
) -> str:
    """
    Resolve Gemini model id from task_type or explicit model_id.
    Uses GeminiLLM.TASK_TYPE_DEFAULTS when task_type is provided.
    """
    return GeminiLLM.get_model_for_task(task_type=task_type, model_id=model_id)


class GeminiLLM(BaseLLM):
    """Gemini provider: implements BaseLLM with model registry and generate_content."""

    TASK_TYPE_DEFAULTS = TASK_TYPE_DEFAULTS
    ALL_MODEL_IDS = ALL_GEMINI_MODEL_IDS

    def __init__(self, api_key: str | None = None):
        from config.settings import settings
        self._api_key = api_key or getattr(settings, "gemini_api_key", None) or getattr(settings, "google_api_key", None)

    def generate(
        self,
        prompt: str,
        *,
        model_id: str | None = None,
        task_type: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Call Gemini generate_content. model_id or task_type selects the model."""
        resolved = self.get_model_for_task(task_type=task_type, model_id=model_id)
        client = genai.Client(api_key=self._api_key)
        config = genai_types.GenerateContentConfig(temperature=0.0)
        rest = {k: v for k, v in kwargs.items() if k != "config"}
        response = client.models.generate_content(
            model=resolved,
            contents=prompt,
            config=config,
            **rest,
        )
        text = response.text if response.text else ""
        usage = {}
        if getattr(response, "usage_metadata", None):
            u = response.usage_metadata
            usage = {
                "prompt_tokens": getattr(u, "prompt_token_count", 0) or 0,
                "completion_tokens": getattr(u, "candidates_token_count", 0) or 0,
                "total_tokens": getattr(u, "total_token_count", 0) or 0,
            }
        return {"text": text, "usage": usage, "model_id": resolved}

    def generate_structured(
        self,
        prompt: str,
        response_schema: type[PydanticBaseModel],
        *,
        model_id: str | None = None,
        task_type: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Call Gemini with structured output. Returns parsed Pydantic model + usage.
        Uses response_mime_type=application/json and response_schema so the API returns valid JSON."""
        resolved = self.get_model_for_task(task_type=task_type, model_id=model_id)
        client = genai.Client(api_key=self._api_key)
        config = genai_types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=response_schema,
            temperature=0.0,
        )
        response = client.models.generate_content(
            model=resolved,
            contents=prompt,
            config=config,
            **kwargs,
        )
        usage = {}
        if getattr(response, "usage_metadata", None):
            u = response.usage_metadata
            usage = {
                "prompt_tokens": getattr(u, "prompt_token_count", 0) or 0,
                "completion_tokens": getattr(u, "candidates_token_count", 0) or 0,
                "total_tokens": getattr(u, "total_token_count", 0) or 0,
            }
        parsed = getattr(response, "parsed", None)
        if parsed is None and response.text:
            parsed = response_schema.model_validate_json(response.text)
        return {"parsed": parsed, "usage": usage, "model_id": resolved, "text": response.text or ""}
