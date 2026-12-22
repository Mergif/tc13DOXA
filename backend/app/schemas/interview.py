"""Interviews, tests and role-plays (spec step 7)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import InterviewMode, InterviewStatus, InterviewType


def _check_range(starts_at: datetime, ends_at: datetime) -> None:
    if starts_at.tzinfo is None or ends_at.tzinfo is None:
        raise ValueError("Interview datetimes must include a timezone")
    if ends_at <= starts_at:
        raise ValueError("ends_at must be later than starts_at")


class InterviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    application_id: UUID
    interview_type: InterviewType = InterviewType.INTERVIEW
    interview_mode: InterviewMode
    starts_at: datetime
    ends_at: datetime
    evaluator_ids: list[UUID] = Field(min_length=1, max_length=10)
    location: str | None = Field(default=None, max_length=255)
    meeting_link: str | None = Field(default=None, max_length=500)
    skills_to_assess: list[str] | None = Field(default=None, max_length=30)  # default: the rubric criteria
    candidate_instructions: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def rules(self):
        _check_range(self.starts_at, self.ends_at)
        if len(set(self.evaluator_ids)) != len(self.evaluator_ids):
            raise ValueError("evaluator_ids must not contain duplicates")
        if self.interview_mode == InterviewMode.IN_PERSON and not self.location:
            raise ValueError("location is required for an in-person interview")
        if self.interview_mode == InterviewMode.VIDEO and not (self.meeting_link or "").lower().startswith("https://"):
            raise ValueError("a https:// meeting_link is required for a video interview")
        return self


class EvaluatorAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluator_ids: list[UUID] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def unique(self):
        if len(set(self.evaluator_ids)) != len(self.evaluator_ids):
            raise ValueError("evaluator_ids must not contain duplicates")
        return self


class UnavailableCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(min_length=3, max_length=1000)
    proposed_slot: str | None = Field(default=None, max_length=200)  # free text: when the evaluator is free


class RescheduleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    starts_at: datetime
    ends_at: datetime
    comment: str | None = Field(default=None, max_length=1000)
    evaluator_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=10)  # None = same evaluators

    @model_validator(mode="after")
    def rules(self):
        _check_range(self.starts_at, self.ends_at)
        if self.evaluator_ids is not None and len(set(self.evaluator_ids)) != len(self.evaluator_ids):
            raise ValueError("evaluator_ids must not contain duplicates")
        return self


class InterviewRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    application_id: UUID
    round_number: int
    interview_type: InterviewType
    interview_mode: InterviewMode
    scheduled_start: datetime
    scheduled_end: datetime
    location: str | None
    meeting_link: str | None
    skills_to_assess: list[str]
    status: InterviewStatus
    candidate_instructions: str | None
    cancellation_reason: str | None
    scheduled_by: UUID
    evaluator_ids: list[UUID] = []
    evaluation_conditions: str | None = None  # the manager's instructions, only filled for the evaluators


class EvaluatorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    first_name: str
    last_name: str
    email: str
    department: str | None
