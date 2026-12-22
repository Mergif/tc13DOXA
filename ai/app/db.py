"""Database access (SQLAlchemy 2 + pgvector). The AI service owns the tables of the `ai` schema, nothing else.

DATABASE_URL in .env:
  local Docker : postgresql+psycopg://doxa:doxa@localhost:5433/doxa
  Neon         : postgresql+psycopg://user:password@ep-xxx.neon.tech/dbname?sslmode=require
"""
import os
from contextlib import contextmanager
from datetime import datetime, timezone

from dotenv import load_dotenv
from pgvector.sqlalchemy import Vector
from sqlalchemy import Computed, DateTime, ForeignKey, Index, Integer, String, Text, create_engine, text
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

load_dotenv()

SCHEMA = "ai"
EMBED_DIM = int(os.getenv("EMBED_DIM", "768"))  # multilingual-e5-base


class DBNotConfigured(RuntimeError):
    """DATABASE_URL is not set."""


class Base(DeclarativeBase):
    pass


class CVProfileRow(Base):
    """One CV: the checked profile (as JSONB) + what code computed. Name and city never go to the LLM."""

    __tablename__ = "cv_profile"
    __table_args__ = {"schema": SCHEMA}

    cv_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    language: Mapped[str] = mapped_column(String(2), default="fr")
    as_of: Mapped[str] = mapped_column(String(10), default="")
    profile: Mapped[dict] = mapped_column(JSONB)
    experience_months: Mapped[dict] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class CVChunk(Base):
    """One searchable piece of a profile: an experience, a project, a degree, a training, a skill, a language..."""

    __tablename__ = "cv_chunk"
    __table_args__ = (
        Index("cv_chunk_embedding_hnsw", "embedding", postgresql_using="hnsw",
              postgresql_ops={"embedding": "vector_cosine_ops"}),
        Index("cv_chunk_tsv_gin", "tsv", postgresql_using="gin"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cv_id: Mapped[str] = mapped_column(ForeignKey(f"{SCHEMA}.cv_profile.cv_id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(String(16))     # e1, p2, d1, t1, s5, l1, h0: stable inside one CV
    section: Mapped[str] = mapped_column(String(16))     # experiences, projects, education, trainings, skills, languages, headline
    kind: Mapped[str] = mapped_column(String(16))        # job, internship, ..., academic, course, tool, fluent, ...
    months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text: Mapped[str] = mapped_column(Text)               # what is embedded and shown
    quote: Mapped[str] = mapped_column(Text, default="")  # exact words of the CV: the highlight
    embedding = mapped_column(Vector(EMBED_DIM))
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('simple', text || ' ' || quote)", persisted=True))


class AssessorProfileRow(Base):
    """What an operational assessor can evaluate, and when they cannot (the backend has no such data).
    assessor_id = the backend user id. Edited by the assessor or the evaluation coordinator, through the backend."""

    __tablename__ = "assessor_profile"
    __table_args__ = {"schema": SCHEMA}

    assessor_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    skills: Mapped[list] = mapped_column(JSONB, default=list)          # ["Négociation", "Excel", ...]
    description: Mapped[str] = mapped_column(Text, default="")         # free text: background, domains
    languages: Mapped[list] = mapped_column(JSONB, default=list)       # ["français", "anglais"]
    unavailable: Mapped[list] = mapped_column(JSONB, default=list)     # [{"start", "end", "reason"}] ISO datetimes
    updated_by: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class AssessorSkillRow(Base):
    """One embedded piece of an assessor profile (a skill, a language, the description): matched to rubric criteria."""

    __tablename__ = "assessor_skill"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    assessor_id: Mapped[str] = mapped_column(
        ForeignKey(f"{SCHEMA}.assessor_profile.assessor_id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))        # skill, language, description
    text: Mapped[str] = mapped_column(Text)
    embedding = mapped_column(Vector(EMBED_DIM))


_engine = None


def database_configured() -> bool:
    return bool(os.getenv("DATABASE_URL"))


def get_engine():
    global _engine
    if _engine is None:
        url = os.getenv("DATABASE_URL")
        if not url:
            raise DBNotConfigured("DATABASE_URL is not set (see .env.example)")
        _engine = create_engine(url, pool_pre_ping=True)
    return _engine


def init_db() -> None:
    """Create the extension, the `ai` schema and its tables (idempotent)."""
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}"))
    Base.metadata.create_all(engine)


@contextmanager
def session():
    with Session(get_engine()) as s:
        yield s
