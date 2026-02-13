from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    # Phase 2: LLM (Gemini API – https://aistudio.google.com/app/apikey)
    gemini_api_key: str = ""
    google_api_key: str = ""  # deprecated alias; use GEMINI_API_KEY
    llm_model: str = "gemini-2.0-flash"

    # Rate limit: token bucket (request-based), refill per second, capacity
    rate_limit_capacity: int = 100
    rate_limit_refill_per_second: float = 100 / 60  # 100 requests per minute

    # Phase 3: State store (PostgreSQL)
    database_url: str = "postgresql://postgres:postgres@localhost:5432/orchestrator"

    # Phase 4: Observability (worker pushes to Pushgateway; optional)
    metrics_pushgateway_url: str = "http://localhost:9091"


settings = Settings()
