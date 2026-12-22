"""Pre-screening (spec step 6): reviews with reasons, shortlist, reject, ask for information.
Adapted from Khadidja's version."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlmodel import select

from app.core.dependencies import CurrentUser, SessionDep, require_permission
from app.models import CandidateProfile, ScreeningReview
from app.models.base import utcnow
from app.models.enums import ApplicationStatus as S
from app.models.enums import NotificationType as NT
from app.models.user import Permission, User, UserRole
from app.schemas.application import ApplicationStaffRead, CommentCreate, ReasonCreate, ReviewCreate, ReviewRead
from app.services import assessor_proposals
from app.services.ai_jobs import JobRunnerDep
from app.services.applications import change_status, get_visible, require_manager_of
from app.services.errors import Conflict, Forbidden
from app.services.notifications import notify, users_with_role

router = APIRouter(prefix="/applications", tags=["screening"])

Screener = Annotated[User, Depends(require_permission(Permission.APPLICATION_SCREEN))]


def _candidate_user(session, application) -> User:
    return session.get(User, session.get(CandidateProfile, application.candidate_id).user_id)


@router.post("/{application_id}/reviews", response_model=ReviewRead, status_code=status.HTTP_201_CREATED)
def add_review(application_id: UUID, data: ReviewCreate, session: SessionDep, user: CurrentUser):
    """The recruiter's screening, or the manager's opinion (advisory: it never changes the status)."""
    application = get_visible(session, user, application_id, for_update=True)
    if user.role == UserRole.MANAGER:
        require_manager_of(session, user, application)
    elif not user.can(Permission.APPLICATION_SCREEN):
        raise Forbidden("Not enough permissions")
    if application.status not in (S.SUBMITTED, S.UNDER_REVIEW, S.NEEDS_INFORMATION):
        raise Conflict(f"Screening is over for this application ({application.status.value})")
    review = ScreeningReview(application_id=application.id, reviewer_id=user.id, **data.model_dump())
    session.add(review)
    if user.can(Permission.APPLICATION_SCREEN) and application.status != S.UNDER_REVIEW:
        change_status(session, application, S.UNDER_REVIEW, user, "Screening started")
    session.commit()
    session.refresh(review)
    return review


@router.get("/{application_id}/reviews", response_model=list[ReviewRead])
def list_reviews(application_id: UUID, session: SessionDep, user: CurrentUser):
    if user.role == UserRole.CANDIDATE:
        raise Forbidden("Not enough permissions")
    get_visible(session, user, application_id)
    return session.exec(select(ScreeningReview).where(ScreeningReview.application_id == application_id)
                        .order_by(ScreeningReview.created_at)).all()


def _require_recruiter_review(session, application) -> None:
    """Spec step 6: 'document the reasons for their selection'."""
    has_review = session.exec(select(ScreeningReview.id).join(User, User.id == ScreeningReview.reviewer_id).where(
        ScreeningReview.application_id == application.id, User.role == UserRole.RECRUITER)).first()
    if has_review is None:
        raise Conflict("Add a screening review before deciding")


@router.post("/{application_id}/shortlist", response_model=ApplicationStaffRead)
def shortlist(application_id: UUID, data: CommentCreate, session: SessionDep, user: Screener):
    """The candidate joins the recruiter's shortlist. The internal evaluator sees them once the recruiter
    sends them (POST /{application_id}/send-to-evaluator)."""
    application = get_visible(session, user, application_id, for_update=True)
    _require_recruiter_review(session, application)
    change_status(session, application, S.SHORTLISTED, user, data.comment)
    session.commit()
    session.refresh(application)
    return application


@router.post("/{application_id}/send-to-evaluator", response_model=ApplicationStaffRead)
def send_to_evaluator(application_id: UUID, session: SessionDep, user: Screener,
                      background: BackgroundTasks, runner: JobRunnerDep):
    """Hand a shortlisted candidate (with the CV) to the internal evaluators, who schedule the interviews."""
    application = get_visible(session, user, application_id, for_update=True)
    if application.status != S.SHORTLISTED:
        raise Conflict(f"Only a shortlisted candidate can be sent ({application.status.value})")
    if application.sent_to_evaluator_at is not None:
        raise Conflict("This candidate was already sent to the internal evaluator")
    application.sent_to_evaluator_at = application.updated_at = utcnow()
    name = _candidate_user(session, application).full_name
    notify(session, users_with_role(session, UserRole.INTERNAL_EVALUATOR), NT.APPLICATION_STATUS_CHANGED,
           "Candidate to interview", f"{name} is ready for evaluation: please schedule an interview.",
           application_id=application.id)
    session.commit()
    session.refresh(application)
    # AI "evaluators + time slot" proposals, ready when the internal evaluator opens the application
    background.add_task(assessor_proposals.propose_in_background, runner, application.id, user.id, "sent by the recruiter")
    return application


@router.post("/{application_id}/reject", response_model=ApplicationStaffRead)
def reject(application_id: UUID, data: ReasonCreate, session: SessionDep, user: Screener):
    application = get_visible(session, user, application_id, for_update=True)
    if application.status not in (S.SUBMITTED, S.UNDER_REVIEW, S.NEEDS_INFORMATION, S.SHORTLISTED):
        raise Conflict("After the interviews, rejection is the final decision of HR and the manager")
    change_status(session, application, S.REJECTED, user, data.reason)
    notify(session, [_candidate_user(session, application)], NT.APPLICATION_STATUS_CHANGED, "Your application",
           "Thank you for your application. We will not continue with it.", application_id=application.id)
    session.commit()
    session.refresh(application)
    return application


@router.post("/{application_id}/request-information", response_model=ApplicationStaffRead)
def request_information(application_id: UUID, data: ReasonCreate, session: SessionDep, user: Screener):
    application = get_visible(session, user, application_id, for_update=True)
    change_status(session, application, S.NEEDS_INFORMATION, user, data.reason)
    notify(session, [_candidate_user(session, application)], NT.APPLICATION_STATUS_CHANGED,
           "Information needed for your application", data.reason, application_id=application.id)
    session.commit()
    session.refresh(application)
    return application
