from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CandidateFields(BaseModel):
    location: str | None = Field(default=None, max_length=255)
    linkedin_url: str | None = Field(default=None, max_length=500)
    portfolio_url: str | None = Field(default=None, max_length=500)


class CandidateCreate(CandidateFields):
    pass


class CandidateUpdate(CandidateFields):
    pass


class CandidateRead(CandidateFields):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID