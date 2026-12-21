"""Job posting, its versions and its channel plans (spec steps 3-4).

    recruitment_request (APPROVED)
      └─ job_postings            one active posting per request; status workflow up to PUBLISHED
           ├─ job_posting_versions   every AI draft / AI regeneration / manual edit = a new row (never overwritten)
           │    └─ channel_plans     AI channel recommendations + captions for one APPROVED version
           ├─ current_version_id ──> the version shown and submitted
           └─ channel_plan_id ─────> the plan submitted to HR (must belong to current_version_id)

The AI service writes the content; the backend only stores, versions and
validates it. Database triggers (migration b2d4f6a8c0e1) guard the workflow:
versions are immutable, AI captions cannot be changed, and status changes
follow the allowed path.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlmodel import Field, SQLModel

from app.models.base import created_at_field, enum_field, jsonb_field, optional_datetime_field, updated_at_field, uuid_pk
from app.models.enums import JobPostingStatus, PostingVersionSource, ReviewDecision

# Statuses in which the recruiter may still change the posting (new versions, plans, decisions).
EDITABLE_POSTING_STATUSES = (JobPostingStatus.DRAFT, JobPostingStatus.HR_REFUSED)
_SUBMITTED = "('PENDING_HR', 'HR_APPROVED', 'HR_REFUSED', 'PUBLISHED', 'CLOSED')"


class JobPosting(SQLModel, table=True):
    """Header of a posting: workflow status, current version, HR decision, publication."""

    __tablename__ = "job_postings"
    __table_args__ = (
        # current_version_id must be a version OF THIS posting.
        ForeignKeyConstraint(
            ["current_version_id", "id"],
            ["job_posting_versions.id", "job_posting_versions.posting_id"],
            name="fk_job_postings_current_version",
            use_alter=True,
        ),
        # channel_plan_id must be a plan OF THE CURRENT version.
        ForeignKeyConstraint(
            ["channel_plan_id", "current_version_id"],
            ["channel_plans.id", "channel_plans.posting_version_id"],
            name="fk_job_postings_channel_plan",
            use_alter=True,
        ),
        CheckConstraint(
            "channel_plan_id IS NULL OR current_version_id IS NOT NULL",
            name="ck_job_postings_plan_needs_version",
        ),
        CheckConstraint(
            f"status NOT IN {_SUBMITTED} OR "
            "(current_version_id IS NOT NULL AND channel_plan_id IS NOT NULL AND submitted_at IS NOT NULL)",
            name="ck_job_postings_submitted",
        ),
        CheckConstraint(
            "status NOT IN ('HR_APPROVED', 'HR_REFUSED', 'PUBLISHED', 'CLOSED') "
            "OR (hr_decided_by IS NOT NULL AND hr_decided_at IS NOT NULL)",
            name="ck_job_postings_hr_decided",
        ),
        CheckConstraint(
            "status <> 'HR_REFUSED' OR (hr_comment IS NOT NULL AND btrim(hr_comment) <> '')",
            name="ck_job_postings_hr_refusal_comment",
        ),
        CheckConstraint(
            "status NOT IN ('PUBLISHED', 'CLOSED') OR "
            "(published_at IS NOT NULL AND published_by IS NOT NULL AND application_deadline IS NOT NULL)",
            name="ck_job_postings_published",
        ),
        CheckConstraint(
            "status NOT IN ('CLOSED', 'CANCELLED') OR closed_at IS NOT NULL",
            name="ck_job_postings_closed",
        ),
        CheckConstraint(
            "published_at IS NULL OR application_deadline > published_at",
            name="ck_job_postings_deadline",
        ),
        CheckConstraint(
            "jsonb_typeof(required_document_types) = 'array' AND required_document_types ? 'CV'",
            name="ck_job_postings_required_docs",
        ),
        CheckConstraint(
            "(evaluation_rubric IS NULL) = (rubric_prepared_by IS NULL) "
            "AND (rubric_prepared_by IS NULL) = (rubric_prepared_at IS NULL)",
            name="ck_job_postings_rubric_author",
        ),
        CheckConstraint(
            "evaluation_rubric IS NULL OR "
            "(jsonb_typeof(evaluation_rubric) = 'array' AND jsonb_array_length(evaluation_rubric) > 0)",
            name="ck_job_postings_rubric_array",
        ),
        Index(
            "ux_job_postings_one_active",
            "recruitment_request_id",
            unique=True,
            postgresql_where=text("status NOT IN ('CLOSED', 'CANCELLED')"),
        ),
        # The partial index above only serves active postings: lookups by request (any status),
        # the manager's visibility join and FK checks when a draft request is deleted use this one.
        Index("ix_job_postings_recruitment_request_id", "recruitment_request_id"),
        Index("ix_job_postings_status_deadline", "status", "application_deadline"),
    )

    id: uuid.UUID = uuid_pk()
    recruitment_request_id: uuid.UUID = Field(foreign_key="recruitment_requests.id", nullable=False)
    status: JobPostingStatus = enum_field(JobPostingStatus, "jobpostingstatus", default=JobPostingStatus.DRAFT)
    current_version_id: uuid.UUID | None = Field(default=None, nullable=True)
    channel_plan_id: uuid.UUID | None = Field(default=None, nullable=True)
    submitted_at: datetime | None = optional_datetime_field()
    hr_comment: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    hr_decided_by: uuid.UUID | None = Field(default=None, foreign_key="users.id", nullable=True)
    hr_decided_at: datetime | None = optional_datetime_field()
    # Values of DocumentType (member names), always including "CV".
    required_document_types: list[str] = jsonb_field(server_default='["CV"]', default_factory=lambda: ["CV"])
    application_deadline: datetime | None = optional_datetime_field()
    published_at: datetime | None = optional_datetime_field()
    published_by: uuid.UUID | None = Field(default=None, foreign_key="users.id", nullable=True)
    closed_at: datetime | None = optional_datetime_field()
    # Prepared by the manager for the evaluators: [{"criterion": "SQL", "description": "...", "weight": 30}]
    evaluation_rubric: list[dict[str, Any]] | None = jsonb_field(nullable=True)
    rubric_prepared_by: uuid.UUID | None = Field(default=None, foreign_key="users.id", nullable=True)
    rubric_prepared_at: datetime | None = optional_datetime_field()
    created_by: uuid.UUID = Field(foreign_key="users.id", nullable=False)
    created_at: datetime = created_at_field()
    updated_at: datetime = updated_at_field()


class JobPostingVersion(SQLModel, table=True):
    """One immutable snapshot of the posting text. Only the recruiter's
    decision (decision, decision_comment, decided_by, decided_at) may change,
    and only once (PENDING -> APPROVED or REFUSED)."""

    __tablename__ = "job_posting_versions"
    __table_args__ = (
        UniqueConstraint("posting_id", "version_no"),
        UniqueConstraint("id", "posting_id"),
        # base_version_id must be a version of the same posting.
        ForeignKeyConstraint(
            ["base_version_id", "posting_id"],
            ["job_posting_versions.id", "job_posting_versions.posting_id"],
            name="fk_job_posting_versions_base_same_posting",
        ),
        CheckConstraint("version_no >= 1", name="ck_job_posting_versions_version_no"),
        CheckConstraint("btrim(title) <> ''", name="ck_job_posting_versions_title"),
        CheckConstraint("language IN ('fr', 'en')", name="ck_job_posting_versions_language"),
        CheckConstraint("jsonb_typeof(content) = 'object'", name="ck_job_posting_versions_content"),
        CheckConstraint("jsonb_typeof(terms) = 'object'", name="ck_job_posting_versions_terms"),
        CheckConstraint(
            "jsonb_typeof(missing) = 'array' AND ready = (jsonb_array_length(missing) = 0)",
            name="ck_job_posting_versions_ready_matches_missing",
        ),
        CheckConstraint("decision <> 'APPROVED' OR ready", name="ck_job_posting_versions_approve_only_ready"),
        CheckConstraint(
            "(decision = 'PENDING') = (decided_by IS NULL) AND (decided_by IS NULL) = (decided_at IS NULL)",
            name="ck_job_posting_versions_decided",
        ),
        CheckConstraint(
            "source <> 'AI_REGENERATE' OR "
            "(base_version_id IS NOT NULL AND instruction IS NOT NULL AND btrim(instruction) <> '')",
            name="ck_job_posting_versions_regenerate",
        ),
        CheckConstraint("tokens >= 0", name="ck_job_posting_versions_tokens"),
    )

    id: uuid.UUID = uuid_pk()
    posting_id: uuid.UUID = Field(foreign_key="job_postings.id", nullable=False)
    version_no: int = Field(sa_column=Column(SmallInteger, nullable=False))
    source: PostingVersionSource = enum_field(PostingVersionSource, "postingversionsource")
    base_version_id: uuid.UUID | None = Field(default=None, nullable=True)
    instruction: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    # The AI service's JobPosting object, stored as returned (or as edited by hand).
    content: dict[str, Any] = jsonb_field()
    title: str = Field(sa_column=Column(String(200), nullable=False))
    language: str = Field(sa_column=Column(String(2), nullable=False))
    # {"contract_type", "salary_range", "work_mode", "start_date"} given by the recruiter
    terms: dict[str, Any] = jsonb_field(server_default="{}", default_factory=dict)
    # What the AI's completeness check says is still missing; empty = ready.
    missing: list[str] = jsonb_field(server_default="[]", default_factory=list)
    ready: bool = Field(sa_column=Column(Boolean, nullable=False))
    decision: ReviewDecision = enum_field(ReviewDecision, "reviewdecision", default=ReviewDecision.PENDING)
    decision_comment: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    decided_by: uuid.UUID | None = Field(default=None, foreign_key="users.id", nullable=True)
    decided_at: datetime | None = optional_datetime_field()
    tokens: int = Field(default=0, sa_column=Column(Integer, nullable=False, server_default="0"))
    created_by: uuid.UUID = Field(foreign_key="users.id", nullable=False)
    created_at: datetime = created_at_field()


class ChannelPlan(SQLModel, table=True):
    """AI channel recommendations and captions for one approved version.

    ``channels`` is a JSON array, one object per catalog channel:
    {channel_id, name, type, fit, reason, recommended, ai_caption,   <- from the AI, never changed
     selected, final_caption,                                        <- recruiter, while PENDING
     published_at, external_url}                                     <- recorded after publication
    """

    __tablename__ = "channel_plans"
    __table_args__ = (
        UniqueConstraint("id", "posting_version_id"),
        CheckConstraint(
            "jsonb_typeof(channels) = 'array' AND jsonb_array_length(channels) > 0",
            name="ck_channel_plans_channels",
        ),
        CheckConstraint("jsonb_typeof(warnings) = 'array'", name="ck_channel_plans_warnings"),
        CheckConstraint(
            "decision <> 'APPROVED' OR channels @> '[{\"selected\": true}]'",
            name="ck_channel_plans_approved_has_selection",
        ),
        CheckConstraint(
            "(decision = 'PENDING') = (decided_by IS NULL) AND (decided_by IS NULL) = (decided_at IS NULL)",
            name="ck_channel_plans_decided",
        ),
        CheckConstraint("tokens >= 0", name="ck_channel_plans_tokens"),
    )

    id: uuid.UUID = uuid_pk()
    posting_version_id: uuid.UUID = Field(foreign_key="job_posting_versions.id", nullable=False, index=True)
    strategy_note: str = Field(default="", sa_column=Column(Text, nullable=False, server_default=""))
    warnings: list[str] = jsonb_field(server_default="[]", default_factory=list)
    channels: list[dict[str, Any]] = jsonb_field()
    decision: ReviewDecision = enum_field(ReviewDecision, "reviewdecision", default=ReviewDecision.PENDING)
    decision_comment: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    decided_by: uuid.UUID | None = Field(default=None, foreign_key="users.id", nullable=True)
    decided_at: datetime | None = optional_datetime_field()
    tokens: int = Field(default=0, sa_column=Column(Integer, nullable=False, server_default="0"))
    created_by: uuid.UUID = Field(foreign_key="users.id", nullable=False)
    created_at: datetime = created_at_field()
    updated_at: datetime = updated_at_field()
