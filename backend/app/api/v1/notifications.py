from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlmodel import select

from app.core.dependencies import CurrentUser, SessionDep
from app.models.notification import Notification
from app.models.user import utcnow
from app.schemas.notification import NotificationRead

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("/me", response_model=list[NotificationRead])
def my_notifications(session: SessionDep, user: CurrentUser):
    return session.exec(
        select(Notification)
        .where(Notification.recipient_id == user.id)
        .order_by(Notification.created_at.desc())
    ).all()


@router.post("/{notification_id}/read", response_model=NotificationRead)
def mark_read(notification_id: UUID, session: SessionDep, user: CurrentUser):
    notification = session.get(Notification, notification_id)
    if notification is None or notification.recipient_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    notification.read_at = notification.read_at or utcnow()
    session.add(notification)
    session.commit()
    session.refresh(notification)
    return notification