from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlmodel import Field, SQLModel

DocumentType = Literal["cv", "cover_letter", "other"]


class CandidateCreate(SQLModel):
    location: str | None = Field(default=None, max_length=255)
    linkedin_url: str | None = Field(default=None, max_length=500)
    portfolio_url: str | None = Field(default=None, max_length=500)


class CandidateUpdate(CandidateCreate):
    pass


class CandidateRead(CandidateCreate):
    id: UUID
    user_id: UUID


class DocumentRead(SQLModel):
    id: UUID
    document_name: str
    document_type: str
    size_bytes: int
    uploaded_at: datetime
