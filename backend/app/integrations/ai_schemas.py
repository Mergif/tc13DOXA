"""Shapes exchanged with the external AI service (ai/app/posting/router.py and
ai/app/request_assistant/schema.py on the AI branch).

These are copies of the AI service's contract, used to validate what we send
and, above all, what we receive before anything is saved. They contain no AI
logic. If the AI team changes a shape, update it here.
"""

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Language = Literal["fr", "en"]
Fit = Literal["high", "medium", "low"]


class _Contract(BaseModel):
    """Responses: unknown extra fields from a newer AI version are ignored."""

    model_config = ConfigDict(extra="ignore")


# --------------------------------------------------------------------------- #
# Structured request (stored in recruitment_requests.job_request)
# --------------------------------------------------------------------------- #
class RequirementLevel(str, Enum):
    MUST_HAVE = "MUST_HAVE"        # needed from day one
    TEACHABLE = "TEACHABLE"        # can be learned after hiring
    NICE_TO_HAVE = "NICE_TO_HAVE"  # a plus, not blocking


class RequirementCategory(str, Enum):
    skill = "skill"
    tool = "tool"
    language = "language"
    experience = "experience"
    education = "education"
    certification = "certification"
    soft_skill = "soft_skill"
    other = "other"


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid")

    city: str = Field(min_length=1, max_length=100)
    count: int = Field(ge=1)


class Responsibility(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=20)  # r1, r2, ...
    text: str = Field(min_length=1)


class Requirement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=20)  # q1, q2, ... reused by the posting
    label: str = Field(min_length=1)
    category: RequirementCategory = RequirementCategory.other
    level: RequirementLevel
    reason: str
    learn_time: str | None = None  # only for TEACHABLE, e.g. "a few weeks"


class JobRequest(BaseModel):
    """The AI service's JobRequest. Strict (extra="forbid") because we store it."""

    model_config = ConfigDict(extra="forbid")

    title: str = ""
    reason: str = ""
    positions: list[Position] = Field(default_factory=list)
    deadline: str = ""
    responsibilities: list[Responsibility] = Field(default_factory=list)
    requirements: list[Requirement] = Field(default_factory=list)
    learnable_discussed: bool = False
    open_questions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> "JobRequest":
        for name, items in (("responsibilities", self.responsibilities), ("requirements", self.requirements)):
            ids = [item.id for item in items]
            if len(ids) != len(set(ids)):
                raise ValueError(f"{name} ids must be unique")
        return self


# --------------------------------------------------------------------------- #
# Posting (stored in job_posting_versions.content)
# --------------------------------------------------------------------------- #
class Terms(BaseModel):
    """Terms of employment given by the recruiter. Empty = placeholder in the text."""

    model_config = ConfigDict(extra="forbid")

    contract_type: str = Field(default="", max_length=200)
    salary_range: str = Field(default="", max_length=200)
    work_mode: str = Field(default="", max_length=200)
    start_date: str = Field(default="", max_length=100)


class RequirementLine(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    text: str
    learn_time: str | None = None


class PostingContent(BaseModel):
    """The AI service's JobPosting. Extra fields are kept so a newer AI
    version's content is stored as returned."""

    model_config = ConfigDict(extra="allow")

    language: Language = "fr"
    title: str = ""
    company: str = ""
    summary: str = ""
    responsibilities: list[str] = Field(default_factory=list)
    required: list[RequirementLine] = Field(default_factory=list)
    trainable: list[RequirementLine] = Field(default_factory=list)
    bonus: list[RequirementLine] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    terms: Terms = Field(default_factory=Terms)
    how_to_apply: str = ""
    full_text: str = ""


# --------------------------------------------------------------------------- #
# Requests and responses of /v1/posting/*
# --------------------------------------------------------------------------- #
class DraftRequest(BaseModel):
    request: JobRequest
    terms: Terms = Field(default_factory=Terms)
    previous_draft: PostingContent | None = None
    instruction: str = ""


class DraftResponse(_Contract):
    posting: PostingContent
    missing: list[str]
    ready: bool
    dropped_ids: list[str] = Field(default_factory=list)
    restored_ids: list[str] = Field(default_factory=list)
    tokens: int = Field(ge=0)

    @model_validator(mode="after")
    def _consistent(self) -> "DraftResponse":
        if self.ready != (not self.missing):
            raise ValueError("ready must be true exactly when missing is empty")
        if not self.posting.title.strip():
            raise ValueError("posting.title is empty")
        if len(self.posting.title) > 200:
            raise ValueError("posting.title is longer than 200 characters")
        return self


class CompletenessRequest(BaseModel):
    posting: PostingContent
    request: JobRequest


class CompletenessResponse(_Contract):
    missing: list[str]
    ready: bool

    @model_validator(mode="after")
    def _consistent(self) -> "CompletenessResponse":
        if self.ready != (not self.missing):
            raise ValueError("ready must be true exactly when missing is empty")
        return self


class ChannelsRequest(BaseModel):
    posting: PostingContent
    request: JobRequest
    channels: list[str] = Field(default_factory=list)  # optional: caption exactly these channel ids


class ChannelAdvice(_Contract):
    channel_id: str = Field(min_length=1)
    name: str
    type: str
    fit: Fit
    reason: str
    recommended: bool
    caption: str | None = None


class ChannelsResponse(_Contract):
    channels: list[ChannelAdvice] = Field(min_length=1)
    strategy_note: str
    warnings: list[str] = Field(default_factory=list)
    tokens: int = Field(ge=0)

    @model_validator(mode="after")
    def _unique_channels(self) -> "ChannelsResponse":
        ids = [c.channel_id for c in self.channels]
        if len(ids) != len(set(ids)):
            raise ValueError("channel ids must be unique")
        return self


class CatalogChannel(_Contract):
    id: str = Field(min_length=1)
    name: str
    type: str
    best_for: str
    caption_style: str
    max_chars: int = Field(gt=0)
