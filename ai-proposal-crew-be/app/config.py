from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

DEFAULT_JWT_SECRET = "change-this-secret-in-production"
MIN_JWT_SECRET_LENGTH = 32
MIN_JWT_SECRET_DISTINCT_CHARS = 12
# Words that only appear in example or placeholder secrets.
PLACEHOLDER_MARKERS = ("replace", "change-this", "changeme", "change-me", "your-secret", "example", "placeholder")


def jwt_secret_problem(secret: str) -> str | None:
    """Why a JWT secret is unsafe for production, or None if it looks fine."""
    lowered = secret.lower()
    if secret == DEFAULT_JWT_SECRET or any(marker in lowered for marker in PLACEHOLDER_MARKERS):
        return "JWT_SECRET vẫn là giá trị mẫu."
    if len(secret) < MIN_JWT_SECRET_LENGTH:
        return f"JWT_SECRET phải dài ít nhất {MIN_JWT_SECRET_LENGTH} ký tự."
    if len(set(secret)) < MIN_JWT_SECRET_DISTINCT_CHARS:
        return "JWT_SECRET quá dễ đoán (ít ký tự khác nhau)."
    return None


class Settings(BaseSettings):
    app_name: str = "ProposalOps API"
    environment: str = "development"
    api_prefix: str = "/api/v1"
    database_driver: str = "postgresql+asyncpg"
    db_host: str = "localhost"
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_user: str = "proposal"
    db_pass: str = "proposal"
    database: str = "proposalops"
    database_path: str = "proposalops.db"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_timeout_seconds: int = Field(default=120, ge=10, le=900)
    jwt_secret: str = DEFAULT_JWT_SECRET
    access_token_expire_minutes: int = Field(default=1440, ge=5, le=10_080)
    frontend_origin: str = "http://localhost:3000"
    max_recent_proposals: int = Field(default=50, ge=1, le=200)
    max_request_bytes: int = Field(default=256_000, ge=10_000, le=10_000_000)

    # Crew jobs
    max_concurrent_jobs: int = Field(default=2, ge=1, le=8)
    max_active_jobs_per_user: int = Field(default=2, ge=1, le=50)
    max_runs_per_user_per_day: int = Field(default=30, ge=1, le=10_000)
    max_queued_jobs: int = Field(default=50, ge=1, le=10_000)
    job_timeout_seconds: int = Field(default=1800, ge=60, le=21_600)
    job_heartbeat_seconds: int = Field(default=30, ge=5, le=600)
    agent_max_iterations: int = Field(default=8, ge=1, le=50)

    # Sign-in protection
    login_max_attempts: int = Field(default=10, ge=1, le=1000)
    login_email_max_attempts: int = Field(default=50, ge=1, le=10_000)
    login_window_seconds: int = Field(default=300, ge=10, le=86_400)
    register_max_attempts: int = Field(default=10, ge=1, le=1000)
    register_window_seconds: int = Field(default=3600, ge=10, le=86_400)
    password_hash_concurrency: int = Field(default=4, ge=1, le=64)
    registration_enabled: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in {"production", "prod"}

    @model_validator(mode="after")
    def reject_weak_secret_in_production(self) -> "Settings":
        if self.is_production:
            problem = jwt_secret_problem(self.jwt_secret)
            if problem:
                raise ValueError(f"{problem} Hãy đặt một chuỗi ngẫu nhiên khi ENVIRONMENT=production.")
        return self

    @property
    def job_stale_seconds(self) -> int:
        """A running job whose heartbeat is older than this is treated as dead."""
        return max(self.job_heartbeat_seconds * 4, 120)

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.frontend_origin.split(",") if origin.strip()]

    @property
    def sqlalchemy_url(self) -> URL | str:
        if self.database_driver.startswith("sqlite"):
            if self.database_path == ":memory:":
                return "sqlite+aiosqlite:///:memory:"
            path = Path(self.database_path).expanduser().resolve()
            return f"sqlite+aiosqlite:///{path}"
        return URL.create(
            drivername=self.database_driver,
            username=self.db_user,
            password=self.db_pass,
            host=self.db_host,
            port=self.db_port,
            database=self.database,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
