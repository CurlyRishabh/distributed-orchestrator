"""
Resume ATS pipeline tasks (Option B): separate parse and screen tasks.
Uses Pydantic schemas + Gemini structured output (response_schema); no manual JSON strip/parse.
"""
import json
import time

from pydantic import ValidationError
from tenacity import retry, stop_after_attempt, wait_exponential

from src.worker.worker import app
from src.worker.rate_limiter import acquire
from config.settings import settings
from src.model.gemini import GeminiLLM
from src.model.resume_schemas import ResumeATSParseResult, ScreeningResult
from src.state.store import set_running, set_completed, set_failed
from src.observability.metrics import record_llm_request

RESUME_PARSE_MODEL = "gemini-2.5-flash"
RESUME_SCREEN_MODEL = "gemini-2.5-flash"


def _gemini_api_key() -> str:
    return settings.gemini_api_key or settings.google_api_key


@retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=1, min=2, max=8),
    reraise=True,
)
def _call_gemini_structured(prompt: str, model_id: str, response_schema: type):
    """Call Gemini with structured output; returns dict with parsed (Pydantic model), usage, model_id."""
    llm = GeminiLLM(api_key=_gemini_api_key())
    return llm.generate_structured(prompt, response_schema=response_schema, model_id=model_id)


RESUME_PARSE_INSTRUCTION = """You are a resume parser. Extract structured ATS-friendly data from the resume text below.
Use the exact schema provided: full_name, email, phone, summary, skills (list of strings), experience (list of {title, company, duration, description}), education (list of {degree, institution, year}). Use null or empty list when not found."""

RESUME_SCREEN_INSTRUCTION = """You are a hiring screener. Given the candidate's structured resume and the job description, score the fit from 1 to 10 and set passed=true if score >= 6. Give a short reason in 2-3 sentences."""


@app.task(bind=True, name="resume_parse_task")
def resume_parse_task(
    self,
    task_id: str,
    resume_text: str,
    model_id: str | None = None,
    workflow_id: str | None = None,
) -> dict:
    """
    Parse resume text into structured ATS data (Pydantic schema). Updates state RUNNING → COMPLETED/FAILED.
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
        prompt = f"{RESUME_PARSE_INSTRUCTION}\n\n---\nResume:\n{resume_text}"
        raw = _call_gemini_structured(prompt, resolved_model, ResumeATSParseResult)
        parsed = raw.get("parsed")
        if parsed is None:
            text = (raw.get("text") or "").strip()
            parsed = ResumeATSParseResult.model_validate_json(text)
        ats_data = parsed.model_dump()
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
        if workflow_id:
            from src.worker.tasks.workflow import workflow_tick
            workflow_tick.delay(workflow_id)
        return result
    except ValidationError as e:
        err_msg = f"Model output did not match schema: {e}"
        record_llm_request(model=resolved_model, duration_seconds=time.perf_counter() - start, status="failure")
        set_failed(task_id, err_msg)
        if workflow_id:
            from src.worker.tasks.workflow import workflow_tick
            workflow_tick.delay(workflow_id)
        raise ValueError(err_msg) from e
    except json.JSONDecodeError as e:
        err_msg = f"Failed to parse model output as JSON: {e}"
        record_llm_request(model=resolved_model, duration_seconds=time.perf_counter() - start, status="failure")
        set_failed(task_id, err_msg)
        if workflow_id:
            from src.worker.tasks.workflow import workflow_tick
            workflow_tick.delay(workflow_id)
        raise ValueError(err_msg) from e
    except Exception as e:
        err_msg = str(e)
        record_llm_request(model=resolved_model, duration_seconds=time.perf_counter() - start, status="failure")
        set_failed(task_id, err_msg)
        if workflow_id:
            from src.worker.tasks.workflow import workflow_tick
            workflow_tick.delay(workflow_id)
        raise


@app.task(bind=True, name="resume_screen_task")
def resume_screen_task(
    self,
    task_id: str,
    resume_data: dict,
    job_description: str,
    model_id: str | None = None,
    workflow_id: str | None = None,
) -> dict:
    """
    Screen a candidate (structured resume) against a job description (Pydantic schema). Returns score, passed, reason.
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
        prompt = f"{RESUME_SCREEN_INSTRUCTION}\n\n---\nCandidate resume (structured):\n{resume_json}\n\n---\nJob description:\n{job_description}"
        raw = _call_gemini_structured(prompt, resolved_model, ScreeningResult)
        parsed = raw.get("parsed")
        if parsed is None:
            text = (raw.get("text") or "").strip()
            parsed = ScreeningResult.model_validate_json(text)
        screening = parsed.model_dump()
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
        if workflow_id:
            from src.worker.tasks.workflow import workflow_tick
            workflow_tick.delay(workflow_id)
        return result
    except ValidationError as e:
        err_msg = f"Model output did not match schema: {e}"
        record_llm_request(model=resolved_model, duration_seconds=time.perf_counter() - start, status="failure")
        set_failed(task_id, err_msg)
        if workflow_id:
            from src.worker.tasks.workflow import workflow_tick
            workflow_tick.delay(workflow_id)
        raise ValueError(err_msg) from e
    except json.JSONDecodeError as e:
        err_msg = f"Failed to parse model output as JSON: {e}"
        record_llm_request(model=resolved_model, duration_seconds=time.perf_counter() - start, status="failure")
        set_failed(task_id, err_msg)
        if workflow_id:
            from src.worker.tasks.workflow import workflow_tick
            workflow_tick.delay(workflow_id)
        raise ValueError(err_msg) from e
    except Exception as e:
        err_msg = str(e)
        record_llm_request(model=resolved_model, duration_seconds=time.perf_counter() - start, status="failure")
        set_failed(task_id, err_msg)
        if workflow_id:
            from src.worker.tasks.workflow import workflow_tick
            workflow_tick.delay(workflow_id)
        raise
