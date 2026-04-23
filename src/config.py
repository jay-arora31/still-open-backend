from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    google_places_api_key: str
    serpapi_key: str | None = None
    openai_api_key: str
    cache_ttl_seconds: int = 21600  # 6 hours
    request_timeout_s: int = 10
    total_budget_s: int = 30
    log_level: str = "INFO"
    allowed_origins: str = "http://localhost:5173"
    logfire_api_key: str | None = None

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
