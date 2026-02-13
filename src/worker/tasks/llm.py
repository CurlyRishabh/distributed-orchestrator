"""
LLM task: acquires rate-limit token, updates persistent state, calls Gemini with retries. Phase 2 + 3 + 4.
"""
import time

from src.worker.worker import app
from src.worker.rate_limiter import acquire
from config.settings import settings
from google import genai
from tenacity import retry, stop_after_attempt, wait_exponential

from src.state.store import set_running, set_completed, set_failed
from src.observability.metrics import record_llm_request


def _gemini_api_key() -> str:
    return settings.gemini_api_key or settings.google_api_key


def _call_gemini(prompt: str) -> dict:
    """Call Gemini API. Raises on failure (tenacity retries on transient errors)."""
    client = genai.Client(api_key=_gemini_api_key())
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


@app.task(bind=True, name="llm_task")
def llm_task(self, prompt: str, task_id: str) -> dict:
    """
    Run an LLM completion. Updates state (RUNNING → COMPLETED/FAILED).
    Acquires rate-limit token, then calls Gemini with exponential backoff (2s, 4s, 8s).
    """
    if not task_id:
        raise ValueError("task_id is required for state tracking (Phase 3)")
    api_key = _gemini_api_key()
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is not set (create one at https://aistudio.google.com/app/apikey)"
        )
    if not acquire(key="llm:gemini", max_wait_seconds=120.0):
        set_failed(task_id, "Rate limit: could not acquire token within 120s")
        raise RuntimeError("Rate limit: could not acquire token within 120s")

    set_running(task_id)
    model = settings.llm_model
    start = time.perf_counter()
    try:
        result = _call_gemini_with_retry(prompt)
        elapsed = time.perf_counter() - start
        usage = result.get("usage") or {}
        record_llm_request(
            model=model,
            duration_seconds=elapsed,
            status="success",
            prompt_tokens=usage.get("prompt_tokens", 0) or 0,
            completion_tokens=usage.get("completion_tokens", 0) or 0,
        )
        set_completed(task_id, result)
        return result
    except Exception as e:
        err_msg = str(e)
        record_llm_request(
            model=model,
            duration_seconds=time.perf_counter() - start,
            status="failure",
        )
        set_failed(task_id, err_msg)
        raise


@retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=1, min=2, max=8),
    reraise=True,
)
def _call_gemini_with_retry(prompt: str) -> dict:
    """Call Gemini with exponential backoff: 2s, 4s, 8s before giving up."""
    return _call_gemini(prompt)
