import logging
import smtplib
import ssl
from email.message import EmailMessage
from uuid import UUID

from sqlmodel import Session

from app.core.config import settings
from app.models.notification import Notification
from app.models.user import User

logger = logging.getLogger(__name__)


def notify_users(
    session: Session,
    users: list[User],
    subject: str,
    message: str,
    related_type: str,
    related_id: UUID,
) -> list[Notification]:
    notifications: list[Notification] = []
    recipients: list[User] = []
    seen: set[UUID] = set()
    for user in users:
        if user.id in seen:
            continue
        seen.add(user.id)
        notification = Notification(
            recipient_id=user.id,
            subject=subject,
            message=message,
            related_type=related_type,
            related_id=related_id,
            email_status="pending" if settings.SMTP_HOST else "not_configured",
        )
        session.add(notification)
        notifications.append(notification)
        recipients.append(user)

    session.flush()
    if settings.SMTP_HOST:
        for notification, user in zip(notifications, recipients):
            email = EmailMessage()
            email["Subject"] = subject
            email["From"] = settings.SMTP_FROM_EMAIL
            email["To"] = user.email
            email.set_content(message)
            try:
                with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
                    if settings.SMTP_USE_TLS:
                        smtp.starttls(context=ssl.create_default_context())
                    if settings.SMTP_USERNAME:
                        smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD or "")
                    smtp.send_message(email)
                notification.email_status = "sent"
            except (OSError, smtplib.SMTPException):
                notification.email_status = "failed"
                notification.email_error = "Email delivery failed; see server logs"
                logger.exception("Email notification delivery failed for user %s", user.id)
    return notifications
