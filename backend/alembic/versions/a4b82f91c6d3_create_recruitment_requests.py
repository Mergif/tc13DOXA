"""create recruitment requests

Revision ID: a4b82f91c6d3
Revises: 606cc77e0408
Create Date: 2026-12-21

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a4b82f91c6d3"
down_revision: Union[str, Sequence[str], None] = "606cc77e0408"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


request_status = sa.Enum(
    "PENDING",
    "APPROVED",
    "REJECTED",
    "NEEDS_CLARIFICATION",
    name="recruitmentrequeststatus",
)


def upgrade() -> None:
    op.create_table(
        "recruitment_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.String(length=5000), nullable=False),
        sa.Column("department", sa.String(length=100), nullable=False),
        sa.Column("number_of_positions", sa.Integer(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("status", request_status, nullable=False),
        sa.Column("hr_comment", sa.String(length=4000), nullable=True),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], name="fk_recruitment_requests_requested_by_users"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], name="fk_recruitment_requests_reviewed_by_users"),
        sa.CheckConstraint("number_of_positions > 0", name="check_positive_number_of_positions"),
        sa.PrimaryKeyConstraint("id", name="pk_recruitment_requests"),
    )
    op.create_index(
        "ix_recruitment_requests_requested_by",
        "recruitment_requests",
        ["requested_by"],
        unique=False,
    )
    op.create_index(
        "ix_recruitment_requests_status",
        "recruitment_requests",
        ["status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_recruitment_requests_status", table_name="recruitment_requests")
    op.drop_index("ix_recruitment_requests_requested_by", table_name="recruitment_requests")
    op.drop_table("recruitment_requests")
    request_status.drop(op.get_bind(), checkfirst=True)
