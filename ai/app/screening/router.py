"""HTTP endpoint for pre-screening (step 6). The BACKEND calls it with the approved request and the applicants."""
from dataclasses import asdict
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api_common import check_key, llm_errors
from app.cv.store import load_pool, profiles_info
from app.cv.text import plain
from app.db import DBNotConfigured, session
from app.request_assistant.schema import JobRequest

from .service import screen

router = APIRouter(prefix="/v1/screening", tags=["screening"], dependencies=[Depends(check_key)])


class ScreenRequest(BaseModel):
    request: JobRequest                              # the approved request (its requirements q1, q2... are the criteria)
    cv_ids: Optional[list[str]] = None               # the applicants of this posting; None = every CV in the pool
    top_n: int = Field(30, ge=0, le=100)             # how many the LLM judges (0 = ranking only, free)
    judge_cv_ids: Optional[list[str]] = None         # "screen more": judge exactly these instead of the top N
    language: Literal["fr", "en"] = "fr"             # language of the reasons and summaries


class EvidenceOut(BaseModel):
    item_id: str
    text: str
    quote: str


class VerdictOut(BaseModel):
    requirement_id: str
    label: str
    level: str
    verdict: str                                     # met / partial / not_met / unclear
    note: str
    evidence: list[EvidenceOut]                      # the highlighted passages (taken from the CV, never written by the AI)


class CandidateOut(BaseModel):
    cv_id: str
    name: str = ""
    city: str = ""
    city_match: bool = False                         # lives in a city of the request (shown, never used to rank)
    rank: int
    score: float
    judged: bool
    suggestion: Optional[str] = None                 # shortlist / to_review / not_a_fit (a suggestion: the recruiter decides)
    reason: str = ""                                 # draft reason, to edit and store
    summary: str = ""
    verdicts: list[VerdictOut] = Field(default_factory=list)
    best_evidence: dict = Field(default_factory=dict)  # stage 1: requirement id -> best item, for unjudged candidates
    warnings: list[str] = Field(default_factory=list)


class ScreenResponse(BaseModel):
    candidates: list[CandidateOut]
    pool_size: int
    judged: int
    tokens: int


@router.post("/run", response_model=ScreenResponse)
def run_endpoint(req: ScreenRequest) -> ScreenResponse:
    """Stage 1 ranks every applicant (free), stage 2 has the LLM judge the top N with cited evidence."""
    if not req.request.requirements:
        raise HTTPException(422, "the request has no requirements to screen against")
    try:
        with session() as s:
            pool = load_pool(s, req.cv_ids)
            info = profiles_info(s, sorted({c.cv_id for c in pool}))
    except DBNotConfigured as e:
        raise HTTPException(503, str(e))
    if not pool:
        return ScreenResponse(candidates=[], pool_size=0, judged=0, tokens=0)

    with llm_errors():
        result = screen(req.request, pool, req.top_n, req.judge_cv_ids, req.language)

    cities = {plain(p.city) for p in req.request.positions if p.city}
    out = []
    for c in result.candidates:
        who = info.get(c.cv_id, {})
        city = who.get("city", "")
        data = asdict(c)
        out.append(CandidateOut(**data, name=who.get("name", ""), city=city, city_match=bool(city) and plain(city) in cities))
    return ScreenResponse(candidates=out, pool_size=result.pool_size, judged=result.judged, tokens=result.tokens)
