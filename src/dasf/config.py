from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_prefix="DASF_",
        extra="ignore",
    )

    env: str = "development"
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: str = "INFO"
    run_store: Path = Path("data/runs")
    model_dir: Path = Path("data/models")
    llm_provider: str = "deterministic"
    openai_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("OPENAI_API_KEY", "DASF_OPENAI_API_KEY"),
    )
    openai_model: str = "gpt-5.6-luna"
    openai_reasoning_effort: Literal["none", "low", "medium", "high", "xhigh", "max"] = "low"
    openai_timeout_seconds: float = Field(default=30.0, ge=1, le=120)
    openai_max_output_tokens: int = Field(default=1200, ge=300, le=4000)
    max_concurrent_agents: int = Field(default=6, ge=1, le=12)
    persist_runs: bool = True

    @property
    def resolved_run_store(self) -> Path:
        return self.run_store if self.run_store.is_absolute() else PROJECT_ROOT / self.run_store

    @property
    def resolved_model_dir(self) -> Path:
        return self.model_dir if self.model_dir.is_absolute() else PROJECT_ROOT / self.model_dir

    @property
    def frontend_dir(self) -> Path:
        return PROJECT_ROOT / "frontend"

    @property
    def samples_dir(self) -> Path:
        return PROJECT_ROOT / "data" / "samples"


@lru_cache
def get_settings() -> Settings:
    return Settings()
