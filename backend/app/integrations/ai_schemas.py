"""Shapes exchanged with the external AI service (ai/app/posting/router.py and
ai/app/request_assistant/schema.py on the AI branch).

These are copies of the AI service's contract, used to validate what we send
and, above all, what we receive before anything is saved. They contain no AI
logic. If the AI team changes a shape, update it here.
"""

from datetime import datetime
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
    warnings: list[str] = Field(default_factory=list)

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


# --------------------------------------------------------------------------- #
# Request assistant: /v1/request-assistant/turn (ai/app/request_assistant/router.py)
# The draft is kept as a plain dict while the manager chats (it may be half
# filled); it is validated strictly with JobRequest on submit.
# --------------------------------------------------------------------------- #
class HistoryItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    who: Literal["manager", "assistant"]
    text: str = Field(max_length=2000)


class TurnRequest(BaseModel):
    draft: dict = Field(default_factory=dict)
    history: list[HistoryItem] = Field(default_factory=list, max_length=60)
    message: str = Field(min_length=1, max_length=2000)


class TurnResponse(_Contract):
    draft: dict
    message: str
    quick_replies: list[str] = Field(default_factory=list)
    missing: list[str]
    ready: bool
    history: list[HistoryItem]
    tokens: int = Field(ge=0)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> "TurnResponse":
        if self.ready != (not self.missing):
            raise ValueError("ready must be true exactly when missing is empty")
        return self


# --------------------------------------------------------------------------- #
# CVs, screening, search (ai/app/cv, ai/app/screening, ai/app/search)
# cv_id = candidate_documents.id (as a string).
# --------------------------------------------------------------------------- #
class CVProfileResponse(_Contract):
    """Only what the backend keeps; the full profile stays in the AI service's `ai` schema."""

    cv_id: str
    language: str = ""
    indexed_chunks: int = Field(ge=0)
    dropped: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    tokens: int = Field(default=0, ge=0)


class ScreenRequest(BaseModel):
    request: JobRequest
    cv_ids: list[str]
    top_n: int = Field(30, ge=0, le=100)
    judge_cv_ids: list[str] | None = None
    language: Language = "fr"


class Evidence(_Contract):
    item_id: str
    text: str
    quote: str


class Verdict(_Contract):
    requirement_id: str
    label: str
    level: str
    verdict: str
    note: str = ""
    evidence: list[Evidence] = Field(default_factory=list)


class ScreenedCandidate(_Contract):
    cv_id: str
    city_match: bool = False
    rank: int
    score: float
    judged: bool
    suggestion: Literal["shortlist", "to_review", "not_a_fit"] | None = None
    reason: str = ""
    summary: str = ""
    verdicts: list[Verdict] = Field(default_factory=list)
    best_evidence: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class ScreenResponse(_Contract):
    candidates: list[ScreenedCandidate]
    pool_size: int = Field(ge=0)
    judged: int = Field(ge=0)
    tokens: int = Field(ge=0)


class SearchRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    cv_ids: list[str]  # always explicit: what this user may see
    language: Language | None = None


class SearchHit(_Contract):
    cv_id: str
    match: str
    why: str
    evidence: list[Evidence] = Field(default_factory=list)
    score: float


class SearchResponse(_Contract):
    answer: str
    hits: list[SearchHit]
    tokens: int = Field(ge=0)
    warnings: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# Assessor suggestions (ai/app/assessor_match/schema.py) - step 7
# --------------------------------------------------------------------------- #
class Interval(BaseModel):
    start: datetime
    end: datetime


class SuggestCriterion(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    weight: float = Field(gt=0, le=100)


class PastEvaluation(BaseModel):
    criteria: list[str] = Field(default_factory=list)
    department: str = ""
    submitted_at: datetime | None = None
    late: bool = False


class SuggestAssessor(BaseModel):
    id: str
    name: str = ""
    department: str = ""
    upcoming_load: int = Field(default=0, ge=0)
    busy: list[Interval] = Field(default_factory=list)
    history: list[PastEvaluation] = Field(default_factory=list)


class SuggestRequest(BaseModel):
    criteria: list[SuggestCriterion] = Field(min_length=1)
    interview_type: Literal["interview", "test", "role_play"] = "interview"
    language: Language = "fr"
    job_department: str = ""
    candidate_busy: list[Interval] = Field(default_factory=list)
    assessors: list[SuggestAssessor] = Field(min_length=1)
    fixed_panel: list[str] | None = None
    k: int = Field(default=3, ge=1, le=5)


class CriterionCoverage(_Contract):
    criterion: str
    weight: float
    match: float
    covered_by: list[str] = Field(default_factory=list)


class SuggestOption(_Contract):
    rank: int
    evaluator_ids: list[str] = Field(min_length=1)
    evaluator_names: list[str] = Field(default_factory=list)
    starts_at: datetime
    ends_at: datetime
    score: float
    coverage: float
    criteria: list[CriterionCoverage] = Field(default_factory=list)
    reason: str = ""


class SuggestRank(_Contract):
    id: str
    name: str = ""
    score: float
    coverage: float
    history: float
    load: float
    has_profile: bool = False
    similar_evaluations: int = 0


class SuggestResponse(_Contract):
    options: list[SuggestOption]
    ranking: list[SuggestRank] = Field(default_factory=list)
    uncovered: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class Unavailability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: datetime
    end: datetime
    reason: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def order(self):
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise ValueError("datetimes must include a timezone")
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class AssessorProfileIn(BaseModel):
    """What an operational assessor can evaluate and when they cannot (stored by the AI service)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    skills: list[str] = Field(default_factory=list, max_length=40)
    description: str = Field(default="", max_length=2000)
    languages: list[str] = Field(default_factory=list, max_length=10)
    unavailable: list[Unavailability] = Field(default_factory=list, max_length=100)


class AssessorProfile(_Contract):
    assessor_id: str
    skills: list[str] = Field(default_factory=list)
    description: str = ""
    languages: list[str] = Field(default_factory=list)
    unavailable: list[Unavailability] = Field(default_factory=list)
    updated_by: str = ""
    updated_at: datetime | None = None


class UnavailabilityConflict(_Contract):
    assessor_id: str
    start: datetime
    end: datetime
    reason: str = ""


class UnavailabilityResult(_Contract):
    conflicts: list[UnavailabilityConflict] = Field(default_factory=list)
