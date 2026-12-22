"""Applications, their status history and screening reviews (spec steps 5-6, 8-9)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, Column, ForeignKeyConstraint, Index, SmallInteger, Text, UniqueConstraint, text
from sqlmodel import Field, SQLModel

from app.models.base import created_at_field, enum_field, jsonb_field, optional_datetime_field, pg_enum, updated_at_field, uuid_pk
from app.models.enums import ApplicationStatus, HiringDecision, ScreeningResult


class Application(SQLModel, table=True):
    """One candidate's application to one posting.

    ``status`` is the current status; every change is also written to
    ``application_status_history`` by the single service function that changes
    it. The final decision needs the manager's position (``manager_decision``)
    and is recorded by the HR Director (``decided_by``) - spec step 9.
    """

    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("job_posting_id", "candidate_id"),
        UniqueConstraint("id", "candidate_id"),
        # The CV must belong to the applicant.
        ForeignKeyConstraint(
            ["cv_document_id", "candidate_id"],
            ["candidate_documents.id", "candidate_documents.candidate_id"],
            name="fk_applications_cv_owned",
        ),
        CheckConstraint("(decided_by IS NULL) = (decided_at IS NULL)", name="ck_applications_decision_pair"),
        CheckConstraint("ai_screening IS NULL OR jsonb_typeof(ai_screening) = 'object'",
                        name="ck_applications_ai_screening"),
        CheckConstraint("interview_proposals IS NULL OR jsonb_typeof(interview_proposals) = 'object'",
                        name="ck_applications_interview_proposals"),
        CheckConstraint(
            "(manager_decision IS NULL) = (manager_decision_by IS NULL) "
            "AND (manager_decision_by IS NULL) = (manager_decision_at IS NULL)",
            name="ck_applications_manager_pair",
        ),
        CheckConstraint(
            "status NOT IN ('PENDING_DECISION', 'ACCEPTED') OR recruiter_summary IS NOT NULL",
            name="ck_applications_summary_before_hr",
        ),
        CheckConstraint(
            "decided_by IS NULL OR manager_decision IS NOT NULL",
            name="ck_applications_final_needs_manager",
        ),
        CheckConstraint(
            "status <> 'ACCEPTED' OR (decided_by IS NOT NULL AND manager_decision = 'SELECT')",
            name="ck_applications_accepted_agreed",
        ),
        CheckConstraint(
            "NOT (status = 'REJECTED' AND decided_by IS NOT NULL) OR manager_decision = 'REJECT'",
            name="ck_applications_final_reject_agreed",
        ),
        Index("ix_applications_candidate_submitted", "candidate_id", text("submitted_at DESC")),
        Index("ix_applications_posting_status", "job_posting_id", "status"),
    )

    id: uuid.UUID = uuid_pk()
    job_posting_id: uuid.UUID = Field(foreign_key="job_postings.id", nullable=False)
    candidate_id: uuid.UUID = Field(foreign_key="candidate_profiles.id", nullable=False)
    cv_document_id: uuid.UUID = Field(nullable=False, index=True)
    status: ApplicationStatus = enum_field(ApplicationStatus, "applicationstatus", default=ApplicationStatus.SUBMITTED)
    submitted_at: datetime = created_at_field()
    # The recruiter sent the shortlisted candidate to the internal evaluator, who only sees it from then on.
    sent_to_evaluator_at: datetime | None = optional_datetime_field()
    recruiter_summary: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    manager_decision: HiringDecision | None = enum_field(HiringDecision, "hiringdecision", nullable=True)
    manager_decision_by: uuid.UUID | None = Field(default=None, foreign_key="users.id", nullable=True)
    manager_decision_at: datetime | None = optional_datetime_field()
    manager_comment: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    decided_by: uuid.UUID | None = Field(default=None, foreign_key="users.id", nullable=True)
    decided_at: datetime | None = optional_datetime_field()
    decision_comment: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    # AI suggestions only (never a decision): {"cv": CV indexing state, "screening": last AI screening}.
    ai_screening: dict[str, Any] | None = jsonb_field(nullable=True)
    # AI "panel + time slot" suggestions for the interview (step 7); the internal evaluator confirms one.
    # {"status", "generated_at", "interview_type", "reschedule_of", "options": [...], "ranking", "uncovered",
    #  "warnings", "error"}
    interview_proposals: dict[str, Any] | None = jsonb_field(nullable=True)
    updated_at: datetime = updated_at_field()


class ApplicationStatusHistory(SQLModel, table=True):
    """Append-only log of every application status change."""

    __tablename__ = "application_status_history"
    __table_args__ = (
        CheckConstraint(
            "from_status IS DISTINCT FROM to_status",
            name="ck_application_status_history_changed",
        ),
        CheckConstraint(
            "from_status IS NOT NULL OR to_status = 'SUBMITTED'",
            name="ck_application_status_history_initial",
        ),
        Index("ix_application_status_history_application_changed", "application_id", "changed_at"),
    )

    id: uuid.UUID = uuid_pk()
    application_id: uuid.UUID = Field(foreign_key="applications.id", nullable=False)
    from_status: ApplicationStatus | None = Field(
        default=None, sa_column=Column(pg_enum(ApplicationStatus, "applicationstatus"), nullable=True)
    )
    to_status: ApplicationStatus = Field(sa_column=Column(pg_enum(ApplicationStatus, "applicationstatus"), nullable=False))
    # NULL = automatic system change (e.g. posting cancelled)
    changed_by: uuid.UUID | None = Field(default=None, foreign_key="users.id", nullable=True)
    comment: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    changed_at: datetime = created_at_field()


class ScreeningReview(SQLModel, table=True):
    """Append-only screening of an application. Only a recruiter's review
    changes the status; a manager's review is advisory (spec step 6)."""

    __tablename__ = "screening_reviews"
    __table_args__ = (
        CheckConstraint("score IS NULL OR score BETWEEN 0 AND 100", name="ck_screening_reviews_score_range"),
        CheckConstraint(
            "result = 'SHORTLIST' OR (comments IS NOT NULL AND btrim(comments) <> '')",
            name="ck_screening_reviews_reason_required",
        ),
        Index("ix_screening_reviews_application_created", "application_id", text("created_at DESC")),
    )

    id: uuid.UUID = uuid_pk()
    application_id: uuid.UUID = Field(foreign_key="applications.id", nullable=False)
    reviewer_id: uuid.UUID = Field(foreign_key="users.id", nullable=False, index=True)
    result: ScreeningResult = enum_field(ScreeningResult, "screeningresult")
    score: int | None = Field(default=None, sa_column=Column(SmallInteger, nullable=True))
    comments: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    created_at: datetime = created_at_field()
