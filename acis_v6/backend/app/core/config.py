"""Application settings loaded from environment variables or acis_v6/.env.

Never hardcodes real credentials and masks secrets via SecretStr.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Paths anchored relative to acis_v6/backend/app/core/config.py
BACKEND_DIR = Path(__file__).resolve().parents[2]
ACIS_V6_ROOT = BACKEND_DIR.parent
REPO_ROOT = ACIS_V6_ROOT.parent
DEFAULT_ENV_FILE = ACIS_V6_ROOT / ".env"


class Settings(BaseSettings):
    """Typed ACIS V6 runtime configuration."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    postgres_host: str = Field(default="127.0.0.1")
    postgres_port: int = Field(default=5436, ge=1, le=65535)
    postgres_db: str = Field(default="acis_v6")
    postgres_user: str = Field(default="acis_admin")
    postgres_password: SecretStr = Field(default=SecretStr(""))
    database_url_override: SecretStr | None = Field(default=None, alias="DATABASE_URL")

    storage_wgs84_epsg: int = Field(default=4326)
    baramati_utm_epsg: int = Field(default=32643)

    legacy_sqlite_path: str = Field(
        default=str(
            REPO_ROOT / "SoilPilot_Pune_District_Data" / "03_Processed_GIS" / "soilpilot_cadastral.sqlite"
        )
    )
    log_level: str = Field(default="INFO")
    environment: str = Field(default="local_dev")
    auth_secret: SecretStr | None = Field(default=None, alias="ACIS_AUTH_SECRET")
    auth_token_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    review_decisions_enabled: bool = Field(default=False, alias="ACIS_REVIEW_DECISIONS_ENABLED")
    celery_broker_url: str = Field(default="redis://127.0.0.1:6379/0", alias="CELERY_BROKER_URL")
    celery_result_backend: str = Field(default="redis://127.0.0.1:6379/1", alias="CELERY_RESULT_BACKEND")
    celery_task_always_eager: bool = Field(default=False, alias="CELERY_TASK_ALWAYS_EAGER")

    def build_database_url(self, db_name: str | None = None) -> str:
        """Return a SQLAlchemy/Psycopg3 URL without logging credentials."""
        if db_name is None and self.database_url_override is not None:
            raw_override = self.database_url_override.get_secret_value().strip()
            if raw_override:
                return raw_override
        target_db = db_name or self.postgres_db
        user = quote_plus(self.postgres_user)
        password = quote_plus(self.postgres_password.get_secret_value())
        return (
            f"postgresql+psycopg://{user}:{password}"
            f"@{self.postgres_host}:{self.postgres_port}/{target_db}"
        )

    def resolved_legacy_sqlite_path(self) -> Path:
        """Resolve LEGACY_SQLITE_PATH relative to acis_v6/.env directory or repo root."""
        raw = Path(self.legacy_sqlite_path)
        if raw.is_absolute():
            return raw
        for anchor in (ACIS_V6_ROOT, BACKEND_DIR, REPO_ROOT):
            candidate = (anchor / raw).resolve()
            if candidate.exists():
                return candidate
        return (ACIS_V6_ROOT / raw).resolve()

    @property
    def staging_dir(self) -> Path:
        return ACIS_V6_ROOT / "data" / "staging"

    @property
    def rejected_dir(self) -> Path:
        return ACIS_V6_ROOT / "data" / "rejected"

    @property
    def reports_dir(self) -> Path:
        return ACIS_V6_ROOT / "data" / "reports"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings singleton."""
    return Settings()
