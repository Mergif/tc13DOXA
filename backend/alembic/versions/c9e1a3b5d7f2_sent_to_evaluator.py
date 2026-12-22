"""applications.sent_to_evaluator_at

The recruiter now sends each shortlisted candidate to the internal evaluator
(interview coordinator); before that the coordinator does not see the application.
Applications already past the screening were visible to the coordinator: they
count as sent.

Revision ID: c9e1a3b5d7f2
Revises: b7d9f1a3c5e8
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c9e1a3b5d7f2"
down_revision: Union[str, Sequence[str], None] = "b7d9f1a3c5e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("applications", sa.Column("sent_to_evaluator_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE applications SET sent_to_evaluator_at = updated_at "
               "WHERE status NOT IN ('SUBMITTED', 'UNDER_REVIEW', 'NEEDS_INFORMATION')")


def downgrade() -> None:
    op.drop_column("applications", "sent_to_evaluator_at")
