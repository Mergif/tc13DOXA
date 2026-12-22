from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(ENV_FILE)


class Settings(BaseSettings):
    PROJECT_NAME: str = "Doxa API"
    API_V1_PREFIX: str = "/api/v1"
    DEBUG: bool = False
    DATABASE_URL: str
    FRONTEND_ORIGINS: str = "http://localhost:5173"

    # External AI service (ai/ folder). The key is sent as X-AI-Key when set;
    # keep it in .env, never in code.
    AI_SERVICE_URL: str = "http://localhost:8001"
    AI_SERVICE_KEY: str | None = None
    AI_SERVICE_TIMEOUT: float = Field(default=120.0, ge=90.0)  # seconds; LLM calls are slow

    # Interview calendar rules checked on every scheduling (the AI proposals follow the same ones).
    INTERVIEW_TIMEZONE: str = "Africa/Algiers"
    INTERVIEW_BUFFER_MINUTES: int = Field(default=15, ge=0, le=120)  # free time around an evaluator's interviews
    INTERVIEW_MAX_PER_DAY: int = Field(default=4, ge=1, le=20)       # interviews per evaluator per (local) day

    # Uploaded candidate files (CV, cover letters...): never served directly, only through
    # the API after a permission check.
    # "s3" = Neon Object Storage bucket (default when AWS_ENDPOINT_URL_S3 is set, see
    # `neon env pull`); "local" = UPLOAD_DIR on this machine (tests, offline development).
    STORAGE_BACKEND: Literal["s3", "local"] | None = None
    S3_BUCKET: str = "uploads"
    AWS_ENDPOINT_URL_S3: str | None = None
    AWS_REGION: str | None = None
    AWS_ACCESS_KEY_ID: str | None = None
    AWS_SECRET_ACCESS_KEY: str | None = None
    UPLOAD_DIR: Path = Path(__file__).resolve().parents[2] / "private_uploads"
    MAX_UPLOAD_BYTES: int = 5 * 1024 * 1024

    # Optional e-mail copy of notifications. Empty SMTP_HOST = in-app notifications only.
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM_EMAIL: str = "noreply@localhost"
    SMTP_USE_TLS: bool = True

    @property
    def storage_backend(self) -> str:
        return self.STORAGE_BACKEND or ("s3" if self.AWS_ENDPOINT_URL_S3 else "local")

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()