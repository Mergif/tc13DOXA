"""B-tree indexes for the lookups the code runs

* job_postings(recruitment_request_id): the only index was partial (active
  postings), unusable for lookups by request in any status, the manager's
  visibility join and FK checks when a draft request is deleted.
* notifications(recruitment_request_id | application_id | interview_id),
  partial WHERE ... IS NOT NULL: FK checks on delete + "notifications of X".
* recruitment_requests(requested_by, created_at DESC) replaces
  (requested_by): a manager's requests, filtered and sorted by one index.

Built CONCURRENTLY (outside a transaction): no table lock on the live database.

Revision ID: d4f6b8c0e2a4
Revises: c3e5a7b9d1f2
"""
from typing import Sequence, Union

from alembic import op

revision: str = "d4f6b8c0e2a4"
down_revision: Union[str, Sequence[str], None] = "c3e5a7b9d1f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NOTIFICATION_TARGETS = ("recruitment_request_id", "application_id", "interview_id")


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_job_postings_recruitment_request_id "
                   "ON job_postings (recruitment_request_id)")
        for column in NOTIFICATION_TARGETS:
            op.execute(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_notifications_{column} "
                       f"ON notifications ({column}) WHERE {column} IS NOT NULL")
        op.execute("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_recruitment_requests_requested_by_created "
                   "ON recruitment_requests (requested_by, created_at DESC)")
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_recruitment_requests_requested_by")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_recruitment_requests_requested_by "
                   "ON recruitment_requests (requested_by)")
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_recruitment_requests_requested_by_created")
        for column in NOTIFICATION_TARGETS:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS ix_notifications_{column}")
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_job_postings_recruitment_request_id")
