"""
LLM task: acquires rate-limit token from Redis, then calls the Gemini API. Phase 2.
Uses the official Google GenAI SDK (generativelanguage.googleapis.com).
"""
from src.worker.worker import app
from src.worker.rate_limiter import acquire
from config.settings import settings
from google import genai


def _gemini_api_key() -> str:
    return settings.gemini_api_key or settings.google_api_key


@app.task(bind=True, name="llm_task")
def llm_task(self, prompt: str, task_id: str | None = None) -> dict:
    """
    Run an LLM completion. Acquires one token from the Redis rate-limit bucket,
    then calls the Gemini API. Returns { "text": "...", "usage": {...} }.
    """
    api_key = _gemini_api_key()
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is not set (create one at https://aistudio.google.com/app/apikey)"
        )
    if not acquire(key="llm:gemini", max_wait_seconds=120.0):
        raise RuntimeError("Rate limit: could not acquire token within 120s")

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=settings.llm_model,
        contents=prompt,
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
    return {"text": text, "usage": usage}
