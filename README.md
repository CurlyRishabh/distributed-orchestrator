# Distributed Orchestrator (Phase 1)

Phase 1: Simple queue — API enqueues a task to Redis; a Celery worker runs it (5s delay) and returns "Received Task".

## Prerequisites

- Python 3.10+
- Docker (for Redis)
- Optional: copy `.env.example` to `.env` and adjust

## Setup

### 1. Create a virtualenv and install dependencies

```bash
cd distributed-orchestrator
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Start Redis

```bash
docker compose up -d redis
```

Check that Redis is up: `docker compose ps` (redis should be healthy).

### 3. Run the worker

From the **project root** (so `config` and `src` are on `PYTHONPATH`). If you get import errors, run from the repo root or set `PYTHONPATH=.`:

```bash
celery -A src.worker.worker worker --loglevel=info
```

Leave this terminal running. You should see "celery@... ready."

### 4. Run the API

In a **second terminal**, from the project root:

```bash
source .venv/bin/activate
uvicorn src.api.main:app --reload --host 0.0.0.0 --port 8000
```

## Test the flow

1. **Enqueue a task**

   ```bash
   curl -X POST http://localhost:8000/tasks/hello -H "Content-Type: application/json" -d '{"name": "Phase One"}'
   ```

   Response example: `{"task_id":"...", "status":"queued"}`

2. **Watch the worker** — Within ~5 seconds you should see it log and complete the task.

3. **Get the result** (use the `task_id` from step 1):

   ```bash
   curl http://localhost:8000/tasks/hello/<task_id>
   ```

   After the worker finishes: `{"task_id":"...", "status":"SUCCESS", "result":"Received Task: Phase One"}`.

4. **Health check**

   ```bash
   curl http://localhost:8000/health
   ```

## Project layout (Phase 1)

```
config/settings.py     # Redis URL, etc.
src/
  api/main.py          # FastAPI app
  api/routes/tasks.py  # POST /tasks/hello, GET /tasks/hello/{task_id}
  worker/worker.py     # Celery app + hello_task (5s sleep)
docker-compose.yml     # Redis
```

## Next (Phase 2)

- LLM worker task and Redis-based rate limiter (token bucket).
