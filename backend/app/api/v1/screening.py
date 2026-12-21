"""Task 4 : évaluation, présélection et rejet des candidatures."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, select

from app.api.v1.applications import Viewer, get_application
from app.core.dependencies import SessionDep, require_permission
from app.models.application import Application, ApplicationStatus as S, ApplicationStatusHistory
from app.models.screening import ScreeningReview
from app.models.user import Permission, User
from app.schemas.application import (
    ApplicationRead, RejectRequest, ReviewCreate, ReviewRead, ShortlistRequest,
)

router = APIRouter(prefix="/applications", tags=["screening"])

Screener = Annotated[User, Depends(require_permission(Permission.APPLICATION_SCREEN))]

TRANSITIONS = {
    S.SUBMITTED: {S.UNDER_REVIEW, S.SHORTLISTED, S.REJECTED},
    S.UNDER_REVIEW: {S.SHORTLISTED, S.REJECTED},
    S.SHORTLISTED: {S.REJECTED},
    S.REJECTED: set(),
}


def change_status(
    session: Session, application: Application, new: S, user: User, comment: str | None
) -> None:
    if new not in TRANSITIONS.get(application.status, set()):
        raise HTTPException(409, f"Cannot go from {application.status.value} to {new.value}")
    session.add(ApplicationStatusHistory(
        application_id=application.id, old_status=application.status,
        new_status=new, changed_by=user.id, comment=comment,
    ))
    application.status = new
    session.add(application)


@router.post("/{application_id}/reviews", response_model=ReviewRead,
             status_code=status.HTTP_201_CREATED)
def add_review(application_id: UUID, data: ReviewCreate, session: SessionDep, user: Screener):
    application = get_application(session, application_id)
    if application.status == S.REJECTED:
        raise HTTPException(409, "Application already rejected")
    review = ScreeningReview(
        application_id=application.id,
        recruiter_id=user.id,
        criteria=[c.model_dump() for c in data.criteria],
        score=round(sum(c.score for c in data.criteria) / len(data.criteria), 2),
        notes=data.notes,
        recommendation=data.recommendation,
    )
    session.add(review)
    if application.status == S.SUBMITTED:
        change_status(session, application, S.UNDER_REVIEW, user, "Screening started")
    session.commit()
    session.refresh(review)
    return review


@router.get("/{application_id}/reviews", response_model=list[ReviewRead])
def list_reviews(application_id: UUID, session: SessionDep, user: Viewer):
    get_application(session, application_id)
    return session.exec(
        select(ScreeningReview).where(ScreeningReview.application_id == application_id)
        .order_by(ScreeningReview.reviewed_at)
    ).all()


@router.post("/{application_id}/shortlist", response_model=ApplicationRead)
def shortlist(application_id: UUID, data: ShortlistRequest, session: SessionDep, user: Screener):
    application = get_application(session, application_id)
    change_status(session, application, S.SHORTLISTED, user, data.comment)
    session.commit()
    session.refresh(application)
    return application


@router.post("/{application_id}/reject", response_model=ApplicationRead)
def reject(application_id: UUID, data: RejectRequest, session: SessionDep, user: Screener):
    application = get_application(session, application_id)
    change_status(session, application, S.REJECTED, user, data.reason)
    session.commit()
    session.refresh(application)
    return application
