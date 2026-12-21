"""Evaluation rubric (manager), evaluation forms (evaluators) - spec step 7."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import EvaluationRecommendation, EvaluationStatus


class RubricCriterion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    criterion: str = Field(min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    weight: int = Field(ge=1, le=100)


class RubricUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    criteria: list[RubricCriterion] = Field(min_length=1, max_length=15)

    @model_validator(mode="after")
    def rules(self):
        names = [c.criterion.lower() for c in self.criteria]
        if len(set(names)) != len(names):
            raise ValueError("criteria names must be unique")
        if sum(c.weight for c in self.criteria) != 100:
            raise ValueError("weights must add up to 100")
        return self


class RubricRead(BaseModel):
    posting_id: UUID
    criteria: list[RubricCriterion] | None
    prepared_by: UUID | None
    prepared_at: datetime | None
    locked: bool  # true once an evaluation was submitted against it


class CriterionScore(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    criterion: str = Field(min_length=1, max_length=100)
    score: int = Field(ge=0, le=5)
    comment: str | None = Field(default=None, max_length=1000)


class EvaluationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    interview_id: UUID
    criteria: list[CriterionScore] = Field(min_length=1, max_length=15)
    recommendation: EvaluationRecommendation
    comments: str | None = Field(default=None, max_length=4000)


class EvaluationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    interview_id: UUID
    evaluator_id: UUID
    status: EvaluationStatus
    overall_score: int | None
    criteria_scores: list[dict] | None
    recommendation: EvaluationRecommendation | None
    comments: str | None
    assigned_by: UUID
    assigned_at: datetime
    submitted_at: datetime | None


class EvaluationSummaryRead(BaseModel):
    application_id: UUID
    rubric: list[RubricCriterion] | None
    evaluation_count: int
    average_score: float | None
    evaluations: list[EvaluationRead]
