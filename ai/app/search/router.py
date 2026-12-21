"""HTTP endpoint for the free CV search. The BACKEND decides which CVs the user may see (cv_ids)."""
from dataclasses import asdict
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api_common import check_key, llm_errors
from app.cv.schema import detect_language
from app.cv.store import profiles_info, search_chunks
from app.db import DBNotConfigured, session
from app.security import detect_injection_signals, direct_refusal, format_warning, strip_invisible

from .service import CHUNKS, answer_question

router = APIRouter(prefix="/v1/search", tags=["search"], dependencies=[Depends(check_key)])


class SearchRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    cv_ids: Optional[list[str]] = None        # what this user may see (None = every CV); enforced by the backend's choice
    language: Optional[Literal["fr", "en"]] = None  # None = the language of the question


class EvidenceOut(BaseModel):
    item_id: str
    text: str
    quote: str                                # exact words of the CV: what the UI highlights


class HitOut(BaseModel):
    cv_id: str
    name: str = ""
    city: str = ""
    match: str                                # yes / partial / no
    why: str
    evidence: list[EvidenceOut]
    score: float


class SearchResponse(BaseModel):
    answer: str
    hits: list[HitOut]
    tokens: int
    warnings: list[str]


@router.post("", response_model=SearchResponse)
def search_endpoint(req: SearchRequest) -> SearchResponse:
    """Natural-language question over the CVs -> a reasoned answer + the matching candidates with highlighted passages."""
    question = strip_invisible(req.question).strip()
    lang = req.language or detect_language(question)
    q_signals = detect_injection_signals(question)
    if q_signals:
        return SearchResponse(answer=direct_refusal("search", lang), hits=[], tokens=0,
                              warnings=[format_warning("question", q_signals)])
    try:
        with session() as s:
            chunks = search_chunks(s, question, k=CHUNKS, cv_ids=req.cv_ids)
            info = profiles_info(s, sorted({c["cv_id"] for c in chunks}))
    except DBNotConfigured as e:
        raise HTTPException(503, str(e))
    with llm_errors():
        result = answer_question(question, chunks, lang)
    hits = [HitOut(**asdict(h), name=info.get(h.cv_id, {}).get("name", ""), city=info.get(h.cv_id, {}).get("city", ""))
            for h in result.hits]
    return SearchResponse(answer=result.answer, hits=hits, tokens=result.tokens, warnings=result.warnings)
