from datetime import datetime
from uuid import UUID

from pydantic import ConfigDict
from sqlmodel import Field, SQLModel

from app.models.application import ApplicationStatus
from app.models.screening import Recommendation
from app.schemas.candidate import CandidateRead, DocumentRead


class ApplicationCreate(SQLModel):
    job_profile_id: UUID


class ApplicationRead(SQLModel):
    id: UUID
    candidate_id: UUID
    job_profile_id: UUID
    status: ApplicationStatus
    created_at: datetime
    updated_at: datetime


class ApplicationDetail(ApplicationRead):
    candidate_name: str
    candidate_email: str
    candidate: CandidateRead
    documents: list[DocumentRead]


class HistoryRead(SQLModel):
    old_status: ApplicationStatus | None
    new_status: ApplicationStatus
    changed_by: UUID
    changed_at: datetime
    comment: str | None


class Criterion(SQLModel):
    name: str = Field(min_length=1, max_length=100)
    score: int = Field(ge=0, le=5)
    comment: str | None = Field(default=None, max_length=500)


class ReviewCreate(SQLModel):
    criteria: list[Criterion] = Field(min_length=1, max_length=20)
    recommendation: Recommendation
    notes: str | None = Field(default=None, max_length=2000)


class ReviewRead(ReviewCreate):
    id: UUID
    application_id: UUID
    recruiter_id: UUID
    score: float
    reviewed_at: datetime


class ShortlistRequest(SQLModel):
    comment: str | None = Field(default=None, max_length=2000)


class RejectRequest(SQLModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(min_length=3, max_length=2000)
