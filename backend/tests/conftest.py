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

# Tests never touch the real bucket of .env: files go to a temporary folder.
import tempfile  # noqa: E402

from app.core.config import settings as _settings  # noqa: E402

_settings.STORAGE_BACKEND = "local"
_settings.UPLOAD_DIR = Path(tempfile.mkdtemp(prefix="doxa-test-uploads-"))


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

    def approved_request(self, manager=None, hrd=None, job_request=None):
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
            job_request=job_request,
        ))

    # ---------------------------------------------------------------- postings
    def draft_posting(self, request=None, **kw):
        from app.models import JobPosting
        from app.models.user import UserRole

        request = request or self.approved_request()
        return self.add(JobPosting(recruitment_request_id=request.id, created_by=self.user(UserRole.RECRUITER).id, **kw))

    def version(self, posting=None, ready=True, make_current=True, **kw):
        """A new version of ``posting`` (numbered after the last one), made current by default."""
        from sqlalchemy import func, select

        from app.models import JobPostingVersion
        from app.models.enums import PostingVersionSource
        from app.models.user import UserRole

        posting = posting or self.draft_posting()
        last = self.s.exec(select(func.max(JobPostingVersion.version_no)).where(
            JobPostingVersion.posting_id == posting.id)).one()[0] or 0
        values = dict(
            posting_id=posting.id, version_no=last + 1, source=PostingVersionSource.AI_DRAFT,
            content={"language": "fr", "title": "Analyste de données", "summary": "...", "how_to_apply": "Postulez"},
            title="Analyste de données", language="fr",
            terms={"contract_type": "CDI", "salary_range": "80k", "work_mode": "hybrid", "start_date": "2027-02-01"},
            missing=[] if ready else ["terms: salary_range is missing (placeholder in the text)"], ready=ready,
            tokens=1200, created_by=self.user(UserRole.RECRUITER).id,
        )
        values.update(kw)
        version = self.add(JobPostingVersion(**values))
        if make_current:
            from app.models.enums import JobPostingStatus

            if posting.status == JobPostingStatus.HR_REFUSED:  # revising after an HR refusal
                posting.status, posting.channel_plan_id = JobPostingStatus.DRAFT, None
            posting.current_version_id = version.id
            self.s.flush()
        return version

    def decide(self, obj, decision=None, **kw):
        """Record the recruiter's decision on a version or a channel plan."""
        from app.models.enums import ReviewDecision
        from app.models.user import UserRole

        recruiter = self.user(UserRole.RECRUITER)  # created first: its flush must not write a half decision
        obj.decision = decision or ReviewDecision.APPROVED
        obj.decided_by = recruiter.id
        obj.decided_at = now()
        for key, value in kw.items():
            setattr(obj, key, value)
        self.s.flush()
        return obj

    @staticmethod
    def channel(channel_id="linkedin", selected=True, **kw):
        values = {
            "channel_id": channel_id, "name": channel_id.title(), "type": "professional_network",
            "fit": "high", "reason": "Finance profiles are active there", "recommended": True,
            "ai_caption": f"AI caption for {channel_id}", "selected": selected,
            "final_caption": f"AI caption for {channel_id}", "published_at": None, "external_url": None,
        }
        values.update(kw)
        return values

    def plan(self, version=None, channels=None, **kw):
        from app.models import ChannelPlan
        from app.models.user import UserRole

        if version is None:
            version = self.decide(self.version())
        values = dict(
            posting_version_id=version.id, strategy_note="Professional network first",
            warnings=[], channels=channels or [self.channel("linkedin"), self.channel("emploitic", selected=False)],
            tokens=900, created_by=self.user(UserRole.RECRUITER).id,
        )
        values.update(kw)
        return self.add(ChannelPlan(**values))

    def posting(self, status=None, request=None, application_deadline=None, **kw):
        """A posting walked through the real workflow up to ``status`` (default PUBLISHED).
        Extra keyword arguments are set on the posting while it is still a DRAFT."""
        from app.models.enums import JobPostingStatus as S
        from app.models.user import UserRole

        status = status or S.PUBLISHED
        posting = self.draft_posting(request, **kw)
        if status in (S.DRAFT, S.CANCELLED):
            if status == S.CANCELLED:
                posting.status, posting.closed_at = S.CANCELLED, now()
                self.s.flush()
            return posting
        version = self.decide(self.version(posting))
        plan = self.decide(self.plan(version))
        posting.channel_plan_id, posting.status, posting.submitted_at = plan.id, S.PENDING_HR, now()
        self.s.flush()
        if status == S.PENDING_HR:
            return posting
        hrd = self.user(UserRole.HR_DIRECTOR)
        posting.hr_decided_by, posting.hr_decided_at = hrd.id, now()
        if status == S.HR_REFUSED:
            posting.status, posting.hr_comment = S.HR_REFUSED, "Salary range too vague"
            self.s.flush()
            return posting
        posting.status = S.HR_APPROVED
        self.s.flush()
        if status == S.HR_APPROVED:
            return posting
        posting.status, posting.published_at, posting.published_by = S.PUBLISHED, now(), posting.created_by
        posting.application_deadline = application_deadline or now() + timedelta(days=30)
        self.s.flush()
        if status == S.CLOSED:
            posting.status, posting.closed_at = S.CLOSED, now()
            self.s.flush()
        return posting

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

    # ---------------------------------------------------------------- candidates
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
