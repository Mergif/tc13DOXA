"""Evaluator assignment + evaluation form (spec step 7).

A row is created as PENDING when the internal evaluator assigns an
operational evaluator to an interview, and becomes SUBMITTED (then
read-only) when the evaluator fills in the form. This table therefore also
resolves the many-to-many between interviews and evaluators.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, Column, Index, SmallInteger, Text, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.models.base import created_at_field, enum_field, jsonb_field, optional_datetime_field, updated_at_field, uuid_pk
from app.models.enums import EvaluationRecommendation, EvaluationStatus


class Evaluation(SQLModel, table=True):
    __tablename__ = "evaluations"
    __table_args__ = (
        UniqueConstraint("interview_id", "evaluator_id"),
        CheckConstraint(
            "overall_score IS NULL OR overall_score BETWEEN 0 AND 100",
            name="ck_evaluations_score_range",
        ),
        CheckConstraint(
            "status <> 'SUBMITTED' OR "
            "(submitted_at IS NOT NULL AND overall_score IS NOT NULL AND recommendation IS NOT NULL)",
            name="ck_evaluations_submitted_complete",
        ),
        CheckConstraint(
            "status = 'SUBMITTED' OR "
            "(submitted_at IS NULL AND overall_score IS NULL AND recommendation IS NULL)",
            name="ck_evaluations_pending_empty",
        ),
        CheckConstraint(
            "criteria_scores IS NULL OR jsonb_typeof(criteria_scores) = 'array'",
            name="ck_evaluations_criteria_array",
        ),
        Index("ix_evaluations_evaluator_status", "evaluator_id", "status"),
    )

    id: uuid.UUID = uuid_pk()
    interview_id: uuid.UUID = Field(foreign_key="interviews.id", nullable=False, index=True)
    evaluator_id: uuid.UUID = Field(foreign_key="users.id", nullable=False)
    status: EvaluationStatus = enum_field(EvaluationStatus, "evaluationstatus", default=EvaluationStatus.PENDING)
    overall_score: int | None = Field(default=None, sa_column=Column(SmallInteger, nullable=True))
    # Scores against the manager's rubric: [{"criterion": "SQL", "score": 4, "comment": "..."}]
    criteria_scores: list[dict[str, Any]] | None = jsonb_field(nullable=True)
    recommendation: EvaluationRecommendation | None = enum_field(
        EvaluationRecommendation, "evaluationrecommendation", nullable=True
    )
    comments: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    assigned_by: uuid.UUID = Field(foreign_key="users.id", nullable=False)
    assigned_at: datetime = created_at_field()
    submitted_at: datetime | None = optional_datetime_field()
    updated_at: datetime = updated_at_field()
