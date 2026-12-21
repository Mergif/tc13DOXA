from datetime import datetime
from uuid import UUID

from pydantic import model_validator
from sqlmodel import Field, SQLModel

from app.models.interview import InterviewStatus


class EvaluatorCreate(SQLModel):
    user_id: UUID


class EvaluatorAssignment(SQLModel):
    evaluator_ids: list[UUID] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def validate_unique_evaluators(self):
        if len(set(self.evaluator_ids)) != len(self.evaluator_ids):
            raise ValueError("evaluator_ids must not contain duplicates")
        return self


class EvaluatorRead(SQLModel):
    id: UUID
    user_id: UUID
    first_name: str
    last_name: str
    email: str


class AvailabilityCreate(SQLModel):
    starts_at: datetime
    ends_at: datetime

    @model_validator(mode="after")
    def validate_range(self):
        if self.starts_at.tzinfo is None or self.ends_at.tzinfo is None:
            raise ValueError("Availability datetimes must include a timezone")
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be later than starts_at")
        return self


class AvailabilityRead(SQLModel):
    id: UUID
    evaluator_id: UUID
    starts_at: datetime
    ends_at: datetime


class InterviewCreate(SQLModel):
    application_id: UUID
    stage: str = Field(min_length=2, max_length=100)
    starts_at: datetime
    ends_at: datetime
    evaluator_ids: list[UUID] = Field(min_length=1, max_length=10)
    location: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_range(self):
        if self.starts_at.tzinfo is None or self.ends_at.tzinfo is None:
            raise ValueError("Interview datetimes must include a timezone")
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be later than starts_at")
        if len(set(self.evaluator_ids)) != len(self.evaluator_ids):
            raise ValueError("evaluator_ids must not contain duplicates")
        return self


class InterviewRead(SQLModel):
    id: UUID
    application_id: UUID
    stage: str
    starts_at: datetime
    ends_at: datetime
    location: str | None
    status: InterviewStatus
    created_by: UUID
    evaluator_ids: list[UUID]


class RescheduleRequest(SQLModel):
    starts_at: datetime
    ends_at: datetime
    comment: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_range(self):
        if self.starts_at.tzinfo is None or self.ends_at.tzinfo is None:
            raise ValueError("Interview datetimes must include a timezone")
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be later than starts_at")
        return self


class InterviewCancel(SQLModel):
    reason: str = Field(min_length=3, max_length=1000)


class InterviewStatusHistoryRead(SQLModel):
    id: UUID
    interview_id: UUID
    starts_at: datetime
    ends_at: datetime
    status: InterviewStatus
    changed_by: UUID
    changed_at: datetime
    comment: str | None
