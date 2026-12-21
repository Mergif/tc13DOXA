"""extend application status values for interviews and final decisions

Revision ID: b8537ca4e10d
Revises: fd0936d9bdcc
"""
from typing import Sequence, Union

from alembic import context, op
from sqlalchemy import inspect

revision: str = "b8537ca4e10d"
down_revision: Union[str, Sequence[str], None] = "fd0936d9bdcc"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if context.get_context().dialect.name == "postgresql":
        enum_names = {enum["name"] for enum in inspect(op.get_bind()).get_enums()}
        if "applicationstatus" in enum_names:
            op.execute("ALTER TYPE applicationstatus ADD VALUE IF NOT EXISTS 'INTERVIEWING'")
            op.execute("ALTER TYPE applicationstatus ADD VALUE IF NOT EXISTS 'EVALUATION_PENDING'")
            op.execute("ALTER TYPE applicationstatus ADD VALUE IF NOT EXISTS 'ACCEPTED'")


def downgrade() -> None:
    pass
