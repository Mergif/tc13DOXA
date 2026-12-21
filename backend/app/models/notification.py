"""In-app notifications for every role."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, Column, Index, Text, text
from sqlmodel import Field, SQLModel

from app.models.base import created_at_field, enum_field, optional_datetime_field, uuid_pk
from app.models.enums import NotificationType


class Notification(SQLModel, table=True):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(recruitment_request_id, application_id, interview_id) <= 1",
            name="ck_notifications_single_target",
        ),
        Index("ix_notifications_recipient_created", "recipient_id", text("created_at DESC")),
        Index(
            "ix_notifications_recipient_unread",
            "recipient_id",
            postgresql_where=text("read_at IS NULL"),
        ),
        # FK lookups (delete of a request / application / interview, notifications of one target).
        # Partial: most notifications point at no target of that kind.
        *(Index(f"ix_notifications_{column}", column, postgresql_where=text(f"{column} IS NOT NULL"))
          for column in ("recruitment_request_id", "application_id", "interview_id")),
    )

    id: uuid.UUID = uuid_pk()
    recipient_id: uuid.UUID = Field(foreign_key="users.id", nullable=False)
    notification_type: NotificationType = enum_field(NotificationType, "notificationtype")
    title: str = Field(max_length=200, nullable=False)
    message: str = Field(sa_column=Column(Text, nullable=False))
    # At most one context link (CHECK above).
    recruitment_request_id: uuid.UUID | None = Field(default=None, foreign_key="recruitment_requests.id", nullable=True)
    application_id: uuid.UUID | None = Field(default=None, foreign_key="applications.id", nullable=True)
    interview_id: uuid.UUID | None = Field(default=None, foreign_key="interviews.id", nullable=True)
    read_at: datetime | None = optional_datetime_field()
    created_at: datetime = created_at_field()
