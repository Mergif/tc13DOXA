"""Job profile, recruitment strategy and job posting (spec steps 3-4)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKeyConstraint, Index, SmallInteger, Text, UniqueConstraint, text
from sqlmodel import Field, SQLModel

from app.models.base import (
    created_at_field,
    enum_field,
    jsonb_field,
    optional_datetime_field,
    updated_at_field,
    uuid_pk,
)
from app.models.enums import EducationLevel, JobPostingStatus, JobProfileStatus, RecruitmentStrategyStatus

_OPEN_STATUSES = "('DRAFT', 'SUBMITTED', 'CHANGES_REQUESTED')"


class JobProfile(SQLModel, table=True):
    """Drafted by the recruiter from an approved request, validated by the HR
    Director. Frozen once validated (a change = a new version), except the
    manager's evaluation rubric."""

    __tablename__ = "job_profiles"
    __table_args__ = (
        UniqueConstraint("recruitment_request_id", "version"),
        CheckConstraint("version >= 1", name="ck_job_profiles_version"),
        CheckConstraint("min_years_experience BETWEEN 0 AND 50", name="ck_job_profiles_experience"),
        CheckConstraint(
            "jsonb_typeof(required_skills) = 'array' AND jsonb_array_length(required_skills) > 0",
            name="ck_job_profiles_skills",
        ),
        CheckConstraint(
            "status <> 'VALIDATED' OR (validated_by IS NOT NULL AND validated_at IS NOT NULL)",
            name="ck_job_profiles_validated",
        ),
        CheckConstraint(
            "status <> 'CHANGES_REQUESTED' OR review_comment IS NOT NULL",
            name="ck_job_profiles_changes_comment",
        ),
        CheckConstraint(
            "(evaluation_rubric IS NULL) = (rubric_prepared_by IS NULL) "
            "AND (rubric_prepared_by IS NULL) = (rubric_prepared_at IS NULL)",
            name="ck_job_profiles_rubric_author",
        ),
        CheckConstraint(
            "evaluation_rubric IS NULL OR "
            "(jsonb_typeof(evaluation_rubric) = 'array' AND jsonb_array_length(evaluation_rubric) > 0)",
            name="ck_job_profiles_rubric_array",
        ),
        Index(
            "ux_job_profiles_one_validated",
            "recruitment_request_id",
            unique=True,
            postgresql_where=text("status = 'VALIDATED'"),
        ),
        Index(
            "ux_job_profiles_one_open",
            "recruitment_request_id",
            unique=True,
            postgresql_where=text(f"status IN {_OPEN_STATUSES}"),
        ),
    )

    id: uuid.UUID = uuid_pk()
    recruitment_request_id: uuid.UUID = Field(foreign_key="recruitment_requests.id", nullable=False)
    version: int = Field(default=1, sa_column=Column(SmallInteger, nullable=False, server_default="1"))
    title: str = Field(max_length=200, nullable=False)
    description: str = Field(sa_column=Column(Text, nullable=False))
    # [{"name": "SQL", "level": "advanced", "mandatory": true}]
    required_skills: list[dict[str, Any]] = jsonb_field(default_factory=list)
    min_years_experience: int = Field(default=0, sa_column=Column(SmallInteger, nullable=False, server_default="0"))
    required_education_level: EducationLevel = enum_field(EducationLevel, "educationlevel")
    status: JobProfileStatus = enum_field(JobProfileStatus, "jobprofilestatus", default=JobProfileStatus.DRAFT, index=True)
    created_by: uuid.UUID = Field(foreign_key="users.id", nullable=False)
    submitted_at: datetime | None = optional_datetime_field()
    validated_by: uuid.UUID | None = Field(default=None, foreign_key="users.id", nullable=True)
    validated_at: datetime | None = optional_datetime_field()
    review_comment: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    # Prepared by the manager: [{"criterion": "SQL", "description": "...", "weight": 30}]
    evaluation_rubric: list[dict[str, Any]] | None = jsonb_field(nullable=True)
    rubric_prepared_by: uuid.UUID | None = Field(default=None, foreign_key="users.id", nullable=True)
    rubric_prepared_at: datetime | None = optional_datetime_field()
    created_at: datetime = created_at_field()
    updated_at: datetime = updated_at_field()


class RecruitmentStrategy(SQLModel, table=True):
    """Sourcing plan for a validated job profile, approved by the HR Director."""

    __tablename__ = "recruitment_strategies"
    __table_args__ = (
        UniqueConstraint("job_profile_id", "version"),
        UniqueConstraint("id", "job_profile_id"),
        CheckConstraint("version >= 1", name="ck_recruitment_strategies_version"),
        CheckConstraint(
            "jsonb_typeof(sourcing_channels) = 'array' AND jsonb_array_length(sourcing_channels) > 0",
            name="ck_recruitment_strategies_channels",
        ),
        CheckConstraint(
            "jsonb_typeof(search_criteria) = 'object'",
            name="ck_recruitment_strategies_criteria",
        ),
        CheckConstraint(
            "status <> 'APPROVED' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_recruitment_strategies_approved",
        ),
        CheckConstraint(
            "status <> 'CHANGES_REQUESTED' OR review_comment IS NOT NULL",
            name="ck_recruitment_strategies_changes_comment",
        ),
        Index(
            "ux_recruitment_strategies_one_approved",
            "job_profile_id",
            unique=True,
            postgresql_where=text("status = 'APPROVED'"),
        ),
        Index(
            "ux_recruitment_strategies_one_open",
            "job_profile_id",
            unique=True,
            postgresql_where=text(f"status IN {_OPEN_STATUSES}"),
        ),
    )

    id: uuid.UUID = uuid_pk()
    job_profile_id: uuid.UUID = Field(foreign_key="job_profiles.id", nullable=False)
    version: int = Field(default=1, sa_column=Column(SmallInteger, nullable=False, server_default="1"))
    # [{"channel": "INTERNAL" | "JOB_BOARD" | "PROFESSIONAL_NETWORK" | "RECRUITMENT_AGENCY", "details": "..."}]
    sourcing_channels: list[dict[str, Any]] = jsonb_field(default_factory=list)
    search_criteria: dict[str, Any] = jsonb_field(server_default="{}", default_factory=dict)
    notes: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    status: RecruitmentStrategyStatus = enum_field(
        RecruitmentStrategyStatus, "recruitmentstrategystatus", default=RecruitmentStrategyStatus.DRAFT
    )
    created_by: uuid.UUID = Field(foreign_key="users.id", nullable=False)
    submitted_at: datetime | None = optional_datetime_field()
    reviewed_by: uuid.UUID | None = Field(default=None, foreign_key="users.id", nullable=True)
    reviewed_at: datetime | None = optional_datetime_field()
    review_comment: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    created_at: datetime = created_at_field()
    updated_at: datetime = updated_at_field()


class JobPosting(SQLModel, table=True):
    """The ad candidates see and apply to, pinned to one profile version and
    one strategy of that same profile."""

    __tablename__ = "job_postings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["recruitment_strategy_id", "job_profile_id"],
            ["recruitment_strategies.id", "recruitment_strategies.job_profile_id"],
            name="fk_job_postings_strategy_profile",
        ),
        CheckConstraint(
            "status NOT IN ('PUBLISHED', 'CLOSED') OR (published_at IS NOT NULL AND published_by IS NOT NULL)",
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
        Index("ix_job_postings_status_deadline", "status", "application_deadline"),
    )

    id: uuid.UUID = uuid_pk()
    job_profile_id: uuid.UUID = Field(foreign_key="job_profiles.id", nullable=False, index=True)
    recruitment_strategy_id: uuid.UUID = Field(nullable=False, index=True)
    title: str = Field(max_length=200, nullable=False)
    public_description: str = Field(sa_column=Column(Text, nullable=False))
    # Values of DocumentType (member names), always including "CV".
    required_document_types: list[str] = jsonb_field(server_default='["CV"]', default_factory=lambda: ["CV"])
    status: JobPostingStatus = enum_field(JobPostingStatus, "jobpostingstatus", default=JobPostingStatus.DRAFT)
    application_deadline: datetime = Field(sa_type=DateTime(timezone=True), nullable=False)
    published_at: datetime | None = optional_datetime_field()
    published_by: uuid.UUID | None = Field(default=None, foreign_key="users.id", nullable=True)
    closed_at: datetime | None = optional_datetime_field()
    created_by: uuid.UUID = Field(foreign_key="users.id", nullable=False)
    created_at: datetime = created_at_field()
    updated_at: datetime = updated_at_field()
