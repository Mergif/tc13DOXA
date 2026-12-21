from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import select

from app.core.dependencies import SessionDep, require_roles
from app.models.condidate import Candidate
from app.models.user import User, UserRole
from app.schemas.candidate import CandidateCreate, CandidateRead, CandidateUpdate

# Après app = FastAPI(...)
router = APIRouter(prefix="/candidates", tags=["candidates"])

CandidateUser = Annotated[
    User,
    Depends(require_roles(UserRole.CANDIDATE)),
]


def get_profile(session: SessionDep, user_id) -> Candidate:
    candidate = session.exec(
        select(Candidate).where(Candidate.user_id == user_id)
    ).first()
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate profile not found")
    return candidate


@router.post("/me", response_model=CandidateRead, status_code=status.HTTP_201_CREATED)
def create_profile(
    data: CandidateCreate,
    session: SessionDep,
    user: CandidateUser,
) -> Candidate:
    existing = session.exec(
        select(Candidate).where(Candidate.user_id == user.id)
    ).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Candidate profile already exists")

    candidate = Candidate(user_id=user.id, **data.model_dump(exclude_unset=True))
    session.add(candidate)
    session.commit()
    session.refresh(candidate)
    return candidate


@router.get("/me", response_model=CandidateRead)
def read_profile(
    session: SessionDep,
    user: CandidateUser,
) -> Candidate:
    return get_profile(session, user.id)


@router.patch("/me", response_model=CandidateRead)
def update_profile(
    data: CandidateUpdate,
    session: SessionDep,
    user: CandidateUser,
) -> Candidate:
    candidate = get_profile(session, user.id)

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(candidate, field, value)

    session.add(candidate)
    session.commit()
    session.refresh(candidate)
    return candidate