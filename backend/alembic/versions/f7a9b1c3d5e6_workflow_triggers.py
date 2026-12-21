"""workflow triggers

Database-level safety net for the approval chain (design decision D12):

  job_profiles            INSERT only if the recruitment request is APPROVED
  recruitment_strategies  INSERT only if the job profile is VALIDATED
  job_postings            becoming PUBLISHED only if request APPROVED, profile
                          VALIDATED, strategy APPROVED and deadline in the future
  applications            INSERT only if the posting is PUBLISHED and the
                          deadline has not passed

The services check the same rules first (to return clear error messages);
these triggers guarantee them even if a script or a future endpoint forgets.
Errors use SQLSTATE 23514 (check_violation) so they surface as IntegrityError.

Revision ID: f7a9b1c3d5e6
Revises: e4f6a8b0c2d4
Create Date: 2026-12-21

"""
from typing import Sequence, Union

from alembic import op


revision: str = "f7a9b1c3d5e6"
down_revision: Union[str, Sequence[str], None] = "e4f6a8b0c2d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TRIGGERS = {
    # name: (table, timing/event, function body)
    "trg_job_profiles_request_approved": (
        "job_profiles",
        "BEFORE INSERT",
        """
        IF NOT EXISTS (
            SELECT 1 FROM recruitment_requests r
            WHERE r.id = NEW.recruitment_request_id AND r.status = 'APPROVED'
        ) THEN
            RAISE EXCEPTION 'A job profile can only be created for an APPROVED recruitment request'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
        """,
    ),
    "trg_recruitment_strategies_profile_validated": (
        "recruitment_strategies",
        "BEFORE INSERT",
        """
        IF NOT EXISTS (
            SELECT 1 FROM job_profiles p
            WHERE p.id = NEW.job_profile_id AND p.status = 'VALIDATED'
        ) THEN
            RAISE EXCEPTION 'A recruitment strategy can only be created for a VALIDATED job profile'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
        """,
    ),
    "trg_job_postings_publish_gate": (
        "job_postings",
        "BEFORE INSERT OR UPDATE OF status",
        """
        IF NEW.status = 'PUBLISHED' AND (TG_OP = 'INSERT' OR OLD.status IS DISTINCT FROM 'PUBLISHED') THEN
            IF NOT EXISTS (
                SELECT 1
                FROM job_profiles p
                JOIN recruitment_requests r ON r.id = p.recruitment_request_id
                JOIN recruitment_strategies s ON s.id = NEW.recruitment_strategy_id
                WHERE p.id = NEW.job_profile_id
                  AND p.status = 'VALIDATED'
                  AND r.status = 'APPROVED'
                  AND s.status = 'APPROVED'
            ) THEN
                RAISE EXCEPTION 'A posting can only be published when its request is APPROVED, its job profile VALIDATED and its strategy APPROVED'
                    USING ERRCODE = 'check_violation';
            END IF;
            IF NEW.application_deadline <= now() THEN
                RAISE EXCEPTION 'A posting cannot be published with an application deadline in the past'
                    USING ERRCODE = 'check_violation';
            END IF;
        END IF;
        RETURN NEW;
        """,
    ),
    "trg_applications_posting_open": (
        "applications",
        "BEFORE INSERT",
        """
        IF NOT EXISTS (
            SELECT 1 FROM job_postings j
            WHERE j.id = NEW.job_posting_id
              AND j.status = 'PUBLISHED'
              AND now() <= j.application_deadline
        ) THEN
            RAISE EXCEPTION 'Applications are only accepted for a PUBLISHED posting before its deadline'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
        """,
    ),
}


def upgrade() -> None:
    for name, (table, event, body) in TRIGGERS.items():
        op.execute(f"CREATE FUNCTION {name}_fn() RETURNS trigger LANGUAGE plpgsql AS $$\nBEGIN{body}END;\n$$")
        op.execute(f"CREATE TRIGGER {name} {event} ON {table} FOR EACH ROW EXECUTE FUNCTION {name}_fn()")


def downgrade() -> None:
    for name, (table, _event, _body) in reversed(list(TRIGGERS.items())):
        op.execute(f"DROP TRIGGER IF EXISTS {name} ON {table}")
        op.execute(f"DROP FUNCTION IF EXISTS {name}_fn()")
