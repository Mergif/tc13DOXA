from datetime import datetime
from uuid import UUID

from sqlmodel import Field, SQLModel

from app.models.evaluation import EvaluationRecommendation, FinalDecisionValue


class CriterionCreate(SQLModel):
    name: str = Field(min_length=2, max_length=150)
    description: str | None = Field(default=None, max_length=1000)
    max_score: int = Field(default=5, ge=1, le=100)
    is_required: bool = True


class EvaluationFormCreate(SQLModel):
    name: str = Field(min_length=2, max_length=150)
    stage: str = Field(min_length=2, max_length=100)
    criteria: list[CriterionCreate] = Field(min_length=1, max_length=30)


class CriterionRead(CriterionCreate):
    id: UUID
    form_id: UUID
    position: int


class EvaluationFormRead(SQLModel):
    id: UUID
    name: str
    stage: str
    is_active: bool
    criteria: list[CriterionRead]


class CriterionScore(SQLModel):
    criterion_id: UUID
    score: int = Field(ge=0)
    comment: str | None = Field(default=None, max_length=1000)


class EvaluationCreate(SQLModel):
    interview_id: UUID
    form_id: UUID
    criteria: list[CriterionScore] = Field(min_length=1, max_length=30)
    recommendation: EvaluationRecommendation
    comments: str | None = Field(default=None, max_length=4000)


class EvaluationRead(SQLModel):
    id: UUID
    application_id: UUID
    interview_id: UUID
    evaluator_id: UUID
    form_id: UUID
    criteria: list[dict]
    overall_score: float
    recommendation: EvaluationRecommendation
    comments: str | None
    submitted_at: datetime


class EvaluationSummaryRead(SQLModel):
    application_id: UUID
    evaluation_count: int
    average_score: float | None
    evaluations: list[EvaluationRead]


class DecisionVoteCreate(SQLModel):
    decision: FinalDecisionValue
    comment: str | None = Field(default=None, max_length=2000)


class DecisionManagerAssignment(SQLModel):
    manager_id: UUID


class FinalDecisionRead(SQLModel):
    id: UUID
    application_id: UUID
    manager_assigned_id: UUID | None
    hr_decision: FinalDecisionValue | None
    hr_comment: str | None
    hr_decided_by: UUID | None
    hr_decided_at: datetime | None
    manager_decision: FinalDecisionValue | None
    manager_comment: str | None
    manager_decided_by: UUID | None
    manager_decided_at: datetime | None
    decision: FinalDecisionValue | None
    finalized_at: datetime | None
