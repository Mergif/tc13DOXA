"""AI integration: request assistant drafts + AI screening snapshot

* recruitmentrequeststatus gains DRAFT: a request being written with the AI
  request assistant. Only the manager sees it; HR sees it once submitted.
* recruitment_requests.assistant (JSONB, nullable): the chat with the
  assistant ({"history", "missing", "ready", "quick_replies"}).
* the classic request columns become nullable, but a CHECK keeps them
  required for every status except DRAFT (a draft fills them on submit).
* applications.ai_screening (JSONB, nullable): what the AI said about this
  application: {"cv": indexing state of the CV, "screening": last suggestion}.
  Suggestions only: the recruiter's decision stays in screening_reviews.

Still 13 tables (two columns added, no table).

Revision ID: c3e5a7b9d1f2
Revises: b2d4f6a8c0e1
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3e5a7b9d1f2"
down_revision: Union[str, Sequence[str], None] = "b2d4f6a8c0e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

T = "recruitment_requests"
NEW_NOTIFICATION_TYPES = ("AI_TASK_COMPLETED", "AI_TASK_FAILED")
NULLABLE = ("description", "reason", "responsibilities", "department", "number_of_positions")


def upgrade() -> None:
    # A new enum value cannot be used in the transaction that adds it.
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE recruitmentrequeststatus ADD VALUE IF NOT EXISTS 'DRAFT' BEFORE 'PENDING'")
        for value in NEW_NOTIFICATION_TYPES:
            op.execute(f"ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS '{value}'")

    op.add_column(T, sa.Column("assistant", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_check_constraint(
        "ck_recruitment_requests_assistant", T, "assistant IS NULL OR jsonb_typeof(assistant) = 'object'"
    )
    for column in NULLABLE:
        op.alter_column(T, column, nullable=True)
    op.create_check_constraint(
        "ck_recruitment_requests_complete", T,
        "status::text = 'DRAFT' OR (" + " AND ".join(f"{c} IS NOT NULL" for c in NULLABLE) + ")",
    )
    op.drop_constraint("ck_recruitment_requests_skills", T, type_="check")
    op.create_check_constraint(
        "ck_recruitment_requests_skills", T,
        "jsonb_typeof(required_skills) = 'array' "
        "AND (status::text = 'DRAFT' OR jsonb_array_length(required_skills) > 0)",
    )
    op.drop_constraint("ck_recruitment_requests_reviewed", T, type_="check")
    op.create_check_constraint(
        "ck_recruitment_requests_reviewed", T,
        "status::text IN ('DRAFT', 'PENDING') OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
    )

    op.add_column("applications", sa.Column("ai_screening", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_check_constraint(
        "ck_applications_ai_screening", "applications",
        "ai_screening IS NULL OR jsonb_typeof(ai_screening) = 'object'",
    )


def _drop_enum_values(type_name: str, table: str, column: str, values: tuple[str, ...]) -> None:
    """Postgres cannot drop an enum value: rebuild the type without them (rows using them must be gone)."""
    bind = op.get_bind()
    keep = [r[0] for r in bind.execute(sa.text(
        "SELECT enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
        "WHERE t.typname = :t ORDER BY e.enumsortorder"), {"t": type_name})
        if r[0] not in values]
    op.execute(f"ALTER TYPE {type_name} RENAME TO {type_name}_old")
    op.execute(f"CREATE TYPE {type_name} AS ENUM (" + ", ".join(f"'{v}'" for v in keep) + ")")
    op.execute(f"ALTER TABLE {table} ALTER COLUMN {column} DROP DEFAULT")
    op.execute(f"ALTER TABLE {table} ALTER COLUMN {column} TYPE {type_name} USING {column}::text::{type_name}")
    op.execute(f"DROP TYPE {type_name}_old")


def downgrade() -> None:
    op.execute("DELETE FROM notifications WHERE notification_type::text IN ('AI_TASK_COMPLETED', 'AI_TASK_FAILED')")
    _drop_enum_values("notificationtype", "notifications", "notification_type", NEW_NOTIFICATION_TYPES)
    op.drop_constraint("ck_applications_ai_screening", "applications", type_="check")
    op.drop_column("applications", "ai_screening")

    op.execute(f"DELETE FROM {T} WHERE status::text = 'DRAFT'")  # drafts cannot exist without the value
    # Constraints that compare status must go before the type change (recreated below).
    for name in ("reviewed", "skills", "complete", "comment_required"):
        op.drop_constraint(f"ck_recruitment_requests_{name}", T, type_="check")
    for column in NULLABLE:
        op.alter_column(T, column, nullable=False)
    op.drop_constraint("ck_recruitment_requests_assistant", T, type_="check")
    op.drop_column(T, "assistant")
    _drop_enum_values("recruitmentrequeststatus", T, "status", ("DRAFT",))
    op.create_check_constraint(
        "ck_recruitment_requests_reviewed", T,
        "status = 'PENDING' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_recruitment_requests_comment_required", T,
        "status NOT IN ('REJECTED', 'NEEDS_CLARIFICATION') OR hr_comment IS NOT NULL",
    )
    op.create_check_constraint(
        "ck_recruitment_requests_skills", T,
        "jsonb_typeof(required_skills) = 'array' AND jsonb_array_length(required_skills) > 0",
    )
