"""Candidate profile and uploaded documents (spec step 5, candidate space)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    ForeignKeyConstraint,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlmodel import Field, SQLModel

from app.models.base import created_at_field, enum_field, jsonb_field, updated_at_field, uuid_pk
from app.models.enums import DocumentType, EducationLevel

# The API enforces the real upload limit (settings.MAX_UPLOAD_BYTES, 5 MiB by
# default). This is the absolute ceiling the database accepts.
MAX_DOCUMENT_BYTES_DB = 10 * 1024 * 1024

ALLOWED_MIME_TYPES = (
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "image/png",
    "image/jpeg",
)


class CandidateProfile(SQLModel, table=True):
    """One per candidate user. Name, email and phone stay on ``users``."""

    __tablename__ = "candidate_profiles"
    __table_args__ = (
        UniqueConstraint("user_id"),
        CheckConstraint(
            r"linkedin_url IS NULL OR linkedin_url ~* '^https://([a-z0-9-]+\.)*linkedin\.com/'",
            name="ck_candidate_profiles_linkedin_url",
        ),
        CheckConstraint(
            "portfolio_url IS NULL OR portfolio_url ~* '^https?://'",
            name="ck_candidate_profiles_portfolio_url",
        ),
        CheckConstraint(
            "years_of_experience IS NULL OR years_of_experience BETWEEN 0 AND 60",
            name="ck_candidate_profiles_experience",
        ),
        CheckConstraint(
            "summary IS NULL OR char_length(summary) <= 5000",
            name="ck_candidate_profiles_summary_len",
        ),
        CheckConstraint("jsonb_typeof(skills) = 'array'", name="ck_candidate_profiles_skills_array"),
    )

    id: uuid.UUID = uuid_pk()
    user_id: uuid.UUID = Field(foreign_key="users.id", nullable=False)
    location: str = Field(max_length=150, nullable=False)
    linkedin_url: str | None = Field(default=None, max_length=500)
    portfolio_url: str | None = Field(default=None, max_length=500)
    headline: str | None = Field(default=None, max_length=200)
    summary: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    years_of_experience: int | None = Field(default=None, sa_column=Column(SmallInteger, nullable=True))
    highest_education_level: EducationLevel | None = enum_field(EducationLevel, "educationlevel", nullable=True)
    skills: list[str] = jsonb_field(server_default="[]", default_factory=list)
    created_at: datetime = created_at_field()
    updated_at: datetime = updated_at_field()


class CandidateDocument(SQLModel, table=True):
    """Metadata of an uploaded file; the bytes live in file storage.

    Rows are immutable (except ``is_archived``): a new CV is a new row.
    ``application_id`` NULL = document in the candidate's library; set =
    supporting document submitted with that application.
    """

    __tablename__ = "candidate_documents"
    __table_args__ = (
        UniqueConstraint("storage_key"),
        UniqueConstraint("id", "candidate_id"),
        # Supporting document can only belong to the uploader's own application.
        # use_alter: applications also references this table (FK cycle).
        ForeignKeyConstraint(
            ["application_id", "candidate_id"],
            ["applications.id", "applications.candidate_id"],
            name="fk_candidate_documents_application_owned",
            use_alter=True,
        ),
        CheckConstraint(
            f"size_bytes > 0 AND size_bytes <= {MAX_DOCUMENT_BYTES_DB}",
            name="ck_candidate_documents_size",
        ),
        CheckConstraint(
            "mime_type IN (" + ", ".join(f"'{m}'" for m in ALLOWED_MIME_TYPES) + ")",
            name="ck_candidate_documents_mime",
        ),
        CheckConstraint("checksum_sha256 ~ '^[0-9a-f]{64}$'", name="ck_candidate_documents_checksum"),
        CheckConstraint(
            "application_id IS NULL OR document_type <> 'CV'",
            name="ck_candidate_documents_supporting_not_cv",
        ),
        Index(
            "ix_candidate_documents_candidate_type_uploaded",
            "candidate_id",
            "document_type",
            text("uploaded_at DESC"),
        ),
        Index(
            "ix_candidate_documents_fulltext",
            text("to_tsvector('simple', coalesce(extracted_text, ''))"),
            postgresql_using="gin",
        ),
    )

    id: uuid.UUID = uuid_pk()
    candidate_id: uuid.UUID = Field(foreign_key="candidate_profiles.id", nullable=False)
    document_type: DocumentType = enum_field(DocumentType, "documenttype")
    application_id: uuid.UUID | None = Field(default=None, nullable=True, index=True)
    original_filename: str = Field(max_length=255, nullable=False)
    storage_key: str = Field(max_length=500, nullable=False)
    mime_type: str = Field(max_length=100, nullable=False)
    size_bytes: int = Field(sa_column=Column(BigInteger, nullable=False))
    checksum_sha256: str = Field(sa_column=Column(String(64), nullable=False))
    extracted_text: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    is_archived: bool = Field(default=False, nullable=False, sa_column_kwargs={"server_default": text("false")})
    uploaded_at: datetime = created_at_field()
