from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import Response
from prometheus_client import REGISTRY, generate_latest

from src.api.routes import tasks, resume


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(title="Distributed Orchestrator", lifespan=lifespan)
app.include_router(tasks.router, prefix="/tasks", tags=["tasks"])
app.include_router(resume.router, prefix="/tasks/resume", tags=["resume"])


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/metrics")
def metrics():
    """Prometheus scrape endpoint (Phase 4). LLM metrics are pushed from workers to Pushgateway."""
    return Response(
        content=generate_latest(REGISTRY),
        media_type="text/plain; charset=utf-8",
    )
