"""
Resume ATS pipeline tasks (Option B): separate parse and screen tasks.
- resume_parse_task: extract structured ATS data from resume text.
- resume_screen_task: score candidate against job description.
"""
import json
import time

from tenacity import retry, stop_after_attempt, wait_exponential

from src.worker.worker import app
from src.worker.rate_limiter import acquire
from config.settings import settings
from src.model.gemini import GeminiLLM
from src.state.store import set_running, set_completed, set_failed
from src.observability.metrics import record_llm_request

RESUME_PARSE_MODEL = "gemini-2.5-flash"
RESUME_SCREEN_MODEL = "gemini-2.5-flash"


def _gemini_api_key() -> str:
    return settings.gemini_api_key or settings.google_api_key


def _call_gemini(prompt: str, model_id: str) -> dict:
    llm = GeminiLLM(api_key=_gemini_api_key())
    return llm.generate(prompt, model_id=model_id)


@retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=1, min=2, max=8),
    reraise=True,
)
def _call_gemini_with_retry(prompt: str, model_id: str) -> dict:
    """Call Gemini with exponential backoff."""
    return _call_gemini(prompt, model_id)


RESUME_PARSE_SYSTEM = """You are a resume parser. Extract structured ATS-friendly data from the resume text.
Return ONLY a single valid JSON object with these keys (use null if not found):
- full_name: string
- email: string
- phone: string
- summary: string (brief professional summary)
- skills: list of strings
- experience: list of objects with keys: title, company, duration, description
- education: list of objects with keys: degree, institution, year
Do not include any text before or after the JSON."""

RESUME_SCREEN_SYSTEM = """You are a hiring screener. Given a candidate's structured resume and a job description, score the fit from 1 to 10 and give a short reason.
Return ONLY a single valid JSON object with these keys:
- score: number (1-10)
- passed: boolean (true if score >= 6)
- reason: string (2-3 sentences)
Do not include any text before or after the JSON."""


@app.task(bind=True, name="resume_parse_task")
def resume_parse_task(
    self,
    task_id: str,
    resume_text: str,
    model_id: str | None = None,
) -> dict:
    """
    Parse resume text into structured ATS data. Updates state RUNNING → COMPLETED/FAILED.
    """
    if not task_id:
        raise ValueError("task_id is required for state tracking")
    api_key = _gemini_api_key()
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not set")
    if not acquire(key="llm:gemini", max_wait_seconds=120.0):
        set_failed(task_id, "Rate limit: could not acquire token within 120s")
        raise RuntimeError("Rate limit: could not acquire token within 120s")

    resolved_model = model_id or RESUME_PARSE_MODEL
    set_running(task_id)
    start = time.perf_counter()
    try:
        prompt = f"{RESUME_PARSE_SYSTEM}\n\n---\nResume:\n{resume_text}"
        raw = _call_gemini_with_retry(prompt, resolved_model)
        text = (raw.get("text") or "").strip()
        # Handle markdown code block if present
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
        ats_data = json.loads(text)
        result = {"ats_data": ats_data, "model_id": resolved_model, "usage": raw.get("usage")}
        elapsed = time.perf_counter() - start
        usage = raw.get("usage") or {}
        record_llm_request(
            model=resolved_model,
            duration_seconds=elapsed,
            status="success",
            prompt_tokens=usage.get("prompt_tokens", 0) or 0,
            completion_tokens=usage.get("completion_tokens", 0) or 0,
        )
        set_completed(task_id, result)
        return result
    except json.JSONDecodeError as e:
        err_msg = f"Failed to parse model output as JSON: {e}"
        record_llm_request(model=resolved_model, duration_seconds=time.perf_counter() - start, status="failure")
        set_failed(task_id, err_msg)
        raise ValueError(err_msg) from e
    except Exception as e:
        err_msg = str(e)
        record_llm_request(model=resolved_model, duration_seconds=time.perf_counter() - start, status="failure")
        set_failed(task_id, err_msg)
        raise


@app.task(bind=True, name="resume_screen_task")
def resume_screen_task(
    self,
    task_id: str,
    resume_data: dict,
    job_description: str,
    model_id: str | None = None,
) -> dict:
    """
    Screen a candidate (structured resume) against a job description. Returns score, passed, reason.
    """
    if not task_id:
        raise ValueError("task_id is required for state tracking")
    api_key = _gemini_api_key()
    if not api_key:
        raise ValueError("GEMINI_API_KEY is not set")
    if not acquire(key="llm:gemini", max_wait_seconds=120.0):
        set_failed(task_id, "Rate limit: could not acquire token within 120s")
        raise RuntimeError("Rate limit: could not acquire token within 120s")

    resolved_model = model_id or RESUME_SCREEN_MODEL
    set_running(task_id)
    start = time.perf_counter()
    try:
        resume_json = json.dumps(resume_data, indent=2)
        prompt = f"{RESUME_SCREEN_SYSTEM}\n\n---\nCandidate resume (structured):\n{resume_json}\n\n---\nJob description:\n{job_description}"
        raw = _call_gemini_with_retry(prompt, resolved_model)
        text = (raw.get("text") or "").strip()
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
        screening = json.loads(text)
        result = {
            "screening": screening,
            "model_id": resolved_model,
            "usage": raw.get("usage"),
        }
        elapsed = time.perf_counter() - start
        usage = raw.get("usage") or {}
        record_llm_request(
            model=resolved_model,
            duration_seconds=elapsed,
            status="success",
            prompt_tokens=usage.get("prompt_tokens", 0) or 0,
            completion_tokens=usage.get("completion_tokens", 0) or 0,
        )
        set_completed(task_id, result)
        return result
    except json.JSONDecodeError as e:
        err_msg = f"Failed to parse model output as JSON: {e}"
        record_llm_request(model=resolved_model, duration_seconds=time.perf_counter() - start, status="failure")
        set_failed(task_id, err_msg)
        raise ValueError(err_msg) from e
    except Exception as e:
        err_msg = str(e)
        record_llm_request(model=resolved_model, duration_seconds=time.perf_counter() - start, status="failure")
        set_failed(task_id, err_msg)
        raise
