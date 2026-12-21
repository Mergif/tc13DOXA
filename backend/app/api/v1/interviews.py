from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import select

from app.api.v1.applications import get_application
from app.core.dependencies import CurrentUser, SessionDep, require_permission
from app.models.application import Application, ApplicationStatus, ApplicationStatusHistory
from app.models.condidate import Candidate
from app.models.interview import (
    Evaluator,
    EvaluatorAvailability,
    Interview,
    InterviewEvaluator,
    InterviewStatus,
    InterviewStatusHistory,
)
from app.models.user import Permission, User, UserRole, utcnow
from app.schemas.interview import (
    AvailabilityCreate,
    AvailabilityRead,
    EvaluatorAssignment,
    EvaluatorCreate,
    EvaluatorRead,
    InterviewCancel,
    InterviewCreate,
    InterviewRead,
    InterviewStatusHistoryRead,
    RescheduleRequest,
)
from app.services.notifications import notify_users

router = APIRouter(tags=["interviews"])

Scheduler = Annotated[User, Depends(require_permission(Permission.INTERVIEW_SCHEDULE))]
EvaluatorUser = Annotated[User, Depends(require_permission(Permission.EVALUATION_SUBMIT))]
EvaluatorCoordinator = Annotated[
    User, Depends(require_permission(Permission.EVALUATION_COORDINATE))
]


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _evaluator_ids(session, interview_id: UUID) -> list[UUID]:
    return session.exec(
        select(InterviewEvaluator.evaluator_id)
        .where(InterviewEvaluator.interview_id == interview_id)
    ).all()


def _read_interview(session, interview: Interview) -> InterviewRead:
    return InterviewRead(
        id=interview.id,
        application_id=interview.application_id,
        stage=interview.stage,
        starts_at=interview.starts_at,
        ends_at=interview.ends_at,
        location=interview.location,
        status=interview.status,
        created_by=interview.created_by,
        evaluator_ids=_evaluator_ids(session, interview.id),
    )


def _participants(session, interview: Interview) -> list[User]:
    application = get_application(session, interview.application_id)
    candidate = session.get(Candidate, application.candidate_id)
    users = [session.get(User, candidate.user_id)]
    evaluator_ids = _evaluator_ids(session, interview.id)
    if evaluator_ids:
        users.extend(session.exec(
            select(User)
            .join(Evaluator, Evaluator.user_id == User.id)
            .where(Evaluator.id.in_(evaluator_ids))
        ).all())
    return [user for user in users if user is not None]


def _ensure_slot_is_free(
    session,
    application: Application,
    evaluator_ids: list[UUID],
    starts_at: datetime,
    ends_at: datetime,
    exclude_interview_id: UUID | None = None,
) -> None:
    start, end = _as_utc(starts_at), _as_utc(ends_at)

    for evaluator_id in evaluator_ids:
        availabilities = session.exec(
            select(EvaluatorAvailability).where(
                EvaluatorAvailability.evaluator_id == evaluator_id
            )
        ).all()
        if not any(
            _as_utc(item.starts_at) <= start and _as_utc(item.ends_at) >= end
            for item in availabilities
        ):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Evaluator {evaluator_id} is not available for the full slot",
            )

        query = (
            select(Interview)
            .join(InterviewEvaluator, InterviewEvaluator.interview_id == Interview.id)
            .where(
                InterviewEvaluator.evaluator_id == evaluator_id,
                Interview.status == InterviewStatus.SCHEDULED,
            )
        )
        if exclude_interview_id is not None:
            query = query.where(Interview.id != exclude_interview_id)
        for other in session.exec(query).all():
            if _as_utc(other.starts_at) < end and start < _as_utc(other.ends_at):
                raise HTTPException(status.HTTP_409_CONFLICT, "Evaluator has a scheduling conflict")

    query = (
        select(Interview)
        .join(Application, Interview.application_id == Application.id)
        .where(
            Application.candidate_id == application.candidate_id,
            Interview.status == InterviewStatus.SCHEDULED,
        )
    )
    if exclude_interview_id is not None:
        query = query.where(Interview.id != exclude_interview_id)
    for other in session.exec(query).all():
        if _as_utc(other.starts_at) < end and start < _as_utc(other.ends_at):
            raise HTTPException(status.HTTP_409_CONFLICT, "Candidate has a scheduling conflict")


def _record_interview_history(
    session: SessionDep,
    interview: Interview,
    user: User,
    comment: str | None,
) -> None:
    session.add(InterviewStatusHistory(
        interview_id=interview.id,
        starts_at=interview.starts_at,
        ends_at=interview.ends_at,
        status=interview.status,
        changed_by=user.id,
        comment=comment,
    ))


def _notify_interview(session, interview: Interview, subject: str, message: str) -> None:
    notify_users(
        session,
        _participants(session, interview),
        subject,
        message,
        "interview",
        interview.id,
    )


@router.post("/evaluators", response_model=EvaluatorRead, status_code=status.HTTP_201_CREATED)
def create_evaluator(data: EvaluatorCreate, session: SessionDep, user: EvaluatorCoordinator):
    account = session.get(User, data.user_id)
    if account is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if account.role not in (UserRole.OPERATIONAL_EVALUATOR, UserRole.HR_EVALUATOR):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "User is not an evaluator")
    existing = session.exec(
        select(Evaluator).where(Evaluator.user_id == account.id)
    ).first()
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Evaluator already exists")
    evaluator = Evaluator(user_id=account.id)
    session.add(evaluator)
    session.commit()
    session.refresh(evaluator)
    return EvaluatorRead(
        id=evaluator.id,
        user_id=account.id,
        first_name=account.first_name,
        last_name=account.last_name,
        email=account.email,
    )


@router.get("/evaluators", response_model=list[EvaluatorRead])
def list_evaluators(session: SessionDep, user: EvaluatorCoordinator):
    rows = session.exec(
        select(Evaluator, User).join(User, Evaluator.user_id == User.id)
        .order_by(User.last_name, User.first_name)
    ).all()
    return [
        EvaluatorRead(
            id=evaluator.id,
            user_id=account.id,
            first_name=account.first_name,
            last_name=account.last_name,
            email=account.email,
        )
        for evaluator, account in rows
    ]


@router.post(
    "/evaluators/me/availability",
    response_model=AvailabilityRead,
    status_code=status.HTTP_201_CREATED,
)
def add_availability(data: AvailabilityCreate, session: SessionDep, user: EvaluatorUser):
    evaluator = session.exec(
        select(Evaluator).where(Evaluator.user_id == user.id)
    ).first()
    if evaluator is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluator profile not found")
    availability = EvaluatorAvailability(
        evaluator_id=evaluator.id,
        starts_at=data.starts_at,
        ends_at=data.ends_at,
    )
    session.add(availability)
    session.commit()
    session.refresh(availability)
    return availability


@router.get("/evaluators/me/availability", response_model=list[AvailabilityRead])
def list_my_availability(session: SessionDep, user: EvaluatorUser):
    evaluator = session.exec(
        select(Evaluator).where(Evaluator.user_id == user.id)
    ).first()
    if evaluator is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluator profile not found")
    return session.exec(
        select(EvaluatorAvailability)
        .where(EvaluatorAvailability.evaluator_id == evaluator.id)
        .order_by(EvaluatorAvailability.starts_at)
    ).all()


@router.delete("/evaluators/me/availability/{availability_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_availability(availability_id: UUID, session: SessionDep, user: EvaluatorUser):
    evaluator = session.exec(
        select(Evaluator).where(Evaluator.user_id == user.id)
    ).first()
    availability = session.get(EvaluatorAvailability, availability_id)
    if evaluator is None or availability is None or availability.evaluator_id != evaluator.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Availability not found")
    session.delete(availability)
    session.commit()


@router.post("/interviews", response_model=InterviewRead, status_code=status.HTTP_201_CREATED)
def create_interview(data: InterviewCreate, session: SessionDep, user: Scheduler):
    application = get_application(session, data.application_id)
    if application.status not in (ApplicationStatus.SHORTLISTED, ApplicationStatus.INTERVIEWING):
        raise HTTPException(status.HTTP_409_CONFLICT, "Application is not ready for an interview")
    evaluators = session.exec(
        select(Evaluator).where(Evaluator.id.in_(data.evaluator_ids))
    ).all()
    if len(evaluators) != len(data.evaluator_ids):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "One or more evaluators were not found")
    interview = Interview(
        application_id=application.id,
        stage=data.stage,
        starts_at=data.starts_at,
        ends_at=data.ends_at,
        location=data.location,
        created_by=user.id,
    )
    session.add(interview)
    session.flush()
    session.add_all([
        InterviewEvaluator(interview_id=interview.id, evaluator_id=evaluator_id)
        for evaluator_id in data.evaluator_ids
    ])
    _record_interview_history(session, interview, user, "Interview slot proposed")
    _notify_interview(
        session,
        interview,
        "Interview time proposed",
        f"An interview is proposed for {data.starts_at.isoformat()} ({data.stage}).",
    )
    session.commit()
    session.refresh(interview)
    return _read_interview(session, interview)


@router.get("/interviews", response_model=list[InterviewRead])
def list_interviews(session: SessionDep, user: Scheduler):
    interviews = session.exec(
        select(Interview).order_by(Interview.starts_at.desc())
    ).all()
    return [_read_interview(session, interview) for interview in interviews]


@router.get("/interviews/me", response_model=list[InterviewRead])
def list_my_interviews(session: SessionDep, user: CurrentUser):
    if user.role == UserRole.CANDIDATE:
        candidate = session.exec(select(Candidate).where(Candidate.user_id == user.id)).first()
        if candidate is None:
            return []
        interviews = session.exec(
            select(Interview)
            .join(Application, Interview.application_id == Application.id)
            .where(Application.candidate_id == candidate.id)
            .order_by(Interview.starts_at.desc())
        ).all()
    elif user.is_evaluator:
        evaluator = session.exec(select(Evaluator).where(Evaluator.user_id == user.id)).first()
        if evaluator is None:
            return []
        interviews = session.exec(
            select(Interview)
            .join(InterviewEvaluator, InterviewEvaluator.interview_id == Interview.id)
            .where(InterviewEvaluator.evaluator_id == evaluator.id)
            .order_by(Interview.starts_at.desc())
        ).all()
    else:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only candidates and evaluators can use this endpoint")
    return [_read_interview(session, interview) for interview in interviews]


@router.get("/interviews/{interview_id}", response_model=InterviewRead)
def read_interview(interview_id: UUID, session: SessionDep, user: CurrentUser):
    interview = session.get(Interview, interview_id)
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found")
    if user.role not in (UserRole.RECRUITER, UserRole.HR_DIRECTOR):
        if user.role == UserRole.CANDIDATE:
            application = get_application(session, interview.application_id)
            candidate = session.exec(
                select(Candidate).where(Candidate.user_id == user.id)
            ).first()
            if candidate is None or application.candidate_id != candidate.id:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found")
        else:
            evaluator = session.exec(select(Evaluator).where(Evaluator.user_id == user.id)).first()
            if evaluator is None or evaluator.id not in _evaluator_ids(session, interview.id):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found")
    return _read_interview(session, interview)


@router.post("/interviews/{interview_id}/evaluators", response_model=InterviewRead)
def assign_evaluators(
    interview_id: UUID,
    data: EvaluatorAssignment,
    session: SessionDep,
    user: EvaluatorCoordinator,
):
    interview = session.get(Interview, interview_id)
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found")
    if interview.status not in (InterviewStatus.PROPOSED, InterviewStatus.SCHEDULED):
        raise HTTPException(status.HTTP_409_CONFLICT, "Cannot modify evaluators for this interview")
    evaluators = session.exec(
        select(Evaluator).where(Evaluator.id.in_(data.evaluator_ids))
    ).all()
    if len(evaluators) != len(data.evaluator_ids):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "One or more evaluators were not found")
    existing = set(_evaluator_ids(session, interview.id))
    new_ids = [item for item in data.evaluator_ids if item not in existing]
    if interview.status == InterviewStatus.SCHEDULED and new_ids:
        _ensure_slot_is_free(
            session,
            get_application(session, interview.application_id),
            new_ids,
            interview.starts_at,
            interview.ends_at,
            exclude_interview_id=interview.id,
        )
    session.add_all([
        InterviewEvaluator(interview_id=interview.id, evaluator_id=evaluator_id)
        for evaluator_id in new_ids
    ])
    if new_ids:
        session.flush()
        _notify_interview(
            session, interview, "Interview assignment",
            f"You have been assigned to an interview scheduled for {interview.starts_at.isoformat()}.",
        )
    session.commit()
    session.refresh(interview)
    return _read_interview(session, interview)


@router.post("/interviews/{interview_id}/confirm", response_model=InterviewRead)
def confirm_interview(interview_id: UUID, session: SessionDep, user: Scheduler):
    interview = session.get(Interview, interview_id)
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found")
    if interview.status != InterviewStatus.PROPOSED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only proposed interviews can be confirmed")
    evaluator_ids = _evaluator_ids(session, interview.id)
    if not evaluator_ids:
        raise HTTPException(status.HTTP_409_CONFLICT, "Assign at least one evaluator before confirmation")
    _ensure_slot_is_free(
        session, get_application(session, interview.application_id), evaluator_ids,
        interview.starts_at, interview.ends_at,
    )
    interview.status = InterviewStatus.SCHEDULED
    session.add(interview)
    _record_interview_history(session, interview, user, "Interview confirmed")
    application = get_application(session, interview.application_id)
    if application.status == ApplicationStatus.SHORTLISTED:
        session.add(ApplicationStatusHistory(
            application_id=application.id,
            old_status=application.status,
            new_status=ApplicationStatus.INTERVIEWING,
            changed_by=user.id,
            comment="Interview scheduled",
        ))
        application.status = ApplicationStatus.INTERVIEWING
        session.add(application)
    _notify_interview(
        session,
        interview,
        "Interview confirmed",
        f"Your interview is confirmed for {interview.starts_at.isoformat()} ({interview.stage}).",
    )
    session.commit()
    session.refresh(interview)
    return _read_interview(session, interview)


@router.post("/interviews/{interview_id}/reschedule", response_model=InterviewRead)
def reschedule_interview(
    interview_id: UUID,
    data: RescheduleRequest,
    session: SessionDep,
    user: Scheduler,
):
    interview = session.get(Interview, interview_id)
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found")
    if interview.status not in (InterviewStatus.PROPOSED, InterviewStatus.SCHEDULED):
        raise HTTPException(status.HTTP_409_CONFLICT, "Only proposed or scheduled interviews can be rescheduled")
    if interview.status == InterviewStatus.SCHEDULED:
        _ensure_slot_is_free(
            session,
            get_application(session, interview.application_id),
            _evaluator_ids(session, interview.id),
            data.starts_at,
            data.ends_at,
            exclude_interview_id=interview.id,
        )
    interview.starts_at = data.starts_at
    interview.ends_at = data.ends_at
    interview.updated_at = utcnow()
    session.add(interview)
    _record_interview_history(session, interview, user, data.comment or "Interview rescheduled")
    _notify_interview(
        session,
        interview,
        "Interview rescheduled",
        f"Your interview is now planned for {data.starts_at.isoformat()} ({interview.stage}).",
    )
    session.commit()
    session.refresh(interview)
    return _read_interview(session, interview)


@router.post("/interviews/{interview_id}/cancel", response_model=InterviewRead)
def cancel_interview(
    interview_id: UUID,
    data: InterviewCancel,
    session: SessionDep,
    user: Scheduler,
):
    interview = session.get(Interview, interview_id)
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found")
    if interview.status not in (InterviewStatus.PROPOSED, InterviewStatus.SCHEDULED):
        raise HTTPException(status.HTTP_409_CONFLICT, "Only proposed or scheduled interviews can be cancelled")
    interview.status = InterviewStatus.CANCELLED
    interview.updated_at = utcnow()
    session.add(interview)
    _record_interview_history(session, interview, user, data.reason)
    _notify_interview(
        session,
        interview,
        "Interview cancelled",
        f"The interview planned for {interview.starts_at.isoformat()} has been cancelled: {data.reason}",
    )
    session.commit()
    session.refresh(interview)
    return _read_interview(session, interview)


@router.post("/interviews/{interview_id}/complete", response_model=InterviewRead)
def complete_interview(interview_id: UUID, session: SessionDep, user: Scheduler):
    interview = session.get(Interview, interview_id)
    if interview is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found")
    if interview.status != InterviewStatus.SCHEDULED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only scheduled interviews can be completed")
    interview.status = InterviewStatus.COMPLETED
    interview.updated_at = utcnow()
    session.add(interview)
    _record_interview_history(session, interview, user, "Interview completed")
    _notify_interview(
        session,
        interview,
        "Interview completed",
        f"The {interview.stage} interview has been completed.",
    )
    session.commit()
    session.refresh(interview)
    return _read_interview(session, interview)


@router.get("/interviews/{interview_id}/history", response_model=list[InterviewStatusHistoryRead])
def interview_history(interview_id: UUID, session: SessionDep, user: Scheduler):
    if session.get(Interview, interview_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Interview not found")
    return session.exec(
        select(InterviewStatusHistory)
        .where(InterviewStatusHistory.interview_id == interview_id)
        .order_by(InterviewStatusHistory.changed_at)
    ).all()