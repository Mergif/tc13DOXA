"""Test fixtures.

Tests run against a real PostgreSQL database given by TEST_DATABASE_URL (never
SQLite: the schema relies on enums, JSONB, partial indexes and triggers). The
schema is created with ``alembic upgrade head`` so the real migrations are
tested. Each test runs in a transaction that is rolled back.

    TEST_DATABASE_URL=postgresql://user@host/doxa_test .venv/bin/pytest
"""

import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlmodel import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


def _normalize(url: str) -> str:
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    from dotenv import dotenv_values

    main_url = os.environ.get("DATABASE_URL") or dotenv_values(BACKEND_DIR / ".env").get("DATABASE_URL")
    if main_url and _normalize(main_url) == _normalize(TEST_DATABASE_URL):
        pytest.exit("TEST_DATABASE_URL must not be the main DATABASE_URL", returncode=2)

    env = {**os.environ, "DATABASE_URL": TEST_DATABASE_URL, "DEBUG": "false"}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR, env=env, check=True, capture_output=True,
    )
    eng = create_engine(_normalize(TEST_DATABASE_URL), connect_args={"prepare_threshold": None})
    yield eng
    eng.dispose()


@pytest.fixture()
def session(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    transaction = connection.begin()
    with Session(bind=connection, join_transaction_mode="create_savepoint") as s:
        yield s
    transaction.rollback()
    connection.close()


# --------------------------------------------------------------------------- #
# Factories
# --------------------------------------------------------------------------- #
def now() -> datetime:
    return datetime.now(timezone.utc)


class Factory:
    def __init__(self, session: Session) -> None:
        self.s = session

    def add(self, obj):
        self.s.add(obj)
        self.s.flush()
        return obj

    def user(self, role, **kw):
        from app.models import User

        return self.add(User(
            email=f"{uuid.uuid4().hex[:12]}@test.local",
            first_name="Test", last_name=role.name.title(), role=role,
            hashed_password="x", **kw,
        ))

    def approved_request(self, manager=None, hrd=None):
        from app.models import RecruitmentRequest, RecruitmentRequestStatus, User
        from app.models.enums import RequestReason
        from app.models.user import UserRole

        manager = manager or self.user(UserRole.MANAGER)
        hrd = hrd or self.user(UserRole.HR_DIRECTOR)
        return self.add(RecruitmentRequest(
            title="Data analyst", description="Need", reason=RequestReason.NEW_POSITION,
            responsibilities="Analyse data", required_skills=[{"name": "SQL", "essential": True}],
            department="Finance", number_of_positions=1, requested_by=manager.id,
            status=RecruitmentRequestStatus.APPROVED, reviewed_by=hrd.id, reviewed_at=now(),
        ))

    def validated_profile(self, request=None):
        from app.models import JobProfile
        from app.models.enums import EducationLevel, JobProfileStatus
        from app.models.user import UserRole

        request = request or self.approved_request()
        recruiter = self.user(UserRole.RECRUITER)
        hrd = self.user(UserRole.HR_DIRECTOR)
        return self.add(JobProfile(
            recruitment_request_id=request.id, title="Data analyst", description="Desc",
            required_skills=[{"name": "SQL", "mandatory": True}],
            required_education_level=EducationLevel.BACHELOR, status=JobProfileStatus.VALIDATED,
            created_by=recruiter.id, validated_by=hrd.id, validated_at=now(),
        ))

    def approved_strategy(self, profile=None):
        from app.models import RecruitmentStrategy
        from app.models.enums import RecruitmentStrategyStatus
        from app.models.user import UserRole

        profile = profile or self.validated_profile()
        return self.add(RecruitmentStrategy(
            job_profile_id=profile.id, sourcing_channels=[{"channel": "INTERNAL", "details": "intranet"}],
            status=RecruitmentStrategyStatus.APPROVED, created_by=self.user(UserRole.RECRUITER).id,
            reviewed_by=self.user(UserRole.HR_DIRECTOR).id, reviewed_at=now(),
        ))

    def posting(self, strategy=None, status=None, **kw):
        from app.models import JobPosting
        from app.models.enums import JobPostingStatus
        from app.models.user import UserRole

        strategy = strategy or self.approved_strategy()
        status = status or JobPostingStatus.PUBLISHED
        recruiter = self.user(UserRole.RECRUITER)
        published = status in (JobPostingStatus.PUBLISHED, JobPostingStatus.CLOSED)
        values = dict(
            job_profile_id=strategy.job_profile_id, recruitment_strategy_id=strategy.id,
            title="Data analyst", public_description="Join us", status=status,
            application_deadline=now() + timedelta(days=30),
            published_at=now() if published else None, published_by=recruiter.id if published else None,
            created_by=recruiter.id,
        )
        values.update(kw)
        return self.add(JobPosting(**values))

    def candidate(self):
        from app.models import CandidateProfile
        from app.models.user import UserRole

        user = self.user(UserRole.CANDIDATE)
        return self.add(CandidateProfile(user_id=user.id, location="Algiers"))

    def document(self, candidate, document_type=None, **kw):
        from app.models import CandidateDocument
        from app.models.enums import DocumentType

        values = dict(
            candidate_id=candidate.id, document_type=document_type or DocumentType.CV,
            original_filename="cv.pdf", storage_key=f"candidates/{candidate.id}/{uuid.uuid4()}.pdf",
            mime_type="application/pdf", size_bytes=1000, checksum_sha256="a" * 64,
        )
        values.update(kw)
        return self.add(CandidateDocument(**values))

    def application(self, posting=None, candidate=None, cv=None, **kw):
        from app.models import Application

        posting = posting or self.posting()
        candidate = candidate or self.candidate()
        cv = cv or self.document(candidate)
        return self.add(Application(job_posting_id=posting.id, candidate_id=candidate.id, cv_document_id=cv.id, **kw))

    def interview(self, application=None, **kw):
        from app.models import Interview
        from app.models.enums import InterviewMode, InterviewType
        from app.models.user import UserRole

        application = application or self.application()
        start = now() + timedelta(days=2)
        values = dict(
            application_id=application.id, interview_type=InterviewType.INTERVIEW,
            interview_mode=InterviewMode.PHONE, scheduled_start=start, scheduled_end=start + timedelta(hours=1),
            scheduled_by=self.user(UserRole.INTERNAL_EVALUATOR).id,
        )
        values.update(kw)
        return self.add(Interview(**values))


@pytest.fixture()
def make(session: Session) -> Factory:
    return Factory(session)
