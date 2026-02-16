# Distributed Orchestrator

Phase 1: Simple queue. Phase 2: LLM worker + rate limiter. Phase 3: Persistent state (PostgreSQL) + retries. Phase 4: Observability (Prometheus + Grafana).

## Prerequisites

- Python 3.10+
- Docker (for Redis and PostgreSQL, or use your own Postgres)
- Copy `.env.example` to `.env` and set `GOOGLE_API_KEY` (and `DATABASE_URL` for Phase 3)

## Setup

### 1. Create a virtualenv and install dependencies

```bash
cd distributed-orchestrator
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Start Redis (and Postgres for Phase 3)

```bash
docker compose up -d redis postgres
```

Check services: `docker compose ps` (redis and postgres should be healthy). Tables are created automatically on first API/worker use.

### 3. Run the worker

From the **project root** (so `config` and `src` are on `PYTHONPATH`). If you get import errors, run from the repo root or set `PYTHONPATH=.`:

```bash
celery -A src.worker.worker worker --loglevel=info
```

On **macOS**, if you see `objc_initializeAfterForkError` or the worker crashing on task run, use the solo pool (no fork):  
`celery -A src.worker.worker worker --loglevel=info --pool=solo`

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
- **GET /tasks/llm/{task_id}** — Get status from **persistent state** (Phase 3): `{"status": "COMPLETED", "result": {"text": "...", "usage": {...}}}`. Returns 404 if task not found.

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
- `LLM_MODEL` — Gemini model, e.g. `gemini-1.5-flash`, `gemini-1.5-pro`, `gemini-2.0-flash`
- `DATABASE_URL` — PostgreSQL connection string for Phase 3 state store

---

## Phase 3: Persistent state and retries

- **State store:** Each LLM task is stored in PostgreSQL (`task_state` table) with status `PENDING` → `RUNNING` → `COMPLETED` or `FAILED`. GET `/tasks/llm/{task_id}` reads from the DB, so you can poll or resume after a restart.
- **Retries:** The worker wraps the Gemini call in **exponential backoff** (2s, 4s, 8s, up to 4 attempts) via `tenacity`. On final failure, state is set to `FAILED` with the error message.
- **No lost tasks:** If a worker crashes, the task remains in `RUNNING` or `PENDING`; you can re-enqueue or inspect state.

### Run Phase 3

1. Start Postgres: `docker compose up -d postgres` (or set `DATABASE_URL` to your existing DB).
2. Ensure `.env` has `DATABASE_URL=postgresql://postgres:postgres@localhost:5432/orchestrator` (or your URL).
3. POST `/tasks/llm` returns a `task_id` (UUID). Use GET `/tasks/llm/{task_id}` to read status/result from the database.

---

## Phase 4: Observability (Prometheus + Grafana)

- **Metrics:** The worker records `llm_request_duration_seconds` (histogram by model and status) and `tokens_consumed_total` (counter by model and type: prompt/completion) and pushes them to a **Pushgateway**. The API exposes **GET /metrics** for Prometheus.
- **Stack:** Run `docker compose up -d pushgateway prometheus grafana`. Prometheus scrapes the API and the Pushgateway; Grafana (http://localhost:3000, admin/admin) can use Prometheus as a data source.

### Run Phase 4

1. Start the observability stack: `docker compose up -d pushgateway prometheus grafana`
2. Ensure the worker can reach the Pushgateway (default `METRICS_PUSHGATEWAY_URL=http://localhost:9091` in `.env`).
3. Run some LLM tasks; the worker will push metrics after each task.
4. In Grafana: add data source **Prometheus** with URL `http://prometheus:9090` (from inside Docker) or `http://host.docker.internal:9090` (from host). Create panels, e.g.:
   - **LLM request duration:** `histogram_quantile(0.95, rate(llm_request_duration_seconds_bucket[5m]))`
   - **Tokens consumed:** `sum(rate(tokens_consumed_total[5m])) by (type)`

### Config (optional in `.env`)

- `METRICS_PUSHGATEWAY_URL` — where the worker pushes metrics (default http://localhost:9091)

---

## Resume score workflow (DAG: parse → screen)

- **POST /tasks/resume/score** — Start the full pipeline: parse resume then screen against job description. Body: `{"resume_text": "...", "job_description": "..."}`. Returns `workflow_id`.
- **GET /tasks/resume/score/{workflow_id}** — Poll for status. When `status` is `COMPLETED`, response includes `score`, `passed`, `reason` from the screen step.

The engine (`src/engine`) runs a tick after each step; when parse completes it enqueues screen with parse output as context.

---

## Project layout

```
config/settings.py       # Redis, API, LLM, DB, metrics_pushgateway_url
docker/prometheus.yml    # Prometheus scrape config (API + Pushgateway)
src/
  api/main.py            # FastAPI app; GET /metrics (Phase 4)
  api/routes/tasks.py    # /tasks/hello, /tasks/llm (POST + GET from state)
  api/routes/resume.py   # /tasks/resume/parse, /screen, /score (workflow)
  engine/
    dag_parser.py        # WorkflowEngine: dependencies → ready steps
    workflow_env.py     # run_workflow_tick: enqueue steps, inject context
  observability/
    metrics.py           # record_llm_request; worker pushes to Pushgateway
  state/
    models.py            # TaskState, WorkflowRun
    store.py             # create_task, get_task; create_workflow_run, get_workflow_run
    database.py          # Engine + session; creates tables on first use
  worker/
    worker.py            # Celery app; includes llm, resume, workflow tasks
    rate_limiter.py      # Redis token bucket (Phase 2)
    tasks/llm.py         # llm_task: state + retries + metrics (Phase 4)
    tasks/resume.py      # resume_parse_task, resume_screen_task (optional workflow_id)
    tasks/workflow.py    # workflow_tick: advances workflow run
docker-compose.yml       # Redis, Postgres, Pushgateway, Prometheus, Grafana
```
