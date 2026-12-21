"""VERSION MINIMALE TEMPORAIRE : à remplacer par le modèle JobProfile du Developer 1."""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime
from sqlmodel import Field, SQLModel

from app.models.user import utcnow


class JobProfile(SQLModel, table=True):
    __tablename__ = "job_profiles"

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    title: str = Field(max_length=255)
    created_at: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
