"""HTTP plumbing shared by every router: the backend-only shared secret and LLM error -> HTTP code mapping."""
import os
from contextlib import contextmanager
from typing import Optional

from fastapi import Header, HTTPException
from langchain_core.exceptions import LangChainException
from openai import OpenAIError  # langchain-openai raises the provider's errors (bad key, quota, timeout...)

from app.llm import LLMNotConfigured, LLMOutputError


def check_key(x_ai_key: Optional[str] = Header(default=None)) -> None:
    """If AI_SERVICE_KEY is set, only callers sending it in X-AI-Key (our backend) get in."""
    expected = os.getenv("AI_SERVICE_KEY")
    if expected and x_ai_key != expected:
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
