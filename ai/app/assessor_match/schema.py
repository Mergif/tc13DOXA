"""Contract with the backend. The backend sends everything it owns (rubric, busy slots, load, history);
this service adds what it owns (assessor profiles, unavailability) and returns proposals."""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

InterviewKind = Literal["interview", "test", "role_play"]


def _aware(v: datetime) -> datetime:
    if v.tzinfo is None:
        raise ValueError("datetimes must include a timezone")
    return v


class IntervalIn(BaseModel):
    start: datetime
    end: datetime

    _tz = field_validator("start", "end")(_aware)

    @model_validator(mode="after")
    def _order(self):
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class CriterionIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field("", max_length=1000)
    weight: float = Field(gt=0, le=100)


class PastEvaluationIn(BaseModel):
    criteria: list[str] = Field(default_factory=list, max_length=30)
    department: str = ""
    submitted_at: Optional[datetime] = None
    late: bool = False


class AssessorIn(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = ""
    department: str = ""
    upcoming_load: int = Field(0, ge=0)                 # interviews in the next 7 days
    busy: list[IntervalIn] = Field(default_factory=list)
    history: list[PastEvaluationIn] = Field(default_factory=list, max_length=100)


class SuggestRequest(BaseModel):
    criteria: list[CriterionIn] = Field(min_length=1, max_length=30)
    interview_type: InterviewKind = "interview"
    duration_minutes: Optional[int] = Field(None, ge=15, le=240)
    language: Literal["fr", "en"] = "fr"
    job_department: str = ""
    candidate_busy: list[IntervalIn] = Field(default_factory=list)
    assessors: list[AssessorIn] = Field(min_length=1, max_length=200)
    fixed_panel: Optional[list[str]] = Field(None, min_length=1, max_length=10)  # reschedule: same jury, new slot
    k: int = Field(3, ge=1, le=5)
    now: Optional[datetime] = None                      # tests / replays; default = now

    @model_validator(mode="after")
    def _fixed_known(self):
        known = {a.id for a in self.assessors}
        if self.fixed_panel and not set(self.fixed_panel) <= known:
            raise ValueError("fixed_panel ids must be among the assessors sent")
        return self


class CriterionCoverage(BaseModel):
    criterion: str
    weight: float
    match: float
    covered_by: list[str]


class OptionOut(BaseModel):
    rank: int
    evaluator_ids: list[str]
    evaluator_names: list[str]
    starts_at: datetime
    ends_at: datetime
    score: float
    coverage: float
    criteria: list[CriterionCoverage]
    reason: str


class RankOut(BaseModel):
    id: str
    name: str
    score: float
    coverage: float
    history: float
    load: float
    has_profile: bool
    similar_evaluations: int


class SuggestResponse(BaseModel):
    options: list[OptionOut]
    ranking: list[RankOut]
    uncovered: list[str]                                # criteria nobody covers well (best panel)
    warnings: list[str]


class UnavailableIn(BaseModel):
    start: datetime
    end: datetime
    reason: str = Field("", max_length=200)

    _tz = field_validator("start", "end")(_aware)

    @model_validator(mode="after")
    def _order(self):
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class ProfileIn(BaseModel):
    skills: list[str] = Field(default_factory=list, max_length=40)
    description: str = Field("", max_length=2000)
    languages: list[str] = Field(default_factory=list, max_length=10)
    unavailable: list[UnavailableIn] = Field(default_factory=list, max_length=100)
    updated_by: str = Field("", max_length=64)

    @field_validator("skills", "languages")
    @classmethod
    def _short(cls, v: list[str]) -> list[str]:
        if any(len(x) > 100 for x in v):
            raise ValueError("each item must be at most 100 characters")
        return v


class ProfileOut(BaseModel):
    assessor_id: str
    skills: list[str]
    description: str
    languages: list[str]
    unavailable: list[UnavailableIn]
    updated_by: str
    updated_at: datetime


class UnavailabilityCheck(BaseModel):
    assessor_ids: list[str] = Field(min_length=1, max_length=10)
    starts_at: datetime
    ends_at: datetime

    _tz = field_validator("starts_at", "ends_at")(_aware)


class UnavailabilityConflict(BaseModel):
    assessor_id: str
    start: datetime
    end: datetime
    reason: str


class UnavailabilityResult(BaseModel):
    conflicts: list[UnavailabilityConflict]
