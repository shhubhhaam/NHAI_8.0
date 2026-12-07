from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "NHAI DPR Verification API"
    app_env: str = "development"
    debug: bool = True

    # PostgreSQL / Supabase connection string
    database_url: str = "postgresql+psycopg://nhai:nhai_dev_password@localhost:5432/nhai_dpr"

    # Supabase Auth (service-role key is used only by the private bootstrap script)
    supabase_url: str | None = None
    supabase_anon_key: str | None = None
    supabase_service_role_key: str | None = None

    # Storage backend configuration
    storage_backend: Literal["local", "s3"] = "local"
    local_storage_dir: Path = Path("./data/storage")

    # Redis (for Celery background workers in later phases)
    redis_url: str = "redis://localhost:6379/0"


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
