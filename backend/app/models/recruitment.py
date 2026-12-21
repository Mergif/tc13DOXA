import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from sqlalchemy import CheckConstraint, Column, DateTime, Enum as SAEnum, Text, func
from sqlmodel import Field, SQLModel

from app.models.base import enum_field, jsonb_field, optional_datetime_field
from app.models.enums import RequestReason
from app.models.user import utcnow


class RecruitmentRequestStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_CLARIFICATION = "needs_clarification"


class RecruitmentRequest(SQLModel, table=True):
    """Spec step 1-2: the manager states the need, the HR Director decides."""

    __tablename__ = "recruitment_requests"
    __table_args__ = (
        CheckConstraint("number_of_positions > 0", name="check_positive_number_of_positions"),
        CheckConstraint(
            "status = 'PENDING' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_recruitment_requests_reviewed",
        ),
        CheckConstraint(
            "status NOT IN ('REJECTED', 'NEEDS_CLARIFICATION') OR hr_comment IS NOT NULL",
            name="ck_recruitment_requests_comment_required",
        ),
        CheckConstraint(
            "jsonb_typeof(required_skills) = 'array' AND jsonb_array_length(required_skills) > 0",
            name="ck_recruitment_requests_skills",
        ),
        CheckConstraint(
            "char_length(responsibilities) <= 5000",
            name="ck_recruitment_requests_responsibilities_len",
        ),
        CheckConstraint(
            "job_request IS NULL OR jsonb_typeof(job_request) = 'object'",
            name="ck_recruitment_requests_job_request",
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    title: str = Field(max_length=200, nullable=False)
    description: str = Field(max_length=5000, nullable=False)
    reason: RequestReason = enum_field(RequestReason, "requestreason")
    responsibilities: str = Field(sa_column=Column(Text, nullable=False))
    # [{"name": "SQL", "essential": true}] - essential=false: can be learned after hiring
    required_skills: list[dict[str, Any]] = jsonb_field(default_factory=list)
    # Structured request in the AI service's JobRequest format (requirements with
    # level/reason, positions per city, deadline). Required to draft a posting.
    job_request: dict[str, Any] | None = jsonb_field(nullable=True)
    department: str = Field(max_length=100, nullable=False)
    number_of_positions: int = Field(gt=0, nullable=False)

    requested_by: uuid.UUID = Field(foreign_key="users.id", nullable=False, index=True)
    status: RecruitmentRequestStatus = Field(
        default=RecruitmentRequestStatus.PENDING,
        sa_column=Column(
            SAEnum(RecruitmentRequestStatus, name="recruitmentrequeststatus"),
            nullable=False,
            index=True,
        ),
    )
    hr_comment: str | None = Field(default=None, max_length=4000)
    reviewed_by: uuid.UUID | None = Field(
        default=None,
        foreign_key="users.id",
        nullable=True,
    )
    reviewed_at: datetime | None = optional_datetime_field()
    created_at: datetime = Field(
        default_factory=utcnow,
        sa_type=DateTime(timezone=True),
        sa_column_kwargs={"server_default": func.now()},
        nullable=False,
    )
    updated_at: datetime = Field(
        default_factory=utcnow,
        sa_type=DateTime(timezone=True),
        sa_column_kwargs={"server_default": func.now(), "onupdate": utcnow},
        nullable=False,
    )
