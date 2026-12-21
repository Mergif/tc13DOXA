"""add internal evaluator coordinator role

Revision ID: c21d769a4b11
Revises: a4b82f91c6d3
Create Date: 2026-12-21

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c21d769a4b11"
down_revision: Union[str, Sequence[str], None] = "a4b82f91c6d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


OLD_ROLE_VALUES = (
    "MANAGER",
    "RECRUITER",
    "HR_DIRECTOR",
    "OPERATIONAL_EVALUATOR",
    "HR_EVALUATOR",
    "CANDIDATE",
)


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'INTERNAL_EVALUATOR'")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    # PostgreSQL cannot drop one enum label directly. Refuse to discard role
    # assignments; the operator must reassign those users before downgrading.
    assigned_count = op.get_bind().execute(
        sa.text("SELECT count(*) FROM users WHERE role::text = 'INTERNAL_EVALUATOR'")
    ).scalar_one()
    if assigned_count:
        raise RuntimeError(
            "Cannot downgrade: reassign users with INTERNAL_EVALUATOR role before reverting this migration."
        )

    op.execute("CREATE TYPE userrole_without_internal_evaluator AS ENUM (" + ", ".join(
        "'" + value + "'" for value in OLD_ROLE_VALUES
    ) + ")")
    op.execute(
        "ALTER TABLE users ALTER COLUMN role TYPE userrole_without_internal_evaluator "
        "USING role::text::userrole_without_internal_evaluator"
    )
    op.execute("DROP TYPE userrole")
    op.execute("ALTER TYPE userrole_without_internal_evaluator RENAME TO userrole")
