"""Applications, screening, summary and final decision (spec steps 5-6, 8-9)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import ApplicationStatus, DocumentType, HiringDecision, ScreeningResult
from app.schemas.candidate import CandidateStaffRead, DocumentRead


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_posting_id: UUID
    cv_document_id: UUID | None = None  # default: the candidate's latest CV


class ApplicationRead(BaseModel):
    """What the candidate sees."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_posting_id: UUID
    candidate_id: UUID
    cv_document_id: UUID
    status: ApplicationStatus
    submitted_at: datetime
    updated_at: datetime


class ApplicationListed(ApplicationRead):
    """What the candidate sees in their list (with the job title)."""

    job_title: str | None = None
    information_request: str | None = None  # what the recruiter asks, while the status is needs_information


class ApplicationStaffRead(ApplicationRead):
    recruiter_summary: str | None
    ai_screening: dict | None = None  # AI suggestions only (never shown to the candidate)
    manager_decision: HiringDecision | None
    manager_decision_by: UUID | None
    manager_decision_at: datetime | None
    manager_comment: str | None
    decided_by: UUID | None
    decided_at: datetime | None
    decision_comment: str | None


class ApplicationStaffListed(ApplicationStaffRead):
    """Staff list row: enough to show the row without one request per application."""

    job_title: str | None = None
    candidate_name: str | None = None
    candidate_email: str | None = None


class ApplicationDetail(ApplicationStaffRead):
    candidate: CandidateStaffRead
    documents: list[DocumentRead]
    missing_documents: list[DocumentType]


class HistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_status: ApplicationStatus | None
    to_status: ApplicationStatus
    changed_by: UUID | None
    changed_at: datetime
    comment: str | None


class ReviewCreate(BaseModel):
    """A screening note. The recruiter's decision is a separate call (shortlist / reject / request-information)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    result: ScreeningResult
    score: int | None = Field(default=None, ge=0, le=100)
    comments: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def rules(self):
        if self.result != ScreeningResult.NEEDS_INFORMATION and self.score is None:
            raise ValueError("score is required (0-100)")
        if self.result != ScreeningResult.SHORTLIST and not self.comments:
            raise ValueError("comments are required to explain this result")
        return self


class ReviewRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    application_id: UUID
    reviewer_id: UUID
    result: ScreeningResult
    score: int | None
    comments: str | None
    created_at: datetime


class CommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    comment: str | None = Field(default=None, max_length=2000)


class ReasonCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(min_length=3, max_length=2000)


class ForwardCreate(BaseModel):
    """Step 8: the recruiter's summary of reports, tests and evaluations."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: str = Field(min_length=10, max_length=10000)


class DecisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: HiringDecision
    comment: str | None = Field(default=None, max_length=4000)
