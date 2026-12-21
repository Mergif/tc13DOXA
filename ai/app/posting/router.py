"""HTTP endpoints for step 3 (posting draft) and step 4 (channels + captions). The BACKEND calls these."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api_common import check_key, llm_errors
from app.request_assistant.schema import JobRequest

from .catalog import CHANNELS
from .schema import JobPosting, Terms, missing_posting
from .service import ChannelAdvice, UnsafeInstruction, draft_posting, plan_channels

router = APIRouter(prefix="/v1/posting", tags=["posting"], dependencies=[Depends(check_key)])


class DraftRequest(BaseModel):
    request: JobRequest                              # the HR-approved request
    terms: Terms = Field(default_factory=Terms)      # from the recruiter; empty fields become placeholders
    previous_draft: Optional[JobPosting] = None      # for "regenerate with an instruction"
    instruction: str = Field(default="", max_length=1000)  # e.g. "plus court", "in English"


class DraftResponse(BaseModel):
    posting: JobPosting
    missing: list[str]
    ready: bool
    dropped_ids: list[str]
    restored_ids: list[str]
    tokens: int
    warnings: list[str] = Field(default_factory=list)


class ChannelsRequest(BaseModel):
    posting: JobPosting
    request: JobRequest
    channels: list[str] = Field(default_factory=list)  # optional: caption exactly these channel ids


class ChannelsResponse(BaseModel):
    channels: list[ChannelAdvice]
    strategy_note: str
    warnings: list[str]
    tokens: int


class CompletenessRequest(BaseModel):
    posting: JobPosting
    request: JobRequest


class CompletenessResponse(BaseModel):
    missing: list[str]
    ready: bool


@router.post("/draft", response_model=DraftResponse)
def draft_endpoint(req: DraftRequest) -> DraftResponse:
    """First draft from the approved request, or a revision of previous_draft following instruction."""
    try:
        with llm_errors():
            r = draft_posting(req.request, req.terms, req.previous_draft, req.instruction)
    except UnsafeInstruction as e:
        raise HTTPException(422, str(e))
    return DraftResponse(posting=r.posting, missing=r.missing, ready=not r.missing,
                         dropped_ids=r.dropped_ids, restored_ids=r.restored_ids, tokens=r.tokens,
                         warnings=r.warnings)


@router.post("/channels", response_model=ChannelsResponse)
def channels_endpoint(req: ChannelsRequest) -> ChannelsResponse:
    """Rank every catalog channel and write captions for the recommended ones (or for `channels` if given)."""
    with llm_errors():
        plan = plan_channels(req.posting, req.request, req.channels)
    return ChannelsResponse(channels=plan.channels, strategy_note=plan.strategy_note,
                            warnings=plan.warnings, tokens=plan.tokens)


@router.get("/channels/catalog")
def catalog_endpoint() -> list[dict]:
    """The channels the AI can choose from (no AI, no cost)."""
    return [c.to_dict() for c in CHANNELS]


@router.post("/completeness", response_model=CompletenessResponse)
def completeness_endpoint(req: CompletenessRequest) -> CompletenessResponse:
    """Re-check a posting after the recruiter edited it by hand (no AI, no cost)."""
    m = missing_posting(req.posting, req.request)
    return CompletenessResponse(missing=m, ready=not m)
