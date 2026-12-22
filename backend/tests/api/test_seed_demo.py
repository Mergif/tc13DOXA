"""The demo seed runs through every database rule and can be run twice.

The AI service is the fake one of the API tests: the real seed takes its posting
text and captions from the real AI service (--with-ai)."""

import pytest
from sqlalchemy import text
from sqlmodel import SQLModel, func, select

from app.database.seed_demo import seed_demo
from app.integrations.ai_client import AIServiceError
from app.models import (
    Application,
    ApplicationStatusHistory,
    CandidateDocument,
    Evaluation,
    Interview,
    JobPosting,
    RecruitmentRequest,
    ScreeningReview,
)
from app.models.enums import ApplicationStatus, JobPostingStatus
from app.models.recruitment import RecruitmentRequestStatus


@pytest.fixture(autouse=True)
def empty_tables(session):
    """Start from empty tables. Inside the test transaction: rolled back afterwards, nothing is really deleted."""
    names = ", ".join(t.name for t in SQLModel.metadata.sorted_tables)
    session.exec(text(f"TRUNCATE {names} CASCADE"))


def count(session, model, *where):
    return session.exec(select(func.count()).select_from(model).where(*where)).one()


def test_without_ai_adds_users_requests_candidates_only(session):
    report = seed_demo(session, None)
    assert report["stopped"] is None and report["steps"] == []
    assert report["recruitment_requests"] == 5 and report["candidate_profiles"] == 6
    statuses = {r.title: r.status for r in session.exec(select(RecruitmentRequest)).all()}
    assert statuses["Data Analyst"] == RecruitmentRequestStatus.APPROVED
    assert statuses["Full-Stack Developer"] == RecruitmentRequestStatus.PENDING
    assert statuses["Sales Representative"] == RecruitmentRequestStatus.NEEDS_CLARIFICATION
    assert count(session, JobPosting) == 0 and count(session, Application) == 0


def test_with_ai_publishes_and_fills_every_stage(session, ai):
    report = seed_demo(session, ai)
    assert report["stopped"] is None, report["stopped"]
    assert report["steps"][-3:] == ["published (deadline in 45 days)", "evaluation rubric prepared by the manager",
                                    "3 AI interview proposals for the shortlisted candidate"]
    assert [c[0] for c in ai.calls] == ["draft", "channels", *["put_profile"] * 8, "suggest"]
    assert report["assessor_profiles"] == 8 and len(ai.profiles) == 8
    shortlisted = session.exec(select(Application).where(Application.status == ApplicationStatus.SHORTLISTED)).one()
    assert shortlisted.interview_proposals["status"] == "ready"

    posting = session.exec(select(JobPosting)).one()
    assert posting.status == JobPostingStatus.PUBLISHED and posting.evaluation_rubric
    statuses = sorted(a.status.name for a in session.exec(select(Application)).all())
    assert statuses == sorted(["SUBMITTED", "UNDER_REVIEW", "REJECTED", "SHORTLISTED",
                               "INTERVIEW_SCHEDULED", "PENDING_DECISION"])
    # every application's history ends at its current status
    for app in session.exec(select(Application)).all():
        last = session.exec(select(ApplicationStatusHistory).where(ApplicationStatusHistory.application_id == app.id)
                            .order_by(ApplicationStatusHistory.changed_at.desc())).first()
        assert last.to_status == app.status
    assert count(session, ScreeningReview) == 5 and count(session, Interview) == 2 and count(session, Evaluation) == 4
    assert count(session, CandidateDocument) == 12  # 6 CVs + 6 cover letters
    decided = session.exec(select(Application).where(Application.status == ApplicationStatus.PENDING_DECISION)).one()
    assert decided.recruiter_summary and decided.manager_decision is not None and decided.decided_by is None


def test_running_twice_adds_nothing(session, ai):
    seed_demo(session, ai)
    again = seed_demo(session, ai)
    assert again["stopped"] is None and again["steps"] == []
    assert all(v == 0 for k, v in again.items() if k not in ("steps", "stopped"))
    assert len(ai.calls) == 11  # the AI was not called again (draft, channels, 8 profiles, proposals)


def test_ai_down_keeps_the_rest_and_resumes_later(session, ai):
    ai.error = AIServiceError(503, "AI service unreachable")
    report = seed_demo(session, ai)
    assert "unreachable" in report["stopped"]
    assert count(session, RecruitmentRequest) == 5          # phase without AI was kept
    posting = session.exec(select(JobPosting)).one()          # created, waiting for its draft
    assert posting.status == JobPostingStatus.DRAFT and posting.current_version_id is None

    ai.error = None
    report = seed_demo(session, ai)
    assert report["stopped"] is None and report["steps"][0] == "AI draft saved as version 1"
    assert count(session, Application) == 6


def test_incomplete_ai_draft_stops_for_the_recruiter(session, ai):
    ai.draft["missing"], ai.draft["ready"] = ["salary range"], False
    report = seed_demo(session, ai)
    assert "salary range" in report["stopped"]
    assert session.exec(select(JobPosting)).one().status == JobPostingStatus.DRAFT
    assert count(session, Application) == 0
