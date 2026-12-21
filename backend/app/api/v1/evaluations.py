"""Evaluation rubric, evaluation forms (step 7), recruiter summary (step 8) and final
decision (step 9). Adapted from Khadidja's version:

* her evaluation forms/criteria -> the manager's rubric on the posting (spec: the manager
  "prepares the evaluation rubric");
* her final_decisions table -> the decision columns of ``applications``: the manager gives
  their position, then the HR Director records the final decision, which must match it
  (spec: "Both must approve the final decision").
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from app.core.dependencies import CurrentUser, SessionDep, require_permission
from app.models import Application, CandidateProfile, Evaluation, Interview, JobPosting, RecruitmentRequest
from app.models.base import utcnow
from app.models.enums import ApplicationStatus as S
from app.models.enums import EvaluationStatus, HiringDecision, InterviewStatus, JobPostingStatus
from app.models.enums import NotificationType as NT
from app.models.user import Permission, User, UserRole
from app.schemas.application import ApplicationStaffRead, DecisionCreate, ForwardCreate
from app.schemas.evaluation import (
    EvaluationCreate,
    EvaluationRead,
    EvaluationSummaryRead,
    RubricCriterion,
    RubricRead,
    RubricUpdate,
)
from app.services.applications import change_status, get_visible, refresh_after_interviews, require_manager_of
from app.services.errors import Conflict, Forbidden, NotFound, Unprocessable
from app.services.notifications import notify, users_with_role

router = APIRouter(tags=["evaluations"])

EvaluatorUser = Annotated[User, Depends(require_permission(Permission.EVALUATION_SUBMIT))]
Forwarder = Annotated[User, Depends(require_permission(Permission.SHORTLIST_SUBMIT))]
DecisionMaker = Annotated[User, Depends(require_permission(Permission.DECISION_MAKE))]


# --------------------------------------------------------------------------- #
# Rubric (manager)
# --------------------------------------------------------------------------- #
def _rubric_locked(session: Session, posting_id: UUID) -> bool:
    return session.exec(
        select(Evaluation.id).join(Interview, Interview.id == Evaluation.interview_id)
        .join(Application, Application.id == Interview.application_id)
        .where(Application.job_posting_id == posting_id, Evaluation.status == EvaluationStatus.SUBMITTED)
    ).first() is not None


def _rubric(session: Session, posting: JobPosting) -> RubricRead:
    return RubricRead(posting_id=posting.id, criteria=posting.evaluation_rubric, prepared_by=posting.rubric_prepared_by,
                      prepared_at=posting.rubric_prepared_at, locked=_rubric_locked(session, posting.id))


@router.get("/postings/{posting_id}/rubric", response_model=RubricRead)
def read_rubric(posting_id: UUID, session: SessionDep, user: CurrentUser):
    if user.role == UserRole.CANDIDATE:
        raise Forbidden("Not enough permissions")
    posting = session.get(JobPosting, posting_id)
    if posting is None:
        raise NotFound("Job posting not found")
    return _rubric(session, posting)


@router.put("/postings/{posting_id}/rubric", response_model=RubricRead)
def prepare_rubric(posting_id: UUID, data: RubricUpdate, session: SessionDep, user: CurrentUser):
    """The manager who requested the recruitment prepares the evaluation rubric.
    It can be changed until the first evaluation is submitted, so every candidate is scored on the same grid."""
    posting = session.exec(select(JobPosting).where(JobPosting.id == posting_id).with_for_update()).first()
    if posting is None:
        raise NotFound("Job posting not found")
    request = session.get(RecruitmentRequest, posting.recruitment_request_id)
    if user.role != UserRole.MANAGER or request.requested_by != user.id:
        raise Forbidden("Only the manager who requested this recruitment prepares the rubric")
    if posting.status in (JobPostingStatus.CANCELLED, JobPostingStatus.CLOSED):
        raise Conflict(f"This posting is {posting.status.value}")
    if _rubric_locked(session, posting.id):
        raise Conflict("Evaluations were already submitted with this rubric; it can no longer change")
    posting.evaluation_rubric = [c.model_dump() for c in data.criteria]
    posting.rubric_prepared_by, posting.rubric_prepared_at = user.id, utcnow()
    session.commit()
    session.refresh(posting)
    return _rubric(session, posting)


# --------------------------------------------------------------------------- #
# Evaluation forms (operational evaluators)
# --------------------------------------------------------------------------- #
@router.get("/evaluations/me", response_model=list[EvaluationRead])
def my_evaluations(session: SessionDep, user: EvaluatorUser):
    return session.exec(select(Evaluation).where(Evaluation.evaluator_id == user.id)
                        .order_by(Evaluation.assigned_at.desc())).all()


@router.post("/evaluations", response_model=EvaluationRead)
def submit_evaluation(data: EvaluationCreate, session: SessionDep, user: EvaluatorUser):
    evaluation = session.exec(select(Evaluation).where(
        Evaluation.interview_id == data.interview_id, Evaluation.evaluator_id == user.id).with_for_update()).first()
    if evaluation is None or evaluation.status == EvaluationStatus.CANCELLED:
        raise Forbidden("You are not assigned to this interview")
    if evaluation.status == EvaluationStatus.SUBMITTED:
        raise Conflict("Evaluation already submitted")
    interview = session.get(Interview, data.interview_id)
    if interview.status != InterviewStatus.COMPLETED:
        raise Conflict("The interview must be completed before the evaluation")
    application = session.exec(select(Application).where(Application.id == interview.application_id)
                               .with_for_update()).one()
    rubric = session.get(JobPosting, application.job_posting_id).evaluation_rubric
    if not rubric:
        raise Conflict("The manager has not prepared the evaluation rubric yet")
    weights = {c["criterion"].lower(): c["weight"] for c in rubric}
    scored = {c.criterion.lower(): c for c in data.criteria}
    if len(scored) != len(data.criteria):
        raise Unprocessable("Duplicate criterion scores are not allowed")
    if set(scored) != set(weights):
        raise Unprocessable("Score exactly the rubric criteria: " + ", ".join(c["criterion"] for c in rubric))

    evaluation.criteria_scores = [{"criterion": c["criterion"], "weight": c["weight"],
                                   "score": scored[c["criterion"].lower()].score,
                                   "comment": scored[c["criterion"].lower()].comment} for c in rubric]
    evaluation.overall_score = round(sum(s.score / 5 * weights[k] for k, s in scored.items()))  # 0-100
    evaluation.recommendation, evaluation.comments = data.recommendation, data.comments
    evaluation.status, evaluation.submitted_at = EvaluationStatus.SUBMITTED, utcnow()
    evaluation.updated_at = evaluation.submitted_at
    session.flush()
    refresh_after_interviews(session, application, user)
    notify(session, [session.get(User, interview.scheduled_by)], NT.EVALUATION_SUBMITTED, "Evaluation submitted",
           f"{user.full_name} submitted an evaluation (score {evaluation.overall_score}/100).",
           interview_id=interview.id)
    session.commit()
    session.refresh(evaluation)
    return evaluation


@router.get("/applications/{application_id}/evaluation-summary", response_model=EvaluationSummaryRead)
def evaluation_summary(application_id: UUID, session: SessionDep, user: CurrentUser):
    if not (user.can(Permission.EVALUATION_VIEW_ALL) or user.can(Permission.EVALUATION_VIEW_ASSIGNED)) \
            or user.role == UserRole.OPERATIONAL_EVALUATOR:
        raise Forbidden("Not enough permissions")
    application = get_visible(session, user, application_id)
    evaluations = session.exec(
        select(Evaluation).join(Interview, Interview.id == Evaluation.interview_id)
        .where(Interview.application_id == application.id, Evaluation.status == EvaluationStatus.SUBMITTED)
        .order_by(Evaluation.submitted_at)).all()
    scores = [e.overall_score for e in evaluations]
    rubric = session.get(JobPosting, application.job_posting_id).evaluation_rubric
    return EvaluationSummaryRead(
        application_id=application.id, rubric=[RubricCriterion(**c) for c in rubric] if rubric else None,
        evaluation_count=len(evaluations), average_score=round(sum(scores) / len(scores), 1) if scores else None,
        evaluations=evaluations)


# --------------------------------------------------------------------------- #
# Step 8: the recruiter forwards the summary to HR and the manager
# --------------------------------------------------------------------------- #
def _manager_of(session: Session, application: Application) -> User:
    posting = session.get(JobPosting, application.job_posting_id)
    return session.get(User, session.get(RecruitmentRequest, posting.recruitment_request_id).requested_by)


@router.post("/applications/{application_id}/forward", response_model=ApplicationStaffRead)
def forward_to_hr(application_id: UUID, data: ForwardCreate, session: SessionDep, user: Forwarder):
    application = get_visible(session, user, application_id, for_update=True)
    if application.status != S.INTERVIEW_COMPLETED:
        raise Conflict(f"Only an application whose evaluations are complete can be forwarded ({application.status.value})")
    application.recruiter_summary = data.summary
    change_status(session, application, S.PENDING_DECISION, user, "Summary sent to HR")
    notify(session, [*users_with_role(session, UserRole.HR_DIRECTOR), _manager_of(session, application)],
           NT.APPLICATIONS_FORWARDED_TO_HR, "Candidate ready for decision",
           "The recruiter sent the summary and evaluations. The manager's position, then HR's decision, are needed.",
           application_id=application.id)
    session.commit()
    session.refresh(application)
    return application


# --------------------------------------------------------------------------- #
# Step 9: manager's position, then HR's final decision (both must agree)
# --------------------------------------------------------------------------- #
@router.post("/applications/{application_id}/manager-decision", response_model=ApplicationStaffRead)
def manager_decision(application_id: UUID, data: DecisionCreate, session: SessionDep, user: CurrentUser):
    application = get_visible(session, user, application_id, for_update=True)
    require_manager_of(session, user, application)
    if application.status != S.PENDING_DECISION:
        raise Conflict(f"This application is not waiting for a decision ({application.status.value})")
    application.manager_decision, application.manager_comment = data.decision, data.comment
    application.manager_decision_by, application.manager_decision_at = user.id, utcnow()
    application.updated_at = application.manager_decision_at
    notify(session, users_with_role(session, UserRole.HR_DIRECTOR), NT.MANAGER_DECISION_RECORDED,
           "Manager's position recorded", f"{user.full_name}: {data.decision.value}. {data.comment or ''}".strip(),
           application_id=application.id)
    session.commit()
    session.refresh(application)
    return application


@router.post("/applications/{application_id}/decision", response_model=ApplicationStaffRead)
def final_decision(application_id: UUID, data: DecisionCreate, session: SessionDep, user: DecisionMaker):
    """The HR Director records the decision approved by both parties. If they disagree, nothing is
    recorded: they discuss, or ask for an additional evaluation (POST /interviews)."""
    application = get_visible(session, user, application_id, for_update=True)
    if application.status != S.PENDING_DECISION:
        raise Conflict(f"This application is not waiting for a decision ({application.status.value})")
    if application.manager_decision is None:
        raise Conflict("The manager has not given their position yet")
    if application.manager_decision != data.decision:
        raise Conflict(f"The manager's position is '{application.manager_decision.value}': both must agree. "
                       "Discuss it, or schedule an additional evaluation.")
    application.decided_by, application.decided_at, application.decision_comment = user.id, utcnow(), data.comment
    accepted = data.decision == HiringDecision.SELECT
    change_status(session, application, S.ACCEPTED if accepted else S.REJECTED, user, data.comment)
    candidate = session.get(User, session.get(CandidateProfile, application.candidate_id).user_id)
    notify(session, [candidate], NT.FINAL_DECISION, "Decision on your application",
           "Congratulations, your application is accepted. HR will contact you." if accepted
           else "Thank you for your time. We will not continue with your application.",
           application_id=application.id)
    notify(session, [_manager_of(session, application), *users_with_role(session, UserRole.RECRUITER)],
           NT.FINAL_DECISION, "Final decision recorded", f"Decision: {data.decision.value}.",
           application_id=application.id)
    session.commit()
    session.refresh(application)
    return application
