"""HTTP endpoints for CV ingestion. The BACKEND calls them when a candidate's CV enters (or leaves) the pool.

POST   /v1/cvs/profile    PDF -> structured profile, SAVED in the `ai` schema (profile + embedded chunks),
                          so screening and search see it right away. Re-sending the same cv_id replaces it.
DELETE /v1/cvs/{cv_id}    removes a CV from the index (the candidate deleted it, or withdrew consent).
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Response, UploadFile

from app.api_common import check_key, llm_errors
from app.db import DBNotConfigured, database_configured

from . import store
from .schema import CVRecord
from .service import EmptyCV, build_record

router = APIRouter(prefix="/v1/cvs", tags=["cvs"], dependencies=[Depends(check_key)])

MAX_BYTES = 10 * 1024 * 1024
CV_ID = dict(min_length=1, max_length=64)  # = ai.cv_profile.cv_id (String(64)); the backend sends a UUID


class ProfileResponse(CVRecord):
    indexed_chunks: int  # searchable pieces saved for this CV (0 = nothing searchable was found in it)


def _require_db() -> None:
    if not database_configured():
        raise HTTPException(503, "DATABASE_URL is not set: CV profiles cannot be saved")


@router.post("/profile", response_model=ProfileResponse)
def profile_endpoint(
    file: UploadFile = File(...),
    cv_id: str = Form(..., **CV_ID),
    as_of: Optional[date] = Form(None),  # date the CV was received ("present" in the CV means that date); default today
) -> ProfileResponse:
    """PDF -> structured profile (name and contact never reach the LLM; every item is checked against the CV),
    then saved with its embedded chunks. Plain `def`: FastAPI runs it in a thread, so a slow call does not block."""
    data = file.file.read(MAX_BYTES + 1)
    if not data.startswith(b"%PDF"):
        raise HTTPException(422, "the file is not a PDF")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "PDF larger than 10 MB")
    _require_db()  # before the LLM call: no tokens spent on a profile we could not keep
    try:
        with llm_errors():
            rec = build_record(cv_id, data, as_of)
    except EmptyCV as e:
        raise HTTPException(422, str(e))
    try:
        n = store.index_record(rec)
    except DBNotConfigured as e:
        raise HTTPException(503, str(e))
    return ProfileResponse(**rec.model_dump(), indexed_chunks=n)


@router.delete("/{cv_id}", status_code=204)
def delete_endpoint(cv_id: str = Path(..., **CV_ID)) -> Response:
    """Remove a CV from the index. Idempotent: 204 even if it was never indexed."""
    _require_db()
    try:
        store.unindex(cv_id)
    except DBNotConfigured as e:
        raise HTTPException(503, str(e))
    return Response(status_code=204)
