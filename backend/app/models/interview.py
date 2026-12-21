"""Interviews, tests and role-play sessions (spec step 7)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, Column, DateTime, SmallInteger, Text, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models.base import created_at_field, enum_field, jsonb_field, updated_at_field, uuid_pk
from app.models.enums import InterviewMode, InterviewStatus, InterviewType


class Interview(SQLModel, table=True):
    """Scheduled by the internal evaluator. Evaluators are assigned through
    their ``evaluations`` rows."""

    __tablename__ = "interviews"
    __table_args__ = (
        UniqueConstraint("application_id", "round_number"),
        CheckConstraint("round_number >= 1", name="ck_interviews_round"),
        CheckConstraint("scheduled_end > scheduled_start", name="ck_interviews_time_order"),
        CheckConstraint(
            "interview_mode <> 'IN_PERSON' OR location IS NOT NULL",
            name="ck_interviews_in_person_location",
        ),
        CheckConstraint(
            "interview_mode <> 'VIDEO' OR meeting_link ~* '^https://'",
            name="ck_interviews_video_link",
        ),
        CheckConstraint(
            "status <> 'CANCELLED' OR cancellation_reason IS NOT NULL",
            name="ck_interviews_cancel_reason",
        ),
        CheckConstraint("jsonb_typeof(skills_to_assess) = 'array'", name="ck_interviews_skills_array"),
    )

    id: uuid.UUID = uuid_pk()
    application_id: uuid.UUID = Field(foreign_key="applications.id", nullable=False, index=True)
    round_number: int = Field(default=1, sa_column=Column(SmallInteger, nullable=False, server_default="1"))
    interview_type: InterviewType = enum_field(InterviewType, "interviewtype")
    # Rubric criteria covered by this session
    skills_to_assess: list[str] = jsonb_field(server_default="[]", default_factory=list)
    interview_mode: InterviewMode = enum_field(InterviewMode, "interviewmode")
    scheduled_start: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False, index=True))
    scheduled_end: datetime = Field(sa_type=DateTime(timezone=True), nullable=False)
    location: str | None = Field(default=None, max_length=255)
    meeting_link: str | None = Field(default=None, max_length=500)
    status: InterviewStatus = enum_field(InterviewStatus, "interviewstatus", default=InterviewStatus.SCHEDULED, index=True)
    candidate_instructions: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    cancellation_reason: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    scheduled_by: uuid.UUID = Field(foreign_key="users.id", nullable=False)
    created_at: datetime = created_at_field()
    updated_at: datetime = updated_at_field()
