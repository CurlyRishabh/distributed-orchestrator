"""
Prometheus metrics for Phase 4. Worker pushes to Pushgateway; API exposes /metrics.
"""
import time
from typing import Optional

from prometheus_client import CollectorRegistry, Counter, Histogram, push_to_gateway

from config.settings import settings

# Registry used by the worker to push metrics (separate process from API)
_worker_registry = CollectorRegistry()

LLM_REQUEST_DURATION = Histogram(
    "llm_request_duration_seconds",
    "Time spent in LLM API call",
    ["model", "status"],
    registry=_worker_registry,
)
TOKENS_CONSUMED_TOTAL = Counter(
    "tokens_consumed_total",
    "Total tokens consumed by the LLM",
    ["model", "type"],  # type: prompt, completion
    registry=_worker_registry,
)


def record_llm_request(
    model: str,
    duration_seconds: float,
    status: str = "success",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
) -> None:
    """Record one LLM request for observability. Call from worker after each LLM task."""
    LLM_REQUEST_DURATION.labels(model=model, status=status).observe(duration_seconds)
    if prompt_tokens > 0:
        TOKENS_CONSUMED_TOTAL.labels(model=model, type="prompt").inc(prompt_tokens)
    if completion_tokens > 0:
        TOKENS_CONSUMED_TOTAL.labels(model=model, type="completion").inc(completion_tokens)

    gateway = (settings.metrics_pushgateway_url or "").strip()
    if gateway:
        try:
            push_to_gateway(
                gateway,
                job="orchestrator-worker",
                registry=_worker_registry,
            )
        except Exception:
            pass  # avoid breaking the task on metrics push failure
