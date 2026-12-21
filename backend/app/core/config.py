from pathlib import Path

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

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()