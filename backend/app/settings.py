"""Application settings loaded from environment variables."""

from typing import Any

from pydantic import ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for RivalDiff backend."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- LLM providers (free tiers only; leave blank to disable a provider) ---
    groq_api_key: str = ""
    gemini_api_key: str = ""
    openrouter_api_key: str = ""
    ollama_base_url: str = ""

    # --- App ---
    app_env: str = "development"
    cors_allowed_origins: str = "http://localhost:5173"
    database_url: str = "sqlite:///./rivaldiff.db"
    run_ttl_days: int = 7
    live_runs_per_ip_per_hour: int = 6
    shared_quota_safety_ratio: float = 0.8
    enable_chaos: bool = False
    git_sha: str = ""

    @field_validator(
        "app_env",
        "cors_allowed_origins",
        "database_url",
        "run_ttl_days",
        "live_runs_per_ip_per_hour",
        "shared_quota_safety_ratio",
        "enable_chaos",
        mode="before",
    )
    @classmethod
    def _empty_str_to_default(cls, value: Any, info: ValidationInfo) -> Any:
        """Fall back to field default when an env var is set to an empty string."""
        if isinstance(value, str) and value.strip() == "" and info.field_name is not None:
            return cls.model_fields[info.field_name].default
        return value

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]


settings = Settings()
