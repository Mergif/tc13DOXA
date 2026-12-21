"""HTTP plumbing shared by every router: the backend-only shared secret and LLM error -> HTTP code mapping."""
import logging
import os
from contextlib import contextmanager
from typing import Optional

from fastapi import Header, HTTPException
from langchain_core.exceptions import LangChainException
from openai import OpenAIError  # langchain-openai raises the provider's errors (bad key, quota, timeout...)

from app.llm import LLMNotConfigured, LLMOutputError

logger = logging.getLogger(__name__)


def _require_key() -> bool:
    return os.getenv("AI_REQUIRE_KEY", "").strip().lower() in ("1", "true", "yes", "on")


def warn_if_auth_open() -> None:
    """Log a startup warning when AI_SERVICE_KEY is not configured."""
    if not os.getenv("AI_SERVICE_KEY"):
        if _require_key():
            logger.error("AI_REQUIRE_KEY is enabled but AI_SERVICE_KEY is unset; all protected endpoints will return 503.")
        else:
            logger.warning("AI_SERVICE_KEY is not set: endpoints are unauthenticated (set AI_REQUIRE_KEY=true in prod).")


def check_key(x_ai_key: Optional[str] = Header(default=None)) -> None:
    """If AI_SERVICE_KEY is set, only callers sending it in X-AI-Key (our backend) get in.
    If AI_REQUIRE_KEY=true and AI_SERVICE_KEY is missing, fail closed with 503."""
    expected = os.getenv("AI_SERVICE_KEY")
    if not expected:
        if _require_key():
            raise HTTPException(status_code=503, detail="AI_SERVICE_KEY is required but not configured")
        return
    if x_ai_key != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing X-AI-Key header")


@contextmanager
def llm_errors():
    """503 = no API key, 502 = unusable model output or provider error (bad key, quota, timeout, refusal)."""
    try:
        yield
    except LLMNotConfigured as e:
        raise HTTPException(status_code=503, detail=str(e))
    except LLMOutputError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except (OpenAIError, LangChainException) as e:
        raise HTTPException(status_code=502, detail=f"LLM provider error: {e}")
