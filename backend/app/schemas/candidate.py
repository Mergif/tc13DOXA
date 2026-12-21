"""Candidate profile and documents (spec step 5, candidate space)."""

import re
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import DocumentType, EducationLevel


class CandidateUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    location: str | None = Field(default=None, min_length=1, max_length=150)
    linkedin_url: str | None = Field(default=None, max_length=500)
    portfolio_url: str | None = Field(default=None, max_length=500)
    headline: str | None = Field(default=None, max_length=200)
    summary: str | None = Field(default=None, max_length=5000)
    years_of_experience: int | None = Field(default=None, ge=0, le=60)
    highest_education_level: EducationLevel | None = None
    skills: list[str] | None = Field(default=None, max_length=50)

    @field_validator("linkedin_url")
    @classmethod
    def linkedin(cls, value: str | None) -> str | None:
        if value and not re.match(r"^https://([a-z0-9-]+\.)*linkedin\.com/", value, re.I):
            raise ValueError("must be a https://…linkedin.com/ link")
        return value or None

    @field_validator("portfolio_url")
    @classmethod
    def portfolio(cls, value: str | None) -> str | None:
        if value and not re.match(r"^https?://", value, re.I):
            raise ValueError("must start with http:// or https://")
        return value or None


class CandidateCreate(CandidateUpdate):
    location: str = Field(min_length=1, max_length=150)


class CandidateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    location: str
    linkedin_url: str | None
    portfolio_url: str | None
    headline: str | None
    summary: str | None
    years_of_experience: int | None
    highest_education_level: EducationLevel | None
    skills: list[str]


class CandidateStaffRead(CandidateRead):
    first_name: str
    last_name: str
    email: str
    phone: str | None


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_type: DocumentType
    original_filename: str
    mime_type: str
    size_bytes: int
    application_id: UUID | None
    is_archived: bool
    uploaded_at: datetime
