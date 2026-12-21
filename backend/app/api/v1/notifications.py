"""In-app notifications of the logged-in user. Adapted from Khadidja's version."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from sqlmodel import select

from app.core.dependencies import CurrentUser, SessionDep
from app.models import Notification
from app.models.base import utcnow
from app.schemas.notification import NotificationRead
from app.services.errors import NotFound

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("/me", response_model=list[NotificationRead])
def my_notifications(
    session: SessionDep,
    user: CurrentUser,
    unread_only: bool = False,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    query = select(Notification).where(Notification.recipient_id == user.id)
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    return session.exec(query.order_by(Notification.created_at.desc()).offset(offset).limit(limit)).all()


@router.post("/{notification_id}/read", response_model=NotificationRead)
def mark_read(notification_id: UUID, session: SessionDep, user: CurrentUser):
    notification = session.get(Notification, notification_id)
    if notification is None or notification.recipient_id != user.id:
        raise NotFound("Notification not found")
    notification.read_at = notification.read_at or utcnow()
    session.commit()
    session.refresh(notification)
    return notification
