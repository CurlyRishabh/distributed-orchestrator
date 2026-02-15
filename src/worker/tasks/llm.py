"""
LLM task: acquires rate-limit token, updates persistent state, calls Gemini with retries. Phase 2 + 3 + 4.
Uses src.model.gemini.GeminiLLM and task_type / model_id to select the model.
"""
import time

from tenacity import retry, stop_after_attempt, wait_exponential

from src.worker.worker import app
from src.worker.rate_limiter import acquire
from config.settings import settings
from src.model.gemini import GeminiLLM
from src.state.store import set_running, set_completed, set_failed
from src.observability.metrics import record_llm_request


def _gemini_api_key() -> str:
    return settings.gemini_api_key or settings.google_api_key


@retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=1, min=2, max=8),
    reraise=True,
)
def _call_gemini_with_retry(prompt: str, model_id: str) -> dict:
    """Call Gemini with exponential backoff: 2s, 4s, 8s before giving up."""
    llm = GeminiLLM(api_key=_gemini_api_key())
    return llm.generate(prompt, model_id=model_id)


@app.task(bind=True, name="llm_task")
def llm_task(
    self,
    prompt: str,
    task_id: str,
    task_type: str | None = None,
    model_id: str | None = None,
) -> dict:
    """
    Run an LLM completion. Updates state (RUNNING → COMPLETED/FAILED).
    Acquires rate-limit token, then calls Gemini with exponential backoff (2s, 4s, 8s).
    task_type: one of text, lite, gemma, tts, image, video, embedding, audio, specialized.
    model_id: explicit Gemini model id (overrides task_type). Falls back to settings.llm_model if neither set.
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

    # Resolve model: explicit model_id > task_type default > flash (text) default
    if model_id:
        resolved_model_id = model_id
    elif task_type:
        resolved_model_id = GeminiLLM.get_model_for_task(task_type=task_type, model_id=None)
    else:
        resolved_model_id = GeminiLLM.get_model_for_task(task_type="text", model_id=None)

    set_running(task_id)
    start = time.perf_counter()
    try:
        result = _call_gemini_with_retry(prompt, resolved_model_id)
        if not result.get("model_id"):
            result["model_id"] = resolved_model_id
        elapsed = time.perf_counter() - start
        usage = result.get("usage") or {}
        record_llm_request(
            model=resolved_model_id,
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
            model=resolved_model_id,
            duration_seconds=time.perf_counter() - start,
            status="failure",
        )
        set_failed(task_id, err_msg)
        raise
