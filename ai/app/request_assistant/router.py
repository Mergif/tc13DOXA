"""HTTP endpoints of the request assistant. The BACKEND calls these, not the browser."""
import os
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from langchain_core.exceptions import LangChainException
from openai import OpenAIError  # langchain-openai raises the provider's errors (bad key, quota, timeout...)
from pydantic import BaseModel, Field

from app.llm import LLMNotConfigured, LLMOutputError

from .schema import JobRequest, missing_fields
from .service import HistoryItem, turn


def check_key(x_ai_key: Optional[str] = Header(default=None)) -> None:
    expected = os.getenv("AI_SERVICE_KEY")
    if expected and x_ai_key != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing X-AI-Key header")


router = APIRouter(
    prefix="/v1/request-assistant",
    tags=["request-assistant"],
    dependencies=[Depends(check_key)],
)


class TurnRequest(BaseModel):
    draft: JobRequest = Field(default_factory=JobRequest)
    history: list[HistoryItem] = Field(default_factory=list)
    message: str = Field(min_length=1)


class TurnResponse(BaseModel):
    draft: JobRequest
    message: str
    quick_replies: list[str]
    missing: list[str]
    ready: bool
    history: list[HistoryItem]
    tokens: int


class CompletenessResponse(BaseModel):
    missing: list[str]
    ready: bool


@router.post("/turn", response_model=TurnResponse)
def turn_endpoint(req: TurnRequest) -> TurnResponse:
    """One chat turn. Send the current draft + history + the manager's message."""
    try:
        r = turn(req.draft, req.history, req.message)
    except LLMNotConfigured as e:
        raise HTTPException(status_code=503, detail=str(e))
    except LLMOutputError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except (OpenAIError, LangChainException) as e:  # provider errors, model refusal
        raise HTTPException(status_code=502, detail=f"LLM provider error: {e}")
    return TurnResponse(
        draft=r.draft, message=r.message, quick_replies=r.quick_replies,
        missing=r.missing, ready=not r.missing, history=r.history, tokens=r.tokens,
    )


@router.post("/completeness", response_model=CompletenessResponse)
def completeness_endpoint(draft: JobRequest) -> CompletenessResponse:
    """No AI, no cost: what is still missing in a request? (usable for HR's completeness indicator)"""
    m = missing_fields(draft)
    return CompletenessResponse(missing=m, ready=not m)
