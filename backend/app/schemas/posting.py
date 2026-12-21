"""API shapes for job postings and their versions (steps 3-4)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.integrations.ai_schemas import PostingContent, Terms
from app.models.enums import DocumentType, JobPostingStatus, PostingVersionSource, ReviewDecision


# --------------------------------------------------------------------------- #
# Input
# --------------------------------------------------------------------------- #
class PostingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recruitment_request_id: UUID
    # Documents candidates must upload; the CV is always required.
    required_document_types: list[DocumentType] = Field(default_factory=lambda: [DocumentType.CV], max_length=7)

    @field_validator("required_document_types")
    @classmethod
    def cv_always_required(cls, value: list[DocumentType]) -> list[DocumentType]:
        unique = list(dict.fromkeys([DocumentType.CV, *value]))
        return unique


class DraftCreate(BaseModel):
    """First AI draft. Empty terms become placeholders in the text (and the draft is not ready)."""

    model_config = ConfigDict(extra="forbid")

    terms: Terms = Field(default_factory=Terms, examples=[{
        "contract_type": "CDI", "salary_range": "80 000 - 100 000 DA brut", "work_mode": "hybride", "start_date": "",
    }])


class RegenerateCreate(BaseModel):
    """AI revision of a version (the current one by default) following an instruction."""

    model_config = ConfigDict(extra="forbid")

    instruction: str = Field(min_length=1, max_length=2000, examples=["Plus court, et mettre en avant la formation"])
    base_version_id: UUID | None = None
    terms: Terms | None = Field(default=None, description="New terms; by default those of the base version")

    @field_validator("instruction")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class ManualEditCreate(BaseModel):
    """Content edited by the recruiter. The AI service only checks completeness (no LLM)."""

    model_config = ConfigDict(extra="forbid")

    content: PostingContent
    base_version_id: UUID | None = None

    @field_validator("content")
    @classmethod
    def title_required(cls, value: PostingContent) -> PostingContent:
        if not value.title.strip():
            raise ValueError("content.title must not be blank")
        if len(value.title) > 200:
            raise ValueError("content.title must be at most 200 characters")
        return value


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
class VersionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    posting_id: UUID
    version_no: int
    source: PostingVersionSource
    base_version_id: UUID | None
    instruction: str | None
    title: str
    language: str
    ready: bool
    missing: list[str]
    decision: ReviewDecision
    decision_comment: str | None
    decided_by: UUID | None
    decided_at: datetime | None
    tokens: int
    created_by: UUID
    created_at: datetime


class VersionRead(VersionSummary):
    content: dict[str, Any]
    terms: dict[str, Any]


class PostingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    recruitment_request_id: UUID
    status: JobPostingStatus
    current_version_id: UUID | None
    channel_plan_id: UUID | None
    submitted_at: datetime | None
    hr_comment: str | None
    hr_decided_by: UUID | None
    hr_decided_at: datetime | None
    required_document_types: list[DocumentType]
    application_deadline: datetime | None
    published_at: datetime | None
    closed_at: datetime | None
    created_by: UUID
    created_at: datetime
    updated_at: datetime

    @field_validator("required_document_types", mode="before")
    @classmethod
    def names_to_types(cls, value: list) -> list:
        # stored as member names ("CV"), shown as values ("cv")
        return [DocumentType[v] if isinstance(v, str) and v in DocumentType.__members__ else v for v in value]


class PostingListItem(PostingRead):
    current_title: str | None = None




# --------------------------------------------------------------------------- #
# Recruiter decision on a version (and later on a channel plan)
# --------------------------------------------------------------------------- #
class DecisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment: str | None = Field(default=None, max_length=4000)

    @field_validator("comment")
    @classmethod
    def blank_to_none(cls, value: str | None) -> str | None:
        return (value or "").strip() or None


# --------------------------------------------------------------------------- #
# Channel plans (spec step 4)
# --------------------------------------------------------------------------- #
class ChannelPlanCreate(BaseModel):
    """Ask the AI service for a channel plan. Call again to get another plan."""

    model_config = ConfigDict(extra="forbid")

    channels: list[str] = Field(
        default_factory=list, max_length=20,
        description="Optional: catalog channel ids the AI must caption (otherwise it picks)",
        examples=[["linkedin", "emploitic"]],
    )


class ChannelEntry(BaseModel):
    channel_id: str
    name: str
    type: str
    fit: str
    reason: str
    recommended: bool
    ai_caption: str | None          # as written by the AI, never changed
    selected: bool                  # recruiter
    final_caption: str | None       # recruiter (starts as the AI caption)
    published_at: datetime | None = None
    external_url: str | None = None


class ChannelPlanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    posting_version_id: UUID
    strategy_note: str
    warnings: list[str]
    channels: list[ChannelEntry]
    decision: ReviewDecision
    decision_comment: str | None
    decided_by: UUID | None
    decided_at: datetime | None
    tokens: int
    created_by: UUID
    created_at: datetime
    updated_at: datetime


class ChannelChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel_id: str
    selected: bool | None = None
    final_caption: str | None = Field(default=None, max_length=5000, description="Empty string clears the caption")


class ChannelPlanUpdate(BaseModel):
    """Select / deselect channels and edit final captions (AI captions are kept)."""

    model_config = ConfigDict(extra="forbid")

    channels: list[ChannelChange] = Field(min_length=1, max_length=20)


class SubmitCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel_plan_id: UUID | None = Field(
        default=None, description="Approved plan of the current version; by default the last one approved",
    )


class PostingDetail(PostingRead):
    current_version: VersionRead | None = None
    channel_plan: ChannelPlanRead | None = Field(default=None, description="The plan submitted to HR")


# --------------------------------------------------------------------------- #
# HR decision and publication
# --------------------------------------------------------------------------- #
class HRRefusalCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment: str = Field(min_length=1, max_length=4000, examples=["Préciser la fourchette de salaire"])

    @field_validator("comment")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class PublishCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    application_deadline: datetime = Field(examples=["2027-03-31T23:59:00+01:00"])

    @field_validator("application_deadline")
    @classmethod
    def timezone_required(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("must include a timezone (e.g. 2027-03-31T23:59:00+01:00)")
        return value


class ChannelPublicationCreate(BaseModel):
    """Where the recruiter posted the approved caption of one channel."""

    model_config = ConfigDict(extra="forbid")

    channel_id: str = Field(min_length=1, examples=["linkedin"])
    external_url: str | None = Field(default=None, max_length=2000, examples=["https://www.linkedin.com/jobs/view/123"])
    published_at: datetime | None = Field(default=None, description="Defaults to now")

    @field_validator("external_url")
    @classmethod
    def http_url(cls, value: str | None) -> str | None:
        value = (value or "").strip() or None
        if value is not None and not value.lower().startswith(("http://", "https://")):
            raise ValueError("must start with http:// or https://")
        return value

    @field_validator("published_at")
    @classmethod
    def timezone_required(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("must include a timezone")
        return value
