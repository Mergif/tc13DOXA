"""In-app notifications, with an optional e-mail copy (SMTP settings in .env).

Adapted from Khadidja's notify_users to the ``notifications`` table of the
13-table schema (type, title, message, one optional link)."""

import logging
import smtplib
import ssl
import uuid
from collections.abc import Iterable
from email.message import EmailMessage

from sqlmodel import Session, select

from app.core.config import settings
from app.models import Notification
from app.models.enums import NotificationType
from app.models.user import User, UserRole

logger = logging.getLogger(__name__)


def _send_email(user: User, title: str, message: str) -> None:
    email = EmailMessage()
    email["Subject"], email["From"], email["To"] = title, settings.SMTP_FROM_EMAIL, user.email
    email.set_content(message)
    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
            if settings.SMTP_USE_TLS:
                smtp.starttls(context=ssl.create_default_context())
            if settings.SMTP_USERNAME:
                smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD or "")
            smtp.send_message(email)
    except (OSError, smtplib.SMTPException):
        # The in-app notification is kept; the e-mail is only a copy.
        logger.exception("E-mail notification to user %s failed", user.id)


def notify(
    session: Session,
    recipients: Iterable[User | None],
    notification_type: NotificationType,
    title: str,
    message: str,
    *,
    application_id: uuid.UUID | None = None,
    interview_id: uuid.UUID | None = None,
    recruitment_request_id: uuid.UUID | None = None,
) -> list[Notification]:
    """Add one notification per distinct active recipient. The caller commits."""
    created, seen = [], set()
    for user in recipients:
        if user is None or user.id in seen or not user.is_active:
            continue
        seen.add(user.id)
        notification = Notification(
            recipient_id=user.id, notification_type=notification_type, title=title[:200], message=message,
            application_id=application_id, interview_id=interview_id, recruitment_request_id=recruitment_request_id,
        )
        session.add(notification)
        created.append(notification)
        if settings.SMTP_HOST:
            _send_email(user, title, message)
    return created


def users_with_role(session: Session, role: UserRole) -> list[User]:
    return list(session.exec(select(User).where(User.role == role, User.is_active.is_(True))).all())
