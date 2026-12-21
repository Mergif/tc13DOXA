"""The database itself refuses invalid data (docs/database-testing.md §2)."""

from datetime import timedelta

import pytest
from sqlalchemy import text, update
from sqlalchemy.exc import IntegrityError

from app.models import (
    Application,
    ApplicationStatusHistory,
    CandidateProfile,
    Evaluation,
    JobPosting,
    JobProfile,
    Notification,
    RecruitmentRequest,
    RecruitmentRequestStatus,
    RecruitmentStrategy,
    ScreeningReview,
)
from app.models.enums import (
    ApplicationStatus,
    DocumentType,
    EducationLevel,
    EvaluationRecommendation,
    EvaluationStatus,
    HiringDecision,
    InterviewMode,
    JobPostingStatus,
    JobProfileStatus,
    NotificationType,
    RecruitmentStrategyStatus,
    RequestReason,
    ScreeningResult,
)
from app.models.user import UserRole
from tests.conftest import now


def refused(session, action):
    """Run ``action`` inside a savepoint and assert the database refuses it."""
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            action()
            session.flush()


# --------------------------------------------------------------------------- #
# Happy path
# --------------------------------------------------------------------------- #
def test_full_chain_accepts_an_application(session, make):
    application = make.application()
    history = make.add(ApplicationStatusHistory(
        application_id=application.id, from_status=None, to_status=ApplicationStatus.SUBMITTED,
        changed_by=None,
    ))
    assert application.status == ApplicationStatus.SUBMITTED
    assert history.id is not None


def test_six_roles_only(session):
    roles = session.execute(text("SELECT enum_range(NULL::userrole)::text")).scalar_one()
    assert roles == "{MANAGER,RECRUITER,HR_DIRECTOR,OPERATIONAL_EVALUATOR,CANDIDATE,INTERNAL_EVALUATOR}"
    assert {r.name for r in UserRole} == {
        "MANAGER", "RECRUITER", "HR_DIRECTOR", "OPERATIONAL_EVALUATOR", "CANDIDATE", "INTERNAL_EVALUATOR",
    }


# --------------------------------------------------------------------------- #
# Users and candidates
# --------------------------------------------------------------------------- #
def test_uppercase_email_refused(session, make):
    refused(session, lambda: make.user(UserRole.RECRUITER).__setattr__("email", "Upper@Test.local"))


def test_candidate_with_department_refused(session, make):
    refused(session, lambda: make.user(UserRole.CANDIDATE, department="Finance"))


def test_one_profile_per_user(session, make):
    profile = make.candidate()
    refused(session, lambda: session.add(CandidateProfile(user_id=profile.user_id, location="Oran")))


@pytest.mark.parametrize("field, value", [
    ("linkedin_url", "http://evil.example.com/me"),
    ("portfolio_url", "ftp://example.com"),
    ("years_of_experience", 99),
])
def test_candidate_profile_checks(session, make, field, value):
    profile = make.candidate()
    refused(session, lambda: setattr(profile, field, value))


def test_valid_linkedin_url_accepted(session, make):
    profile = make.candidate()
    profile.linkedin_url = "https://www.linkedin.com/in/sarah"
    session.flush()


@pytest.mark.parametrize("field, value", [
    ("size_bytes", 0),
    ("size_bytes", 10 * 1024 * 1024 + 1),
    ("mime_type", "application/x-msdownload"),
    ("checksum_sha256", "not-a-checksum"),
])
def test_document_checks(session, make, field, value):
    candidate = make.candidate()
    refused(session, lambda: make.document(candidate, **{field: value}))


def test_duplicate_storage_key_refused(session, make):
    candidate = make.candidate()
    doc = make.document(candidate)
    refused(session, lambda: make.document(candidate, storage_key=doc.storage_key))


# --------------------------------------------------------------------------- #
# Recruitment chain
# --------------------------------------------------------------------------- #
def test_request_needs_skills(session, make):
    request = make.approved_request()
    refused(session, lambda: setattr(request, "required_skills", []))


def test_rejected_request_needs_comment(session, make):
    request = make.approved_request()
    refused(session, lambda: setattr(request, "status", RecruitmentRequestStatus.REJECTED))


def test_profile_for_pending_request_refused_by_trigger(session, make):
    request = make.approved_request()
    session.execute(update(RecruitmentRequest).where(RecruitmentRequest.id == request.id).values(
        status=RecruitmentRequestStatus.PENDING))
    refused(session, lambda: make.validated_profile(request))


def test_two_validated_profiles_refused(session, make):
    profile = make.validated_profile()
    refused(session, lambda: make.add(JobProfile(
        recruitment_request_id=profile.recruitment_request_id, version=2, title="v2", description="d",
        required_skills=[{"name": "SQL"}], required_education_level=EducationLevel.MASTER,
        status=JobProfileStatus.VALIDATED, created_by=profile.created_by,
        validated_by=profile.validated_by, validated_at=now(),
    )))


def test_validated_profile_needs_validator(session, make):
    profile = make.validated_profile()
    refused(session, lambda: setattr(profile, "validated_by", None))


def test_rubric_needs_author(session, make):
    profile = make.validated_profile()
    refused(session, lambda: setattr(profile, "evaluation_rubric", [{"criterion": "SQL", "weight": 50}]))


def test_strategy_for_unvalidated_profile_refused_by_trigger(session, make):
    profile = make.validated_profile()
    session.execute(update(JobProfile).where(JobProfile.id == profile.id).values(status=JobProfileStatus.ARCHIVED))
    refused(session, lambda: make.approved_strategy(profile))


def test_posting_with_strategy_of_other_profile_refused(session, make):
    strategy = make.approved_strategy()
    other_profile = make.validated_profile()
    refused(session, lambda: make.posting(strategy, job_profile_id=other_profile.id))


def test_publish_with_unapproved_strategy_refused_by_trigger(session, make):
    strategy = make.approved_strategy()
    session.execute(update(RecruitmentStrategy).where(RecruitmentStrategy.id == strategy.id).values(
        status=RecruitmentStrategyStatus.ARCHIVED))
    refused(session, lambda: make.posting(strategy))


def test_publish_with_past_deadline_refused_by_trigger(session, make):
    refused(session, lambda: make.posting(
        published_at=now() - timedelta(days=10), application_deadline=now() - timedelta(days=1)))


def test_posting_must_require_cv(session, make):
    refused(session, lambda: make.posting(required_document_types=["COVER_LETTER"]))


# --------------------------------------------------------------------------- #
# Applications
# --------------------------------------------------------------------------- #
def test_duplicate_application_refused(session, make):
    application = make.application()
    cv2 = make.document(session.get(CandidateProfile, application.candidate_id))
    refused(session, lambda: make.add(Application(
        job_posting_id=application.job_posting_id, candidate_id=application.candidate_id, cv_document_id=cv2.id)))


def test_cv_of_another_candidate_refused(session, make):
    posting = make.posting()
    other_cv = make.document(make.candidate())
    refused(session, lambda: make.application(posting=posting, candidate=make.candidate(), cv=other_cv))


def test_application_on_draft_posting_refused_by_trigger(session, make):
    posting = make.posting(status=JobPostingStatus.DRAFT)
    refused(session, lambda: make.application(posting=posting))


def test_application_after_deadline_refused_by_trigger(session, make):
    posting = make.posting()
    session.execute(update(JobPosting).where(JobPosting.id == posting.id).values(
        published_at=now() - timedelta(days=10), application_deadline=now() - timedelta(seconds=1)))
    refused(session, lambda: make.application(posting=posting))


def test_supporting_document_on_another_candidates_application_refused(session, make):
    application = make.application()
    intruder = make.candidate()
    refused(session, lambda: make.document(
        intruder, document_type=DocumentType.DIPLOMA, application_id=application.id))


def test_supporting_document_cannot_be_a_cv(session, make):
    application = make.application()
    candidate = session.get(CandidateProfile, application.candidate_id)
    refused(session, lambda: make.document(candidate, document_type=DocumentType.CV, application_id=application.id))


def test_supporting_document_accepted(session, make):
    application = make.application()
    candidate = session.get(CandidateProfile, application.candidate_id)
    make.document(candidate, document_type=DocumentType.DIPLOMA, application_id=application.id)


def test_pending_decision_needs_recruiter_summary(session, make):
    application = make.application()
    refused(session, lambda: setattr(application, "status", ApplicationStatus.PENDING_DECISION))


def _ready_for_decision(make):
    application = make.application(status=ApplicationStatus.PENDING_DECISION, recruiter_summary="Strong SQL")
    return application, make.user(UserRole.MANAGER), make.user(UserRole.HR_DIRECTOR)


def _decide(application, hrd, status):
    application.status = status
    application.decided_by = hrd.id
    application.decided_at = now()


def _manager(application, manager, decision):
    application.manager_decision = decision
    application.manager_decision_by = manager.id
    application.manager_decision_at = now()


def test_accept_without_manager_refused(session, make):
    application, _manager_user, hrd = _ready_for_decision(make)
    refused(session, lambda: _decide(application, hrd, ApplicationStatus.ACCEPTED))


def test_accept_when_manager_rejects_refused(session, make):
    application, manager, hrd = _ready_for_decision(make)
    _manager(application, manager, HiringDecision.REJECT)
    session.flush()
    refused(session, lambda: _decide(application, hrd, ApplicationStatus.ACCEPTED))


def test_final_reject_when_manager_selects_refused(session, make):
    application, manager, hrd = _ready_for_decision(make)
    _manager(application, manager, HiringDecision.SELECT)
    session.flush()
    refused(session, lambda: _decide(application, hrd, ApplicationStatus.REJECTED))


def test_accept_when_both_agree(session, make):
    application, manager, hrd = _ready_for_decision(make)
    _manager(application, manager, HiringDecision.SELECT)
    _decide(application, hrd, ApplicationStatus.ACCEPTED)
    session.flush()


def test_manager_decision_needs_author(session, make):
    application, _m, _h = _ready_for_decision(make)
    refused(session, lambda: setattr(application, "manager_decision", HiringDecision.SELECT))


@pytest.mark.parametrize("result, score, comments", [
    (ScreeningResult.REJECT, 30, None),
    (ScreeningResult.REJECT, 30, "   "),
    (ScreeningResult.SHORTLIST, None, "good"),
    (ScreeningResult.SHORTLIST, 101, "good"),
])
def test_screening_checks(session, make, result, score, comments):
    application = make.application()
    reviewer = make.user(UserRole.RECRUITER)
    refused(session, lambda: make.add(ScreeningReview(
        application_id=application.id, reviewer_id=reviewer.id, result=result, score=score, comments=comments)))


def test_history_requires_real_change(session, make):
    application = make.application()
    refused(session, lambda: make.add(ApplicationStatusHistory(
        application_id=application.id, from_status=ApplicationStatus.SUBMITTED, to_status=ApplicationStatus.SUBMITTED)))


def test_first_history_row_must_be_submitted(session, make):
    application = make.application()
    refused(session, lambda: make.add(ApplicationStatusHistory(
        application_id=application.id, from_status=None, to_status=ApplicationStatus.SHORTLISTED)))


# --------------------------------------------------------------------------- #
# Interviews and evaluations
# --------------------------------------------------------------------------- #
def test_interview_end_before_start_refused(session, make):
    start = now() + timedelta(days=1)
    refused(session, lambda: make.interview(scheduled_start=start, scheduled_end=start))


def test_in_person_interview_needs_location(session, make):
    refused(session, lambda: make.interview(interview_mode=InterviewMode.IN_PERSON))


def test_video_interview_needs_https_link(session, make):
    refused(session, lambda: make.interview(interview_mode=InterviewMode.VIDEO, meeting_link="http://meet.example.com/x"))


def test_same_round_twice_refused(session, make):
    interview = make.interview()
    application = session.get(Application, interview.application_id)
    refused(session, lambda: make.interview(application=application))


def _evaluation(make, interview, evaluator, **kw):
    return make.add(Evaluation(
        interview_id=interview.id, evaluator_id=evaluator.id,
        assigned_by=interview.scheduled_by, **kw))


def test_evaluator_assigned_twice_refused(session, make):
    interview = make.interview()
    evaluator = make.user(UserRole.OPERATIONAL_EVALUATOR)
    _evaluation(make, interview, evaluator)
    refused(session, lambda: _evaluation(make, interview, evaluator))


def test_submitted_evaluation_must_be_complete(session, make):
    interview = make.interview()
    evaluator = make.user(UserRole.OPERATIONAL_EVALUATOR)
    refused(session, lambda: _evaluation(make, interview, evaluator, status=EvaluationStatus.SUBMITTED,
                                         overall_score=70, submitted_at=now()))


def test_pending_evaluation_must_be_empty(session, make):
    interview = make.interview()
    evaluator = make.user(UserRole.OPERATIONAL_EVALUATOR)
    refused(session, lambda: _evaluation(make, interview, evaluator, overall_score=70))


def test_complete_evaluation_accepted(session, make):
    interview = make.interview()
    evaluator = make.user(UserRole.OPERATIONAL_EVALUATOR)
    _evaluation(make, interview, evaluator, status=EvaluationStatus.SUBMITTED, overall_score=70,
                recommendation=EvaluationRecommendation.HIRE, submitted_at=now(),
                criteria_scores=[{"criterion": "SQL", "score": 4}])


# --------------------------------------------------------------------------- #
# Notifications
# --------------------------------------------------------------------------- #
def test_notification_single_target(session, make):
    interview = make.interview()
    recipient = make.user(UserRole.RECRUITER)
    refused(session, lambda: make.add(Notification(
        recipient_id=recipient.id, notification_type=NotificationType.INTERVIEW_SCHEDULED,
        title="t", message="m", application_id=interview.application_id, interview_id=interview.id)))


def test_unused_enum_import_guard():
    # Keeps the import list honest if enums are renamed.
    assert RequestReason.NEW_POSITION.name == "NEW_POSITION"
