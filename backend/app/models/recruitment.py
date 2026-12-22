import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from sqlalchemy import CheckConstraint, Column, DateTime, Enum as SAEnum, Index, Text, func, text
from sqlmodel import Field, SQLModel

from app.models.base import enum_field, jsonb_field, optional_datetime_field
from app.models.enums import RequestReason
from app.models.user import utcnow


class RecruitmentRequestStatus(str, Enum):
    DRAFT = "draft"  # being written with the AI request assistant; only the manager sees it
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
            "status::text IN ('DRAFT', 'PENDING') OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_recruitment_requests_reviewed",
        ),
        CheckConstraint(
            "status NOT IN ('REJECTED', 'NEEDS_CLARIFICATION') OR hr_comment IS NOT NULL",
            name="ck_recruitment_requests_comment_required",
        ),
        CheckConstraint(
            "jsonb_typeof(required_skills) = 'array' "
            "AND (status::text = 'DRAFT' OR jsonb_array_length(required_skills) > 0)",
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
        Index("ix_recruitment_requests_requested_by_created", "requested_by", text("created_at DESC")),
        CheckConstraint(
            "assistant IS NULL OR jsonb_typeof(assistant) = 'object'",
            name="ck_recruitment_requests_assistant",
        ),
        # A DRAFT fills these on submit; every other status needs them.
        CheckConstraint(
            "status::text = 'DRAFT' OR (description IS NOT NULL AND reason IS NOT NULL AND "
            "responsibilities IS NOT NULL AND department IS NOT NULL AND number_of_positions IS NOT NULL)",
            name="ck_recruitment_requests_complete",
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    title: str = Field(max_length=200, nullable=False)
    description: str | None = Field(default=None, max_length=5000, nullable=True)
    reason: RequestReason | None = enum_field(RequestReason, "requestreason", nullable=True)
    responsibilities: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    # [{"name": "SQL", "essential": true}] - essential=false: can be learned after hiring
    required_skills: list[dict[str, Any]] = jsonb_field(default_factory=list)
    # Structured request in the AI service's JobRequest format (requirements with
    # level/reason, positions per city, deadline). Required to draft a posting.
    job_request: dict[str, Any] | None = jsonb_field(nullable=True)
    # Chat with the AI request assistant: {"history", "missing", "ready", "quick_replies"}.
    assistant: dict[str, Any] | None = jsonb_field(nullable=True)
    # Manager's instructions to the evaluators: hidden from the recruiter, HR and the candidate.
    evaluation_conditions: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    department: str | None = Field(default=None, max_length=100, nullable=True)
    number_of_positions: int | None = Field(default=None, gt=0, nullable=True)

    # indexed by ix_recruitment_requests_requested_by_created (a manager's requests, newest first)
    requested_by: uuid.UUID = Field(foreign_key="users.id", nullable=False)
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
