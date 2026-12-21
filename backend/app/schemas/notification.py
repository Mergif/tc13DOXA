"""In-app notifications."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.enums import NotificationType


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    notification_type: NotificationType
    title: str
    message: str
    recruitment_request_id: UUID | None
    application_id: UUID | None
    interview_id: UUID | None
    read_at: datetime | None
    created_at: datetime
