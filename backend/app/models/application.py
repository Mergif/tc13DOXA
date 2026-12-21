from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models.user import utcnow


class ApplicationStatus(str, Enum):
    SUBMITTED = "submitted"
    UNDER_REVIEW = "under_review"
    SHORTLISTED = "shortlisted"
    INTERVIEWING = "interviewing"
    EVALUATION_PENDING = "evaluation_pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class Application(SQLModel, table=True):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("candidate_id", "job_profile_id"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    candidate_id: UUID = Field(foreign_key="candidates.id", index=True)
    job_profile_id: UUID = Field(foreign_key="job_profiles.id", index=True)
    status: ApplicationStatus = Field(default=ApplicationStatus.SUBMITTED, index=True)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(
        default_factory=utcnow,
        sa_type=DateTime(timezone=True),
        sa_column_kwargs={"onupdate": utcnow},
    )


class ApplicationStatusHistory(SQLModel, table=True):
    __tablename__ = "application_status_history"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    application_id: UUID = Field(foreign_key="applications.id", index=True)
    old_status: ApplicationStatus | None = None
    new_status: ApplicationStatus
    changed_by: UUID = Field(foreign_key="users.id")
    changed_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    comment: str | None = None
