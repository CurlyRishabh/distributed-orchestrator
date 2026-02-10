from contextlib import asynccontextmanager

from fastapi import FastAPI

from config.settings import settings
from src.api.routes import tasks

@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(title="Distributed Orchestrator", lifespan=lifespan)
app.include_router(tasks.router, prefix="/tasks", tags=["tasks"])


@app.get("/health")
def health():
    return {"status": "ok"}
