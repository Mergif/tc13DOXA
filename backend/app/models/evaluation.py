from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, JSON, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models.user import utcnow


class EvaluationRecommendation(str, Enum):
    RECOMMEND = "recommend"
    HOLD = "hold"
    DO_NOT_RECOMMEND = "do_not_recommend"


class FinalDecisionValue(str, Enum):
    ACCEPT = "accept"
    REJECT = "reject"


class EvaluationForm(SQLModel, table=True):
    __tablename__ = "evaluation_forms"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    name: str = Field(max_length=150)
    stage: str = Field(max_length=100, unique=True, index=True)
    is_active: bool = Field(default=True, index=True)
    created_by: UUID = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class EvaluationCriterion(SQLModel, table=True):
    __tablename__ = "evaluation_criteria"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    form_id: UUID = Field(foreign_key="evaluation_forms.id", index=True)
    name: str = Field(max_length=150)
    description: str | None = Field(default=None, max_length=1000)
    max_score: int = Field(default=5, ge=1, le=100)
    is_required: bool = Field(default=True)
    position: int = Field(default=0, ge=0)


class Evaluation(SQLModel, table=True):
    __tablename__ = "evaluations"
    __table_args__ = (UniqueConstraint("interview_id", "evaluator_id"),)

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    application_id: UUID = Field(foreign_key="applications.id", index=True)
    interview_id: UUID = Field(foreign_key="interviews.id", index=True)
    evaluator_id: UUID = Field(foreign_key="evaluators.id", index=True)
    form_id: UUID = Field(foreign_key="evaluation_forms.id")
    criteria: list[dict] = Field(sa_type=JSON)
    overall_score: float
    recommendation: EvaluationRecommendation
    comments: str | None = Field(default=None, max_length=4000)
    submitted_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class FinalDecision(SQLModel, table=True):
    __tablename__ = "final_decisions"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    application_id: UUID = Field(foreign_key="applications.id", unique=True, index=True)
    manager_assigned_id: UUID | None = Field(default=None, foreign_key="users.id")
    hr_decision: FinalDecisionValue | None = None
    hr_comment: str | None = Field(default=None, max_length=2000)
    hr_decided_by: UUID | None = Field(default=None, foreign_key="users.id")
    hr_decided_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    manager_decision: FinalDecisionValue | None = None
    manager_comment: str | None = Field(default=None, max_length=2000)
    manager_decided_by: UUID | None = Field(default=None, foreign_key="users.id")
    manager_decided_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    decision: FinalDecisionValue | None = None
    finalized_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
