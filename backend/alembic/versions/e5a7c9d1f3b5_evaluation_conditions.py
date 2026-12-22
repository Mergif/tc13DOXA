"""recruitment_requests.evaluation_conditions

What the manager wants the evaluators to focus on. Read only by the author of
the request and by the evaluators (never by the recruiter or the candidate).
Nullable column without default: instant, no table rewrite.

Revision ID: e5a7c9d1f3b5
Revises: d4f6b8c0e2a4
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e5a7c9d1f3b5"
down_revision: Union[str, Sequence[str], None] = "d4f6b8c0e2a4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("recruitment_requests", sa.Column("evaluation_conditions", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("recruitment_requests", "evaluation_conditions")
