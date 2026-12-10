from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "SentinelIOps"
    environment: str = "development"
    log_level: str = "INFO"

    prometheus_url: str = "http://localhost:9090"
    prometheus_timeout_seconds: float = 10.0

    # Optional local LLM configuration.
    ollama_enabled: bool = False
    ollama_base_url: str = "http://172.25.160.1:11434"
    ollama_model: str = "qwen3.5:2b"
    ollama_timeout_seconds: float = Field(default=90.0, gt=0)
    ollama_num_predict: int = Field(default=1000, gt=0)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
