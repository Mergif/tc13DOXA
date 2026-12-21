"""HTTP endpoint for CV ingestion. The BACKEND calls it when a candidate uploads a CV."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.api_common import check_key, llm_errors

from .schema import CVRecord
from .service import EmptyCV, build_record

router = APIRouter(prefix="/v1/cvs", tags=["cvs"], dependencies=[Depends(check_key)])

MAX_BYTES = 10 * 1024 * 1024


@router.post("/profile", response_model=CVRecord)
def profile_endpoint(file: UploadFile = File(...), cv_id: str = Form(...)) -> CVRecord:
    """PDF -> structured profile (name and contact never reach the LLM; every item is checked against the CV).
    Plain `def`: FastAPI runs it in a thread, so a slow LLM call does not block other requests."""
    data = file.file.read()
    if not data.startswith(b"%PDF"):
        raise HTTPException(422, "the file is not a PDF")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "PDF larger than 10 MB")
    try:
        with llm_errors():
            return build_record(cv_id, data)
    except EmptyCV as e:
        raise HTTPException(422, str(e))
