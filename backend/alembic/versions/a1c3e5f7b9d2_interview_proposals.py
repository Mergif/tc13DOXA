"""AI interview proposals on applications

* applications.interview_proposals (JSONB, nullable): the AI's ranked
  "evaluator panel + time slot" options for the next interview (step 7).
  Suggestions only: the internal evaluator confirms one, which creates the
  interview through the normal path.

Still 13 tables (one column added, no table).

Revision ID: a1c3e5f7b9d2
Revises: e5a7c9d1f3b5
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a1c3e5f7b9d2"
down_revision: Union[str, Sequence[str], None] = "e5a7c9d1f3b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("applications",
                  sa.Column("interview_proposals", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_check_constraint(
        "ck_applications_interview_proposals", "applications",
        "interview_proposals IS NULL OR jsonb_typeof(interview_proposals) = 'object'",
    )


def downgrade() -> None:
    op.drop_constraint("ck_applications_interview_proposals", "applications", type_="check")
    op.drop_column("applications", "interview_proposals")
