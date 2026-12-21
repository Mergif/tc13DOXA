"""HTTP endpoints of the request assistant. The BACKEND calls these, not the browser."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api_common import check_key, llm_errors

from .schema import JobRequest, missing_fields
from .service import HistoryItem, turn


router = APIRouter(
    prefix="/v1/request-assistant",
    tags=["request-assistant"],
    dependencies=[Depends(check_key)],
)


class TurnRequest(BaseModel):
    draft: JobRequest = Field(default_factory=JobRequest)
    history: list[HistoryItem] = Field(default_factory=list, max_length=60)
    message: str = Field(min_length=1, max_length=2000)


class TurnResponse(BaseModel):
    draft: JobRequest
    message: str
    quick_replies: list[str]
    missing: list[str]
    ready: bool
    history: list[HistoryItem]
    tokens: int
    warnings: list[str] = Field(default_factory=list)


class CompletenessResponse(BaseModel):
    missing: list[str]
    ready: bool


@router.post("/turn", response_model=TurnResponse)
def turn_endpoint(req: TurnRequest) -> TurnResponse:
    """One chat turn. Send the current draft + history + the manager's message."""
    with llm_errors():
        r = turn(req.draft, req.history, req.message)
    return TurnResponse(
        draft=r.draft, message=r.message, quick_replies=r.quick_replies,
        missing=r.missing, ready=not r.missing, history=r.history, tokens=r.tokens,
        warnings=r.warnings,
    )


@router.post("/completeness", response_model=CompletenessResponse)
def completeness_endpoint(draft: JobRequest) -> CompletenessResponse:
    """No AI, no cost: what is still missing in a request? (usable for HR's completeness indicator)"""
    m = missing_fields(draft)
    return CompletenessResponse(missing=m, ready=not m)
