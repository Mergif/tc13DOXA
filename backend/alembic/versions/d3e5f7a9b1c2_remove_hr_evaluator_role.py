"""remove hr evaluator role

The specification defines six spaces; HR_EVALUATOR is not one of them.
Deletes the seeded demo account hr.evaluator@doxa.local (nothing references
users yet), refuses to continue if any other user still has the role, then
rebuilds the userrole type without the label.

Revision ID: d3e5f7a9b1c2
Revises: c21d769a4b11
Create Date: 2026-12-21

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d3e5f7a9b1c2"
down_revision: Union[str, Sequence[str], None] = "c21d769a4b11"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


REMAINING_ROLES = (
    "MANAGER",
    "RECRUITER",
    "HR_DIRECTOR",
    "OPERATIONAL_EVALUATOR",
    "CANDIDATE",
    "INTERNAL_EVALUATOR",
)
SEEDED_HR_EVALUATOR_EMAIL = "hr.evaluator@doxa.local"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    bind.execute(
        sa.text("DELETE FROM users WHERE email = :email AND role::text = 'HR_EVALUATOR'"),
        {"email": SEEDED_HR_EVALUATOR_EMAIL},
    )
    remaining = bind.execute(
        sa.text("SELECT count(*) FROM users WHERE role::text = 'HR_EVALUATOR'")
    ).scalar_one()
    if remaining:
        raise RuntimeError(
            f"Cannot remove HR_EVALUATOR: {remaining} user(s) still have this role. "
            "Reassign them before running this migration."
        )

    values = ", ".join(f"'{value}'" for value in REMAINING_ROLES)
    op.execute(f"CREATE TYPE userrole_new AS ENUM ({values})")
    op.execute("ALTER TABLE users ALTER COLUMN role TYPE userrole_new USING role::text::userrole_new")
    op.execute("DROP TYPE userrole")
    op.execute("ALTER TYPE userrole_new RENAME TO userrole")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    # The deleted demo account is not recreated; run the seed script if needed.
    op.execute("ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'HR_EVALUATOR'")
