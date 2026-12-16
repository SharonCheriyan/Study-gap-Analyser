import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url

_BACKEND_ENV_FILE = str(Path(__file__).resolve().parents[2] / ".env")
_INSECURE_DEV_SECRETS = {
    "dev-only-insecure-secret-change-before-production-32chars",
    "local-dev-secret-key-change-in-production-32chars-min",
}


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=(_BACKEND_ENV_FILE, ".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AI University Study Gap Analyzer"
    app_env: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    database_url: str = "sqlite:///./study_gap_dev.db"

    jwt_secret_key: str = Field(
        default="dev-only-insecure-secret-change-before-production-32chars",
        min_length=32,
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    password_reset_expire_minutes: int = 30

    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://study-gap-analyser.vercel.app",
    ]

    storage_backend: Literal["local", "supabase"] = "local"
    storage_root: Path = Path("./storage/documents")
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "studygap-documents"
    max_upload_size_mb: int = 25

    llm_provider: str = "gemini"
    llm_api_key: str = ""
    gemini_api_key: str = ""
    llm_model: str = "gemini-2.5-flash"
    llm_base_url: str = ""
    llm_timeout_seconds: int = 45
    embedding_model: str = "text-embedding-004"
    embedding_dim: int = 768

    tesseract_cmd: str = ""
    docker_sandbox_image: str = "study-gap-python-sandbox:latest"

    rate_limit_enabled: bool = True

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {"'", '"'}:
            cleaned = cleaned[1:-1].strip()
        if cleaned.startswith("postgres://"):
            cleaned = "postgresql+psycopg://" + cleaned[len("postgres://") :]
        elif cleaned.startswith("postgresql://"):
            cleaned = "postgresql+psycopg://" + cleaned[len("postgresql://") :]

        if cleaned.startswith("postgresql"):
            parsed = make_url(cleaned)
            host = (parsed.host or "").lower()
            if (host.endswith(".supabase.co") or host.endswith(".pooler.supabase.com")) and "sslmode" not in parsed.query:
                cleaned = parsed.update_query_dict({"sslmode": "require"}).render_as_string(hide_password=False)
        return cleaned

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(v).strip().rstrip("/") for v in value if str(v).strip()]
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                return [str(v).strip().rstrip("/") for v in parsed if str(v).strip()]
            return [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def _validate_and_finalize(self) -> "Settings":
        if not self.llm_api_key.strip() and self.gemini_api_key.strip():
            self.llm_api_key = self.gemini_api_key.strip()

        if self.app_env.strip().lower() == "production":
            if "cors_origins" not in self.model_fields_set:
                self.cors_origins = [
                    origin
                    for origin in self.cors_origins
                    if not origin.startswith("http://localhost")
                    and not origin.startswith("http://127.0.0.1")
                ]
            if self.jwt_secret_key.strip() in _INSECURE_DEV_SECRETS:
                raise ValueError(
                    "JWT_SECRET_KEY must be set to a secure secret when APP_ENV=production."
                )
            if self.storage_backend == "supabase":
                if not self.supabase_url.strip() or not self.supabase_service_role_key.strip():
                    raise ValueError(
                        "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required when STORAGE_BACKEND=supabase."
                    )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
