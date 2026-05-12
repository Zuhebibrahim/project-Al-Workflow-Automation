from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "local"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    database_url: str = "sqlite:///./workflow.db"
    redis_url: str = "redis://localhost:6379/0"
    openai_api_key: str | None = None
    model_name: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"
    web_origin: str = "http://localhost:5173"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


@lru_cache
def get_settings() -> Settings:
    return Settings()
