from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import JSON, DateTime
from sqlmodel import Field, SQLModel

from app.models.user import utcnow


class Recommendation(str, Enum):
    SHORTLIST = "shortlist"
    HOLD = "hold"
    REJECT = "reject"


class ScreeningReview(SQLModel, table=True):
    __tablename__ = "screening_reviews"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    application_id: UUID = Field(foreign_key="applications.id", index=True)
    recruiter_id: UUID = Field(foreign_key="users.id")
    criteria: list[dict] = Field(sa_type=JSON)
    score: float
    notes: str | None = None
    recommendation: Recommendation
    reviewed_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
