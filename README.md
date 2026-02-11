# Distributed Orchestrator

Phase 1: Simple queue. Phase 2: LLM worker + Redis token-bucket rate limiter.

## Prerequisites

- Python 3.10+
- Docker (for Redis)
- Copy `.env.example` to `.env` and set `GOOGLE_API_KEY` for Phase 2 LLM tasks (get one at [Google AI Studio](https://aistudio.google.com/apikey))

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

---

## Phase 2: LLM worker and rate limiter

Requires `GOOGLE_API_KEY` in `.env` (Google AI Studio API key). The worker uses a Redis token bucket so you can run many requests without hitting provider rate limits (default: 100 requests/minute).

### Endpoints

- **POST /tasks/llm** — Enqueue an LLM task. Body: `{"prompt": "Your question here"}`. Returns `task_id`.
- **GET /tasks/llm/{task_id}** — Get result: `{"status": "SUCCESS", "result": {"text": "...", "usage": {...}}}`.

### Test Phase 2

```bash
# Enqueue
curl -X POST http://localhost:8000/tasks/llm -H "Content-Type: application/json" -d '{"prompt": "Say hello in one word"}'

# Get result (use task_id from above)
curl http://localhost:8000/tasks/llm/<task_id>
```

### Config (optional in `.env`)

- `RATE_LIMIT_CAPACITY` — bucket size (default 100)
- `RATE_LIMIT_REFILL_PER_SECOND` — refill rate (default 100/60)
- `LLM_MODEL` — Gemini model, e.g. `gemini-1.5-flash` (default), `gemini-1.5-pro`, `gemini-2.0-flash`

---

## Project layout

```
config/settings.py       # Redis, API, LLM, rate limit
src/
  api/main.py            # FastAPI app
  api/routes/tasks.py    # /tasks/hello, /tasks/llm (POST + GET)
  worker/
    worker.py            # Celery app + hello_task; includes llm task
    rate_limiter.py      # Redis token bucket (Phase 2)
    tasks/llm.py         # llm_task: acquire token → call LLM
docker-compose.yml       # Redis
```

## Next (Phase 3)

- Persistent state (PostgreSQL/Redis) and retries with exponential backoff.
