from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.integrations.ai_schemas import JobRequest
from app.models.enums import RequestReason
from app.models.recruitment import RecruitmentRequestStatus


class RequiredSkill(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100, examples=["SQL"])
    # False = can be acquired after hiring (spec innovation scenario 1)
    essential: bool = Field(default=True)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class RecruitmentRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200, examples=["Senior Backend Engineer"])
    description: str = Field(
        min_length=1,
        max_length=5000,
        examples=["Build and maintain recruitment platform services; this role is needed to support the planned product expansion."],
    )
    reason: RequestReason = Field(examples=[RequestReason.NEW_POSITION])
    responsibilities: str = Field(
        min_length=1,
        max_length=5000,
        examples=["Design REST APIs; maintain the PostgreSQL schema; review pull requests."],
    )
    required_skills: list[RequiredSkill] = Field(
        min_length=1,
        max_length=50,
        examples=[[{"name": "Python", "essential": True}, {"name": "Docker", "essential": False}]],
    )
    department: str = Field(min_length=1, max_length=100, examples=["Engineering"])
    number_of_positions: int = Field(gt=0, le=1000, examples=[2])
    # Structured version of the request in the AI service's format (produced by
    # the AI request assistant). Optional: without it, it is derived from the fields above.
    job_request: JobRequest | None = None
    # For the evaluators only (see RecruitmentRequestRead).
    evaluation_conditions: str | None = Field(default=None, max_length=4000)

    @field_validator("title", "description", "responsibilities", "department")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class RecruitmentRequestRead(BaseModel):
    """A DRAFT (written with the AI assistant) may have empty classic fields and a partial job_request."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    description: str | None
    reason: RequestReason | None
    responsibilities: str | None
    required_skills: list[RequiredSkill]
    department: str | None
    number_of_positions: int | None
    job_request: dict | None
    assistant: dict | None = None
    evaluation_conditions: str | None = None  # only filled for the author of the request
    requested_by: UUID
    status: RecruitmentRequestStatus
    hr_comment: str | None
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RecruitmentRequestDecision(BaseModel):
    comment: str | None = Field(
        default=None,
        max_length=4000,
        examples=["Please confirm the approved budget and expected start date."],
    )

    @field_validator("comment")
    @classmethod
    def normalize_comment(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class AssistantMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000, examples=["I need a data analyst for the Oran branch"])

    @field_validator("message")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class AssistantSubmit(BaseModel):
    """What the chat does not ask: the reason category, and the department if the profile has none."""

    model_config = ConfigDict(extra="forbid")

    reason: RequestReason = Field(examples=[RequestReason.NEW_POSITION])
    department: str | None = Field(default=None, max_length=100)
    evaluation_conditions: str | None = Field(default=None, max_length=4000)  # None = keep the current ones
