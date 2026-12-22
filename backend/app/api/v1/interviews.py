"""Interviews, tests and role-plays (spec step 7). Adapted from Khadidja's version.

Evaluators are users with the OPERATIONAL_EVALUATOR role; assigning one to an interview
creates their PENDING row in ``evaluations`` (no separate evaluators table). Busy slots
are read from existing interviews (no availability table within the 13-table limit)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy import func
from sqlmodel import Session, select

from app.core.dependencies import CurrentUser, SessionDep, require_permission
from app.integrations.ai_client import AIClient, get_ai_client
from app.models import Application, CandidateProfile, Evaluation, Interview, JobPosting
from app.models.base import utcnow
from app.models.enums import ApplicationStatus as S
from app.models.enums import EvaluationStatus, InterviewStatus as IS, NotificationType as NT
from app.models.user import Permission, User, UserRole
from app.schemas.application import ReasonCreate
from app.schemas.interview import EvaluatorAssignment, EvaluatorRead, InterviewCreate, InterviewRead, RescheduleCreate
from app.services import assessor_proposals
from app.services.ai_jobs import JobRunnerDep
from app.services.applications import ACTIVE_INTERVIEW, change_status, get_visible, refresh_after_interviews
from app.services.errors import Conflict, NotFound, Unprocessable
from app.services.interview_slots import ensure_slot_is_free as _ensure_slot_is_free
from app.services.notifications import notify

router = APIRouter(tags=["interviews"])

Scheduler = Annotated[User, Depends(require_permission(Permission.INTERVIEW_SCHEDULE))]
Respondent = Annotated[User, Depends(require_permission(Permission.INTERVIEW_RESPOND))]
AI = Annotated[AIClient, Depends(get_ai_client)]  # declared unavailability lives in the AI service


def _evaluator_ids(session: Session, interview_id: UUID) -> list[UUID]:
    return list(session.exec(select(Evaluation.evaluator_id).where(
        Evaluation.interview_id == interview_id, Evaluation.status != EvaluationStatus.CANCELLED)).all())


def _read(session: Session, interview: Interview) -> InterviewRead:
    return InterviewRead(**InterviewRead.model_validate(interview).model_dump(exclude={"evaluator_ids"}),
                         evaluator_ids=_evaluator_ids(session, interview.id))


def _candidate_user(session: Session, application: Application) -> User:
    return session.get(User, session.get(CandidateProfile, application.candidate_id).user_id)


def _evaluators(session: Session, ids: list[UUID]) -> list[User]:
    users = session.exec(select(User).where(User.id.in_(ids))).all()
    if len(users) != len(ids):
        raise NotFound("One or more evaluators were not found")
    if any(u.role != UserRole.OPERATIONAL_EVALUATOR or not u.is_active for u in users):
        raise Unprocessable("Evaluators must be active users with the operational evaluator role")
    return list(users)


def _get(session: Session, interview_id: UUID, *, for_update: bool = False) -> Interview:
    query = select(Interview).where(Interview.id == interview_id)
    if for_update:
        query = query.with_for_update().execution_options(populate_existing=True)
    interview = session.exec(query).first()
    if interview is None:
        raise NotFound("Interview not found")
    return interview


def _visible(session: Session, user: User, interview_id: UUID, *, for_update: bool = False) -> Interview:
    interview = _get(session, interview_id, for_update=for_update)
    if user.can(Permission.INTERVIEW_SCHEDULE):
        return interview
    if user.role == UserRole.CANDIDATE:
        application = session.get(Application, interview.application_id)
        if _candidate_user(session, application).id == user.id:
            return interview
    elif user.role == UserRole.OPERATIONAL_EVALUATOR and user.id in _evaluator_ids(session, interview.id):
        return interview
    raise NotFound("Interview not found")


def _participants(session: Session, interview: Interview) -> list[User]:
    application = session.get(Application, interview.application_id)
    return [_candidate_user(session, application),
            *session.exec(select(User).where(User.id.in_(_evaluator_ids(session, interview.id)))).all()]


@router.get("/evaluators", response_model=list[EvaluatorRead])
def list_evaluators(session: SessionDep, user: Scheduler):
    return session.exec(select(User).where(User.role == UserRole.OPERATIONAL_EVALUATOR, User.is_active.is_(True))
                        .order_by(User.last_name, User.first_name)).all()


@router.post("/interviews", response_model=InterviewRead, status_code=status.HTTP_201_CREATED)
def create_interview(data: InterviewCreate, session: SessionDep, user: Scheduler, ai: AI):
    """Schedule an interview with its evaluators. Also used for an additional evaluation
    requested at the final decision (step 9)."""
    interview = schedule_interview(session, user, data, ai)
    session.commit()
    session.refresh(interview)
    return _read(session, interview)


def schedule_interview(session: Session, user: User, data: InterviewCreate, ai: AIClient | None) -> Interview:
    """Create the interview (checks, evaluations, status, notifications); the caller commits.
    Shared by POST /interviews and the confirmation of an AI proposal."""
    application = get_visible(session, user, data.application_id, for_update=True)
    if application.status not in (S.SHORTLISTED, S.INTERVIEW_SCHEDULED, S.INTERVIEW_COMPLETED, S.PENDING_DECISION):
        raise Conflict(f"Application is not ready for an interview ({application.status.value})")
    if data.starts_at <= utcnow():
        raise Unprocessable("The interview must be in the future")
    evaluators = _evaluators(session, data.evaluator_ids)
    _ensure_slot_is_free(session, application, data.evaluator_ids, data.starts_at, data.ends_at, ai=ai)
    posting = session.get(JobPosting, application.job_posting_id)
    skills = data.skills_to_assess or [c["criterion"] for c in (posting.evaluation_rubric or [])]
    round_number = (session.exec(select(func.max(Interview.round_number))
                                 .where(Interview.application_id == application.id)).one() or 0) + 1
    interview = Interview(
        application_id=application.id, round_number=round_number, interview_type=data.interview_type,
        interview_mode=data.interview_mode, scheduled_start=data.starts_at, scheduled_end=data.ends_at,
        location=data.location, meeting_link=data.meeting_link, skills_to_assess=skills,
        candidate_instructions=data.candidate_instructions, scheduled_by=user.id,
    )
    session.add(interview)
    session.flush()
    session.add_all([Evaluation(interview_id=interview.id, evaluator_id=e.id, assigned_by=user.id) for e in evaluators])
    if application.status == S.PENDING_DECISION:  # step 9: additional evaluation, a new decision will be needed
        application.manager_decision = application.manager_decision_by = application.manager_decision_at = None
        application.manager_comment = None
    if application.status != S.INTERVIEW_SCHEDULED:
        change_status(session, application, S.INTERVIEW_SCHEDULED, user,
                      "Additional evaluation" if round_number > 1 else "Interview scheduled")
    when = f"{data.starts_at:%d/%m/%Y %H:%M %Z}".strip()
    notify(session, [_candidate_user(session, application)], NT.INTERVIEW_SCHEDULED, "Interview invitation",
           f"{data.interview_type.value.replace('_', ' ').capitalize()} on {when} ({data.interview_mode.value}). "
           "Please confirm the time slot or ask for another one.", interview_id=interview.id)
    notify(session, evaluators, NT.EVALUATION_ASSIGNED, "Evaluation assigned",
           f"You are assigned to an interview on {when}.", interview_id=interview.id)
    return interview


@router.get("/interviews", response_model=list[InterviewRead])
def list_interviews(session: SessionDep, user: Scheduler, application_id: UUID | None = None):
    query = select(Interview)
    if application_id:
        query = query.where(Interview.application_id == application_id)
    return [_read(session, i) for i in session.exec(query.order_by(Interview.scheduled_start.desc())).all()]


@router.get("/interviews/me", response_model=list[InterviewRead])
def list_my_interviews(session: SessionDep, user: CurrentUser):
    if user.role == UserRole.CANDIDATE:
        query = (select(Interview).join(Application, Application.id == Interview.application_id)
                 .join(CandidateProfile, CandidateProfile.id == Application.candidate_id)
                 .where(CandidateProfile.user_id == user.id))
    elif user.role == UserRole.OPERATIONAL_EVALUATOR:
        query = (select(Interview).join(Evaluation, Evaluation.interview_id == Interview.id)
                 .where(Evaluation.evaluator_id == user.id, Evaluation.status != EvaluationStatus.CANCELLED))
    else:
        raise Unprocessable("Only candidates and evaluators have personal interviews; use GET /interviews")
    return [_read(session, i) for i in session.exec(query.order_by(Interview.scheduled_start.desc())).all()]


@router.get("/interviews/{interview_id}", response_model=InterviewRead)
def read_interview(interview_id: UUID, session: SessionDep, user: CurrentUser):
    return _read(session, _visible(session, user, interview_id))


@router.post("/interviews/{interview_id}/evaluators", response_model=InterviewRead)
def assign_evaluators(interview_id: UUID, data: EvaluatorAssignment, session: SessionDep, user: Scheduler, ai: AI):
    interview = _get(session, interview_id, for_update=True)
    if interview.status not in ACTIVE_INTERVIEW:
        raise Conflict("Evaluators can only be added to a planned interview")
    evaluators = _evaluators(session, data.evaluator_ids)
    rows = {e.evaluator_id: e for e in session.exec(select(Evaluation).where(Evaluation.interview_id == interview.id))}
    new = [e for e in evaluators if e.id not in rows or rows[e.id].status == EvaluationStatus.CANCELLED]
    _ensure_slot_is_free(session, session.get(Application, interview.application_id), [e.id for e in new],
                         interview.scheduled_start, interview.scheduled_end, exclude=interview.id, ai=ai)
    for evaluator in new:
        if evaluator.id in rows:
            rows[evaluator.id].status, rows[evaluator.id].assigned_by = EvaluationStatus.PENDING, user.id
        else:
            session.add(Evaluation(interview_id=interview.id, evaluator_id=evaluator.id, assigned_by=user.id))
    notify(session, new, NT.EVALUATION_ASSIGNED, "Evaluation assigned",
           f"You are assigned to an interview on {interview.scheduled_start:%d/%m/%Y %H:%M}.", interview_id=interview.id)
    session.commit()
    return _read(session, interview)


@router.post("/interviews/{interview_id}/confirm", response_model=InterviewRead)
def confirm_interview(interview_id: UUID, session: SessionDep, user: Respondent):
    """The candidate confirms the proposed time slot."""
    interview = _visible(session, user, interview_id, for_update=True)
    if user.role != UserRole.CANDIDATE:
        raise Unprocessable("Only the candidate confirms the time slot")
    if interview.status != IS.SCHEDULED:
        raise Conflict(f"Only a proposed time slot can be confirmed ({interview.status.value})")
    interview.status, interview.updated_at = IS.CONFIRMED, utcnow()
    notify(session, [session.get(User, interview.scheduled_by)], NT.INTERVIEW_UPDATED, "Interview confirmed",
           f"{user.full_name} confirmed the interview of {interview.scheduled_start:%d/%m/%Y %H:%M}.",
           interview_id=interview.id)
    session.commit()
    return _read(session, interview)


@router.post("/interviews/{interview_id}/request-reschedule", response_model=InterviewRead)
def request_reschedule(interview_id: UUID, data: ReasonCreate, session: SessionDep, user: Respondent,
                       background: BackgroundTasks, runner: JobRunnerDep):
    """The candidate asks for another date (spec step 7)."""
    interview = _visible(session, user, interview_id, for_update=True)
    if user.role != UserRole.CANDIDATE:
        raise Unprocessable("Only the candidate asks for another date")
    if interview.status not in (IS.SCHEDULED, IS.CONFIRMED):
        raise Conflict(f"This interview cannot be moved ({interview.status.value})")
    interview.status, interview.updated_at = IS.RESCHEDULE_REQUESTED, utcnow()
    notify(session, [session.get(User, interview.scheduled_by)], NT.INTERVIEW_UPDATED, "New date requested",
           f"{user.full_name} asks for another date: {data.reason}", interview_id=interview.id)
    session.commit()
    # AI: new slots for the same evaluators, ready to confirm
    background.add_task(assessor_proposals.propose_in_background, runner, interview.application_id, None,
                        "asked for another date", interview.id)
    return _read(session, interview)


@router.post("/interviews/{interview_id}/reschedule", response_model=InterviewRead)
def reschedule_interview(interview_id: UUID, data: RescheduleCreate, session: SessionDep, user: Scheduler, ai: AI):
    interview = move_interview(session, interview_id, data, ai)
    session.commit()
    return _read(session, interview)


def move_interview(session: Session, interview_id: UUID, data: RescheduleCreate, ai: AIClient | None) -> Interview:
    """New slot, same evaluators; the candidate confirms again. The caller commits.
    Shared by POST /interviews/{id}/reschedule and the confirmation of an AI reschedule proposal."""
    interview = _get(session, interview_id, for_update=True)
    if interview.status not in ACTIVE_INTERVIEW:
        raise Conflict(f"Only a planned interview can be rescheduled ({interview.status.value})")
    if data.starts_at <= utcnow():
        raise Unprocessable("The interview must be in the future")
    _ensure_slot_is_free(session, session.get(Application, interview.application_id),
                         _evaluator_ids(session, interview.id), data.starts_at, data.ends_at, exclude=interview.id,
                         ai=ai)
    interview.scheduled_start, interview.scheduled_end = data.starts_at, data.ends_at
    interview.status, interview.updated_at = IS.SCHEDULED, utcnow()  # the candidate confirms the new slot
    notify(session, _participants(session, interview), NT.INTERVIEW_UPDATED, "Interview rescheduled",
           f"The interview is now planned on {data.starts_at:%d/%m/%Y %H:%M}. {data.comment or ''}".strip(),
           interview_id=interview.id)
    return interview


@router.post("/interviews/{interview_id}/cancel", response_model=InterviewRead)
def cancel_interview(interview_id: UUID, data: ReasonCreate, session: SessionDep, user: Scheduler,
                     background: BackgroundTasks, runner: JobRunnerDep):
    interview = _get(session, interview_id, for_update=True)
    if interview.status not in ACTIVE_INTERVIEW:
        raise Conflict(f"Only a planned interview can be cancelled ({interview.status.value})")
    participants = _participants(session, interview)
    interview.status, interview.cancellation_reason, interview.updated_at = IS.CANCELLED, data.reason, utcnow()
    for evaluation in session.exec(select(Evaluation).where(Evaluation.interview_id == interview.id,
                                                            Evaluation.status == EvaluationStatus.PENDING)):
        evaluation.status = EvaluationStatus.CANCELLED
    session.flush()
    application = session.exec(select(Application).where(Application.id == interview.application_id)
                               .with_for_update()).one()
    refresh_after_interviews(session, application, user)
    notify(session, participants, NT.INTERVIEW_UPDATED, "Interview cancelled",
           f"The interview of {interview.scheduled_start:%d/%m/%Y %H:%M} is cancelled: {data.reason}",
           interview_id=interview.id)
    session.commit()
    if application.status == S.SHORTLISTED:  # no interview left: AI proposals for a new one
        background.add_task(assessor_proposals.propose_in_background, runner, application.id, user.id,
                            "interview cancelled")
    return _read(session, interview)


@router.post("/interviews/{interview_id}/complete", response_model=InterviewRead)
def complete_interview(interview_id: UUID, session: SessionDep, user: Scheduler):
    interview = _get(session, interview_id, for_update=True)
    if interview.status not in (IS.SCHEDULED, IS.CONFIRMED):
        raise Conflict(f"Only a planned interview can be completed ({interview.status.value})")
    if interview.scheduled_start > utcnow():
        raise Conflict("This interview has not started yet")
    interview.status, interview.updated_at = IS.COMPLETED, utcnow()
    evaluators = session.exec(select(User).where(User.id.in_(_evaluator_ids(session, interview.id)))).all()
    notify(session, evaluators, NT.EVALUATION_ASSIGNED, "Evaluation form to fill in",
           "The interview is over: please submit your evaluation.", interview_id=interview.id)
    session.commit()
    return _read(session, interview)
