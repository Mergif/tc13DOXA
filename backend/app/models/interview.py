from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models.user import utcnow


class InterviewStatus(str, Enum):
    PROPOSED = "proposed"
    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Evaluator(SQLModel, table=True):
    __tablename__ = "evaluators"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    user_id: UUID = Field(foreign_key="users.id", unique=True, index=True)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class EvaluatorAvailability(SQLModel, table=True):
    __tablename__ = "evaluator_availabilities"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    evaluator_id: UUID = Field(foreign_key="evaluators.id", index=True)
    starts_at: datetime = Field(sa_type=DateTime(timezone=True), index=True)
    ends_at: datetime = Field(sa_type=DateTime(timezone=True), index=True)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class Interview(SQLModel, table=True):
    __tablename__ = "interviews"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    application_id: UUID = Field(foreign_key="applications.id", index=True)
    stage: str = Field(max_length=100)
    starts_at: datetime = Field(sa_type=DateTime(timezone=True), index=True)
    ends_at: datetime = Field(sa_type=DateTime(timezone=True), index=True)
    location: str | None = Field(default=None, max_length=500)
    status: InterviewStatus = Field(default=InterviewStatus.PROPOSED, index=True)
    created_by: UUID = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(
        default_factory=utcnow,
        sa_type=DateTime(timezone=True),
        sa_column_kwargs={"onupdate": utcnow},
    )


class InterviewEvaluator(SQLModel, table=True):
    __tablename__ = "interview_evaluators"
    __table_args__ = (UniqueConstraint("interview_id", "evaluator_id"),)

    interview_id: UUID = Field(foreign_key="interviews.id", primary_key=True)
    evaluator_id: UUID = Field(foreign_key="evaluators.id", primary_key=True)


class InterviewStatusHistory(SQLModel, table=True):
    __tablename__ = "interview_status_history"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    interview_id: UUID = Field(foreign_key="interviews.id", index=True)
    starts_at: datetime = Field(sa_type=DateTime(timezone=True))
    ends_at: datetime = Field(sa_type=DateTime(timezone=True))
    status: InterviewStatus
    changed_by: UUID = Field(foreign_key="users.id")
    changed_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    comment: str | None = Field(default=None, max_length=1000)
