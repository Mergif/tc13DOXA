"""The recruiter no longer rates candidates: screening_reviews.score is optional

Drops ck_screening_reviews_score_required. The column, its 0-100 range check and
the scores already saved stay.

Revision ID: b7d9f1a3c5e8
Revises: a1c3e5f7b9d2
"""
from typing import Sequence, Union

from alembic import op

revision: str = "b7d9f1a3c5e8"
down_revision: Union[str, Sequence[str], None] = "a1c3e5f7b9d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_screening_reviews_score_required", "screening_reviews", type_="check")


def downgrade() -> None:
    # NOT VALID: reviews saved without a score meanwhile must not block the downgrade.
    op.execute("ALTER TABLE screening_reviews ADD CONSTRAINT ck_screening_reviews_score_required "
               "CHECK (result = 'NEEDS_INFORMATION' OR score IS NOT NULL) NOT VALID")
