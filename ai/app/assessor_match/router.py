"""HTTP endpoints for assessor suggestions and profiles. Only the backend calls them (X-AI-Key)."""
from fastapi import APIRouter, Depends, HTTPException, Response

from app.api_common import check_key
from app.calendar_rules import overlaps
from app.db import DBNotConfigured, session

from . import store
from .schema import (
    ProfileIn,
    ProfileOut,
    SuggestRequest,
    SuggestResponse,
    UnavailabilityCheck,
    UnavailabilityConflict,
    UnavailabilityResult,
)
from .service import suggest

router = APIRouter(prefix="/v1/assessors", tags=["assessors"], dependencies=[Depends(check_key)])


def _out(row) -> ProfileOut:
    return ProfileOut(assessor_id=row.assessor_id, skills=row.skills or [], description=row.description or "",
                      languages=row.languages or [], unavailable=row.unavailable or [],
                      updated_by=row.updated_by or "", updated_at=row.updated_at)


@router.post("/suggest", response_model=SuggestResponse)
def suggest_endpoint(req: SuggestRequest) -> SuggestResponse:
    """Ranked "panel + slot" options for one candidate. Pure code + local embeddings: no LLM, no tokens."""
    try:
        with session() as s:
            profiles = store.load_profiles(s, [a.id for a in req.assessors])
    except DBNotConfigured as e:
        raise HTTPException(503, str(e))
    return suggest(req, profiles)


@router.post("/unavailability-check", response_model=UnavailabilityResult)
def unavailability_check(req: UnavailabilityCheck) -> UnavailabilityResult:
    """Declared unavailability overlapping a slot: the backend calls it when the evaluator confirms."""
    try:
        with session() as s:
            profiles = {i: store.get_profile(s, i) for i in req.assessor_ids}
            conflicts = [
                UnavailabilityConflict(assessor_id=i, start=u0, end=u1, reason=reason)
                for i, row in profiles.items() if row is not None
                for u0, u1, reason in store.parse_unavailable(row.unavailable)
                if overlaps(req.starts_at, req.ends_at, u0, u1)
            ]
    except DBNotConfigured as e:
        raise HTTPException(503, str(e))
    return UnavailabilityResult(conflicts=conflicts)


@router.get("/{assessor_id}/profile", response_model=ProfileOut)
def read_profile(assessor_id: str) -> ProfileOut:
    try:
        with session() as s:
            row = store.get_profile(s, assessor_id)
            if row is None:
                raise HTTPException(404, "no profile for this assessor yet")
            return _out(row)
    except DBNotConfigured as e:
        raise HTTPException(503, str(e))


@router.put("/{assessor_id}/profile", response_model=ProfileOut)
def write_profile(assessor_id: str, data: ProfileIn) -> ProfileOut:
    """Create or replace the profile; its skills, languages and description are embedded locally."""
    try:
        with session() as s:
            row = store.save_profile(s, assessor_id, data.skills, data.description, data.languages,
                                     [u.model_dump(mode="json") for u in data.unavailable], data.updated_by)
            s.commit()
            s.refresh(row)
            return _out(row)
    except DBNotConfigured as e:
        raise HTTPException(503, str(e))


@router.delete("/{assessor_id}/profile", status_code=204)
def remove_profile(assessor_id: str) -> Response:
    try:
        with session() as s:
            store.delete_profile(s, assessor_id)
            s.commit()
    except DBNotConfigured as e:
        raise HTTPException(503, str(e))
    return Response(status_code=204)
