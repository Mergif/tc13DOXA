import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CandidateDocument(SQLModel, table=True):
    __tablename__ = "candidate_documents"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    candidate_id: uuid.UUID = Field(foreign_key="candidates.id", index=True)
    document_name: str = Field(max_length=255)
    document_type: str = Field(default="cv", max_length=30)
    storage_key: str = Field(unique=True, max_length=255)
    size_bytes: int
    uploaded_at: datetime = Field(
        default_factory=utcnow,
        sa_type=DateTime(timezone=True),
        nullable=False,
    )