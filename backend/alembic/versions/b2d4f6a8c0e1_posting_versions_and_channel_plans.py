"""posting versions and channel plans (steps 3-4)

Reshapes the three (empty) step 3-4 tables for the AI-assisted workflow,
keeping the database at 13 tables:

    job_profiles            -> job_posting_versions  (immutable AI/manual versions)
    recruitment_strategies  -> channel_plans         (AI channel recommendations + captions)
    job_postings            -> job_postings          (header: status, current version, HR decision)

Also:
  * recruitment_requests.job_request (JSONB, nullable): the structured request
    the AI service needs to draft a posting;
  * jobpostingstatus gets the HR review statuses; new types
    postingversionsource and reviewdecision; jobprofilestatus and
    recruitmentstrategystatus are dropped;
  * notificationtype: JOB_PROFILE_* / STRATEGY_* become POSTING_*;
  * the job_profiles / recruitment_strategies / publish triggers are replaced
    by three guard triggers (see TRIGGERS below).

The upgrade refuses to run if the old tables contain rows (nothing to migrate
on Neon at the time of writing). The downgrade restores the previous schema
and refuses to run if the new tables contain rows.

Revision ID: b2d4f6a8c0e1
Revises: f7a9b1c3d5e6
Create Date: 2026-12-21

"""
from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "b2d4f6a8c0e1"
down_revision: Union[str, Sequence[str], None] = "f7a9b1c3d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


NEW_ENUMS = {
    "jobpostingstatus": ("DRAFT", "PENDING_HR", "HR_APPROVED", "HR_REFUSED", "PUBLISHED", "CLOSED", "CANCELLED"),
    "postingversionsource": ("AI_DRAFT", "AI_REGENERATE", "MANUAL_EDIT"),
    "reviewdecision": ("PENDING", "APPROVED", "REFUSED"),
}
OLD_ENUMS = {
    "jobprofilestatus": ("DRAFT", "SUBMITTED", "CHANGES_REQUESTED", "VALIDATED", "ARCHIVED"),
    "recruitmentstrategystatus": ("DRAFT", "SUBMITTED", "CHANGES_REQUESTED", "APPROVED", "ARCHIVED"),
    "jobpostingstatus": ("DRAFT", "PUBLISHED", "CLOSED", "CANCELLED"),
}
_NOTIF_COMMON_HEAD = ("REQUEST_SUBMITTED", "REQUEST_APPROVED", "REQUEST_REJECTED", "REQUEST_CLARIFICATION_NEEDED")
_NOTIF_COMMON_TAIL = (
    "APPLICATION_RECEIVED", "APPLICATION_STATUS_CHANGED", "MANAGER_INPUT_REQUESTED",
    "INTERVIEW_SCHEDULED", "INTERVIEW_UPDATED", "EVALUATION_ASSIGNED", "EVALUATION_SUBMITTED",
    "APPLICATIONS_FORWARDED_TO_HR", "MANAGER_DECISION_RECORDED", "FINAL_DECISION",
)
NEW_NOTIFICATION_TYPES = (
    *_NOTIF_COMMON_HEAD, "POSTING_SUBMITTED", "POSTING_REVIEWED", "RUBRIC_REQUESTED", "POSTING_PUBLISHED",
    *_NOTIF_COMMON_TAIL,
)
OLD_NOTIFICATION_TYPES = (
    *_NOTIF_COMMON_HEAD, "JOB_PROFILE_SUBMITTED", "JOB_PROFILE_REVIEWED", "RUBRIC_REQUESTED",
    "STRATEGY_SUBMITTED", "STRATEGY_REVIEWED", *_NOTIF_COMMON_TAIL,
)
NOTIF_UP = {
    "JOB_PROFILE_SUBMITTED": "POSTING_SUBMITTED", "STRATEGY_SUBMITTED": "POSTING_SUBMITTED",
    "JOB_PROFILE_REVIEWED": "POSTING_REVIEWED", "STRATEGY_REVIEWED": "POSTING_REVIEWED",
}
NOTIF_DOWN = {
    "POSTING_SUBMITTED": "JOB_PROFILE_SUBMITTED", "POSTING_REVIEWED": "JOB_PROFILE_REVIEWED",
    "POSTING_PUBLISHED": "STRATEGY_REVIEWED",
}

_EDITABLE = "('DRAFT', 'HR_REFUSED')"

TRIGGERS = {
    # ------------------------------------------------------------------ postings
    "trg_job_postings_guard": (
        "job_postings",
        "BEFORE INSERT OR UPDATE",
        f"""
        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'DRAFT' THEN
                RAISE EXCEPTION 'A posting is created as DRAFT' USING ERRCODE = 'check_violation';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM recruitment_requests r
                           WHERE r.id = NEW.recruitment_request_id AND r.status = 'APPROVED') THEN
                RAISE EXCEPTION 'A posting can only be created for an APPROVED recruitment request'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END IF;

        IF NEW.recruitment_request_id IS DISTINCT FROM OLD.recruitment_request_id THEN
            RAISE EXCEPTION 'The recruitment request of a posting cannot change' USING ERRCODE = 'check_violation';
        END IF;
        IF OLD.status NOT IN {_EDITABLE}
           AND (NEW.current_version_id IS DISTINCT FROM OLD.current_version_id
                OR NEW.channel_plan_id IS DISTINCT FROM OLD.channel_plan_id) THEN
            RAISE EXCEPTION 'The version and channel plan of a posting are frozen once submitted to HR'
                USING ERRCODE = 'check_violation';
        END IF;

        IF NEW.status IS DISTINCT FROM OLD.status THEN
            IF NOT (
                (OLD.status IN {_EDITABLE} AND NEW.status IN ('PENDING_HR', 'CANCELLED'))
             OR (OLD.status = 'HR_REFUSED' AND NEW.status = 'DRAFT')
             OR (OLD.status = 'PENDING_HR' AND NEW.status IN ('HR_APPROVED', 'HR_REFUSED', 'CANCELLED'))
             OR (OLD.status = 'HR_APPROVED' AND NEW.status IN ('PUBLISHED', 'CANCELLED'))
             OR (OLD.status = 'PUBLISHED' AND NEW.status = 'CLOSED')
            ) THEN
                RAISE EXCEPTION 'A posting cannot go from % to %', OLD.status, NEW.status
                    USING ERRCODE = 'check_violation';
            END IF;
            IF NEW.status IN ('PENDING_HR', 'HR_APPROVED', 'PUBLISHED') AND NOT EXISTS (
                SELECT 1 FROM job_posting_versions v JOIN channel_plans c ON c.posting_version_id = v.id
                WHERE v.id = NEW.current_version_id AND v.decision = 'APPROVED'
                  AND c.id = NEW.channel_plan_id AND c.decision = 'APPROVED'
            ) THEN
                RAISE EXCEPTION 'The current version and its channel plan must both be APPROVED by the recruiter'
                    USING ERRCODE = 'check_violation';
            END IF;
            IF NEW.status = 'PUBLISHED' THEN
                IF NOT EXISTS (SELECT 1 FROM recruitment_requests r
                               WHERE r.id = NEW.recruitment_request_id AND r.status = 'APPROVED') THEN
                    RAISE EXCEPTION 'The recruitment request is no longer APPROVED' USING ERRCODE = 'check_violation';
                END IF;
                IF NEW.application_deadline IS NULL OR NEW.application_deadline <= now() THEN
                    RAISE EXCEPTION 'A posting cannot be published with an application deadline in the past'
                        USING ERRCODE = 'check_violation';
                END IF;
            END IF;
        END IF;
        RETURN NEW;
        """,
    ),
    # ------------------------------------------------------------------ versions
    "trg_job_posting_versions_guard": (
        "job_posting_versions",
        "BEFORE INSERT OR UPDATE",
        f"""
        IF TG_OP = 'INSERT' THEN
            IF NEW.decision <> 'PENDING' THEN
                RAISE EXCEPTION 'A new version starts PENDING' USING ERRCODE = 'check_violation';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM job_postings p WHERE p.id = NEW.posting_id AND p.status IN {_EDITABLE}) THEN
                RAISE EXCEPTION 'New versions can only be added while the posting is DRAFT or HR_REFUSED'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END IF;

        IF ROW(NEW.posting_id, NEW.version_no, NEW.source, NEW.base_version_id, NEW.instruction, NEW.content,
               NEW.title, NEW.language, NEW.terms, NEW.missing, NEW.ready, NEW.tokens, NEW.created_by, NEW.created_at)
           IS DISTINCT FROM
           ROW(OLD.posting_id, OLD.version_no, OLD.source, OLD.base_version_id, OLD.instruction, OLD.content,
               OLD.title, OLD.language, OLD.terms, OLD.missing, OLD.ready, OLD.tokens, OLD.created_by, OLD.created_at)
        THEN
            RAISE EXCEPTION 'A posting version cannot be modified: save a new version instead'
                USING ERRCODE = 'check_violation';
        END IF;
        IF ROW(NEW.decision, NEW.decision_comment, NEW.decided_by, NEW.decided_at)
           IS DISTINCT FROM ROW(OLD.decision, OLD.decision_comment, OLD.decided_by, OLD.decided_at) THEN
            IF OLD.decision <> 'PENDING' THEN
                RAISE EXCEPTION 'This version was already %', OLD.decision USING ERRCODE = 'check_violation';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM job_postings p
                           WHERE p.id = NEW.posting_id AND p.status IN {_EDITABLE} AND p.current_version_id = NEW.id) THEN
                RAISE EXCEPTION 'Only the current version of a DRAFT or HR_REFUSED posting can be decided'
                    USING ERRCODE = 'check_violation';
            END IF;
        END IF;
        RETURN NEW;
        """,
    ),
    # ------------------------------------------------------------------ channel plans
    "trg_channel_plans_guard": (
        "channel_plans",
        "BEFORE INSERT OR UPDATE",
        f"""
        IF TG_OP = 'INSERT' THEN
            IF NEW.decision <> 'PENDING' THEN
                RAISE EXCEPTION 'A new channel plan starts PENDING' USING ERRCODE = 'check_violation';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM job_posting_versions v JOIN job_postings p ON p.id = v.posting_id
                           WHERE v.id = NEW.posting_version_id AND v.decision = 'APPROVED'
                             AND p.status IN {_EDITABLE}) THEN
                RAISE EXCEPTION 'A channel plan needs an APPROVED version of a DRAFT or HR_REFUSED posting'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END IF;

        IF ROW(NEW.posting_version_id, NEW.strategy_note, NEW.warnings, NEW.tokens, NEW.created_by, NEW.created_at)
           IS DISTINCT FROM
           ROW(OLD.posting_version_id, OLD.strategy_note, OLD.warnings, OLD.tokens, OLD.created_by, OLD.created_at)
        THEN
            RAISE EXCEPTION 'The AI part of a channel plan cannot be modified' USING ERRCODE = 'check_violation';
        END IF;
        -- AI fields of every channel (everything except the recruiter/publication keys) are frozen
        IF (SELECT coalesce(jsonb_agg(e - 'selected' - 'final_caption' - 'published_at' - 'external_url' ORDER BY i), '[]')
            FROM jsonb_array_elements(NEW.channels) WITH ORDINALITY AS t(e, i))
           IS DISTINCT FROM
           (SELECT coalesce(jsonb_agg(e - 'selected' - 'final_caption' - 'published_at' - 'external_url' ORDER BY i), '[]')
            FROM jsonb_array_elements(OLD.channels) WITH ORDINALITY AS t(e, i))
        THEN
            RAISE EXCEPTION 'AI recommendations and captions cannot be modified (only selected and final_caption)'
                USING ERRCODE = 'check_violation';
        END IF;

        IF OLD.decision <> 'PENDING' THEN
            IF ROW(NEW.decision, NEW.decision_comment, NEW.decided_by, NEW.decided_at)
               IS DISTINCT FROM ROW(OLD.decision, OLD.decision_comment, OLD.decided_by, OLD.decided_at)
            THEN
                RAISE EXCEPTION 'This channel plan was already %', OLD.decision USING ERRCODE = 'check_violation';
            END IF;
            -- after the decision only the publication record (published_at, external_url) may change
            IF (SELECT jsonb_agg(e - 'published_at' - 'external_url' ORDER BY i)
                FROM jsonb_array_elements(NEW.channels) WITH ORDINALITY AS t(e, i))
               IS DISTINCT FROM
               (SELECT jsonb_agg(e - 'published_at' - 'external_url' ORDER BY i)
                FROM jsonb_array_elements(OLD.channels) WITH ORDINALITY AS t(e, i))
            THEN
                RAISE EXCEPTION 'Channel selections and captions are frozen once the plan is %', OLD.decision
                    USING ERRCODE = 'check_violation';
            END IF;
        ELSIF NEW.decision IS DISTINCT FROM OLD.decision OR NEW.channels IS DISTINCT FROM OLD.channels THEN
            IF NOT EXISTS (SELECT 1 FROM job_posting_versions v JOIN job_postings p ON p.id = v.posting_id
                           WHERE v.id = NEW.posting_version_id AND p.current_version_id = v.id
                             AND p.status IN {_EDITABLE}) THEN
                RAISE EXCEPTION 'Only plans of the current version of a DRAFT or HR_REFUSED posting can be changed'
                    USING ERRCODE = 'check_violation';
            END IF;
        END IF;
        RETURN NEW;
        """,
    ),
}

# Triggers of revision f7a9b1c3d5e6 replaced here (restored by downgrade).
OLD_TRIGGERS = {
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
}


def _create_triggers(triggers: dict) -> None:
    for name, (table, event, body) in triggers.items():
        op.execute(f"CREATE FUNCTION {name}_fn() RETURNS trigger LANGUAGE plpgsql AS $$\nBEGIN{body}END;\n$$")
        op.execute(f"CREATE TRIGGER {name} {event} ON {table} FOR EACH ROW EXECUTE FUNCTION {name}_fn()")


def _drop_triggers(triggers: dict) -> None:
    for name, (table, _event, _body) in reversed(list(triggers.items())):
        op.execute(f"DROP TRIGGER IF EXISTS {name} ON {table}")
        op.execute(f"DROP FUNCTION IF EXISTS {name}_fn()")


def _refuse_if_rows(tables: tuple[str, ...], direction: str) -> None:
    bind = op.get_bind()
    for table in tables:
        count = bind.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar_one()
        if count:
            raise RuntimeError(
                f"{table} has {count} row(s); this {direction} only reshapes empty tables. "
                "Migrate the data by hand first."
            )


def _enum(name: str, values: tuple[str, ...]) -> postgresql.ENUM:
    return postgresql.ENUM(*values, name=name, create_type=False)


def _swap_notification_types(new_values: tuple[str, ...], mapping: dict[str, str]) -> None:
    labels = ", ".join(f"'{v}'" for v in new_values)
    case = " ".join(f"WHEN '{a}' THEN '{b}'" for a, b in mapping.items())
    op.execute(f"CREATE TYPE notificationtype_new AS ENUM ({labels})")
    op.execute(
        "ALTER TABLE notifications ALTER COLUMN notification_type TYPE notificationtype_new USING "
        f"(CASE notification_type::text {case} ELSE notification_type::text END)::notificationtype_new"
    )
    op.execute("DROP TYPE notificationtype")
    op.execute("ALTER TYPE notificationtype_new RENAME TO notificationtype")


def upgrade() -> None:
    _refuse_if_rows(("job_postings", "recruitment_strategies", "job_profiles"), "upgrade")

    # ---- remove the old step 3-4 tables
    op.drop_constraint("fk_applications_job_posting_id_job_postings", "applications", type_="foreignkey")
    _drop_triggers(OLD_TRIGGERS)
    op.drop_table("job_postings")
    op.drop_table("recruitment_strategies")
    op.drop_table("job_profiles")
    for name in OLD_ENUMS:
        op.execute(f"DROP TYPE {name}")

    # ---- types
    for name, values in NEW_ENUMS.items():
        postgresql.ENUM(*values, name=name).create(op.get_bind(), checkfirst=True)
    _swap_notification_types(NEW_NOTIFICATION_TYPES, NOTIF_UP)

    # ---- structured request for the AI service
    op.add_column("recruitment_requests", sa.Column("job_request", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_check_constraint(
        "ck_recruitment_requests_job_request", "recruitment_requests",
        "job_request IS NULL OR jsonb_typeof(job_request) = 'object'",
    )

    # ---- job_postings (header)
    op.create_table(
        "job_postings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recruitment_request_id", sa.Uuid(), nullable=False),
        sa.Column("status", _enum("jobpostingstatus", NEW_ENUMS["jobpostingstatus"]), server_default="DRAFT", nullable=False),
        sa.Column("current_version_id", sa.Uuid(), nullable=True),
        sa.Column("channel_plan_id", sa.Uuid(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("hr_comment", sa.Text(), nullable=True),
        sa.Column("hr_decided_by", sa.Uuid(), nullable=True),
        sa.Column("hr_decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("required_document_types", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text('\'["CV"]\'::jsonb'), nullable=False),
        sa.Column("application_deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by", sa.Uuid(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("evaluation_rubric", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("rubric_prepared_by", sa.Uuid(), nullable=True),
        sa.Column("rubric_prepared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("channel_plan_id IS NULL OR current_version_id IS NOT NULL", name="ck_job_postings_plan_needs_version"),
        sa.CheckConstraint(
            "status NOT IN ('PENDING_HR', 'HR_APPROVED', 'HR_REFUSED', 'PUBLISHED', 'CLOSED') OR "
            "(current_version_id IS NOT NULL AND channel_plan_id IS NOT NULL AND submitted_at IS NOT NULL)",
            name="ck_job_postings_submitted",
        ),
        sa.CheckConstraint(
            "status NOT IN ('HR_APPROVED', 'HR_REFUSED', 'PUBLISHED', 'CLOSED') "
            "OR (hr_decided_by IS NOT NULL AND hr_decided_at IS NOT NULL)",
            name="ck_job_postings_hr_decided",
        ),
        sa.CheckConstraint(
            "status <> 'HR_REFUSED' OR (hr_comment IS NOT NULL AND btrim(hr_comment) <> '')",
            name="ck_job_postings_hr_refusal_comment",
        ),
        sa.CheckConstraint(
            "status NOT IN ('PUBLISHED', 'CLOSED') OR "
            "(published_at IS NOT NULL AND published_by IS NOT NULL AND application_deadline IS NOT NULL)",
            name="ck_job_postings_published",
        ),
        sa.CheckConstraint("status NOT IN ('CLOSED', 'CANCELLED') OR closed_at IS NOT NULL", name="ck_job_postings_closed"),
        sa.CheckConstraint("published_at IS NULL OR application_deadline > published_at", name="ck_job_postings_deadline"),
        sa.CheckConstraint(
            "jsonb_typeof(required_document_types) = 'array' AND required_document_types ? 'CV'",
            name="ck_job_postings_required_docs",
        ),
        sa.CheckConstraint(
            "(evaluation_rubric IS NULL) = (rubric_prepared_by IS NULL) "
            "AND (rubric_prepared_by IS NULL) = (rubric_prepared_at IS NULL)",
            name="ck_job_postings_rubric_author",
        ),
        sa.CheckConstraint(
            "evaluation_rubric IS NULL OR "
            "(jsonb_typeof(evaluation_rubric) = 'array' AND jsonb_array_length(evaluation_rubric) > 0)",
            name="ck_job_postings_rubric_array",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_job_postings_created_by_users")),
        sa.ForeignKeyConstraint(["hr_decided_by"], ["users.id"], name=op.f("fk_job_postings_hr_decided_by_users")),
        sa.ForeignKeyConstraint(["published_by"], ["users.id"], name=op.f("fk_job_postings_published_by_users")),
        sa.ForeignKeyConstraint(
            ["recruitment_request_id"], ["recruitment_requests.id"],
            name=op.f("fk_job_postings_recruitment_request_id_recruitment_requests"),
        ),
        sa.ForeignKeyConstraint(["rubric_prepared_by"], ["users.id"], name=op.f("fk_job_postings_rubric_prepared_by_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_postings")),
    )
    op.create_index(
        "ux_job_postings_one_active", "job_postings", ["recruitment_request_id"], unique=True,
        postgresql_where=sa.text("status NOT IN ('CLOSED', 'CANCELLED')"),
    )
    op.create_index("ix_job_postings_status_deadline", "job_postings", ["status", "application_deadline"], unique=False)

    # ---- job_posting_versions
    op.create_table(
        "job_posting_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("posting_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.SmallInteger(), nullable=False),
        sa.Column("source", _enum("postingversionsource", NEW_ENUMS["postingversionsource"]), nullable=False),
        sa.Column("base_version_id", sa.Uuid(), nullable=True),
        sa.Column("instruction", sa.Text(), nullable=True),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("language", sa.String(length=2), nullable=False),
        sa.Column("terms", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("missing", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("ready", sa.Boolean(), nullable=False),
        sa.Column("decision", _enum("reviewdecision", NEW_ENUMS["reviewdecision"]), server_default="PENDING", nullable=False),
        sa.Column("decision_comment", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("version_no >= 1", name="ck_job_posting_versions_version_no"),
        sa.CheckConstraint("btrim(title) <> ''", name="ck_job_posting_versions_title"),
        sa.CheckConstraint("language IN ('fr', 'en')", name="ck_job_posting_versions_language"),
        sa.CheckConstraint("jsonb_typeof(content) = 'object'", name="ck_job_posting_versions_content"),
        sa.CheckConstraint("jsonb_typeof(terms) = 'object'", name="ck_job_posting_versions_terms"),
        sa.CheckConstraint(
            "jsonb_typeof(missing) = 'array' AND ready = (jsonb_array_length(missing) = 0)",
            name="ck_job_posting_versions_ready_matches_missing",
        ),
        sa.CheckConstraint("decision <> 'APPROVED' OR ready", name="ck_job_posting_versions_approve_only_ready"),
        sa.CheckConstraint(
            "(decision = 'PENDING') = (decided_by IS NULL) AND (decided_by IS NULL) = (decided_at IS NULL)",
            name="ck_job_posting_versions_decided",
        ),
        sa.CheckConstraint(
            "source <> 'AI_REGENERATE' OR "
            "(base_version_id IS NOT NULL AND instruction IS NOT NULL AND btrim(instruction) <> '')",
            name="ck_job_posting_versions_regenerate",
        ),
        sa.CheckConstraint("tokens >= 0", name="ck_job_posting_versions_tokens"),
        sa.ForeignKeyConstraint(
            ["base_version_id", "posting_id"], ["job_posting_versions.id", "job_posting_versions.posting_id"],
            name="fk_job_posting_versions_base_same_posting",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_job_posting_versions_created_by_users")),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], name=op.f("fk_job_posting_versions_decided_by_users")),
        sa.ForeignKeyConstraint(["posting_id"], ["job_postings.id"], name=op.f("fk_job_posting_versions_posting_id_job_postings")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_posting_versions")),
        sa.UniqueConstraint("id", "posting_id", name=op.f("uq_job_posting_versions_id_posting_id")),
        sa.UniqueConstraint("posting_id", "version_no", name=op.f("uq_job_posting_versions_posting_id_version_no")),
    )

    # ---- channel_plans
    op.create_table(
        "channel_plans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("posting_version_id", sa.Uuid(), nullable=False),
        sa.Column("strategy_note", sa.Text(), server_default="", nullable=False),
        sa.Column("warnings", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("channels", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("decision", _enum("reviewdecision", NEW_ENUMS["reviewdecision"]), server_default="PENDING", nullable=False),
        sa.Column("decision_comment", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "jsonb_typeof(channels) = 'array' AND jsonb_array_length(channels) > 0", name="ck_channel_plans_channels",
        ),
        sa.CheckConstraint("jsonb_typeof(warnings) = 'array'", name="ck_channel_plans_warnings"),
        sa.CheckConstraint(
            "decision <> 'APPROVED' OR channels @> '[{\"selected\": true}]'",
            name="ck_channel_plans_approved_has_selection",
        ),
        sa.CheckConstraint(
            "(decision = 'PENDING') = (decided_by IS NULL) AND (decided_by IS NULL) = (decided_at IS NULL)",
            name="ck_channel_plans_decided",
        ),
        sa.CheckConstraint("tokens >= 0", name="ck_channel_plans_tokens"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_channel_plans_created_by_users")),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], name=op.f("fk_channel_plans_decided_by_users")),
        sa.ForeignKeyConstraint(
            ["posting_version_id"], ["job_posting_versions.id"],
            name=op.f("fk_channel_plans_posting_version_id_job_posting_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_channel_plans")),
        sa.UniqueConstraint("id", "posting_version_id", name=op.f("uq_channel_plans_id_posting_version_id")),
    )
    op.create_index(op.f("ix_channel_plans_posting_version_id"), "channel_plans", ["posting_version_id"], unique=False)

    # ---- FK cycle: the header points at its current version and submitted plan
    op.create_foreign_key(
        "fk_job_postings_current_version", "job_postings", "job_posting_versions",
        ["current_version_id", "id"], ["id", "posting_id"],
    )
    op.create_foreign_key(
        "fk_job_postings_channel_plan", "job_postings", "channel_plans",
        ["channel_plan_id", "current_version_id"], ["id", "posting_version_id"],
    )
    op.create_foreign_key(
        "fk_applications_job_posting_id_job_postings", "applications", "job_postings", ["job_posting_id"], ["id"],
    )

    _create_triggers(TRIGGERS)


def downgrade() -> None:
    _refuse_if_rows(("job_postings", "job_posting_versions", "channel_plans"), "downgrade")

    _drop_triggers(TRIGGERS)
    op.drop_constraint("fk_applications_job_posting_id_job_postings", "applications", type_="foreignkey")
    op.drop_constraint("fk_job_postings_channel_plan", "job_postings", type_="foreignkey")
    op.drop_constraint("fk_job_postings_current_version", "job_postings", type_="foreignkey")
    op.drop_table("channel_plans")
    op.drop_table("job_posting_versions")
    op.drop_table("job_postings")
    op.drop_constraint("ck_recruitment_requests_job_request", "recruitment_requests", type_="check")
    op.drop_column("recruitment_requests", "job_request")
    _swap_notification_types(OLD_NOTIFICATION_TYPES, NOTIF_DOWN)
    for name in NEW_ENUMS:
        op.execute(f"DROP TYPE {name}")
    for name, values in OLD_ENUMS.items():
        postgresql.ENUM(*values, name=name).create(op.get_bind(), checkfirst=True)

    # ---- previous schema (copied from revision e4f6a8b0c2d4)
    op.create_table('job_profiles',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('recruitment_request_id', sa.Uuid(), nullable=False),
    sa.Column('version', sa.SmallInteger(), server_default='1', nullable=False),
    sa.Column('title', sqlmodel.sql.sqltypes.AutoString(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('required_skills', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('min_years_experience', sa.SmallInteger(), server_default='0', nullable=False),
    sa.Column('required_education_level', postgresql.ENUM('NONE', 'SECONDARY', 'VOCATIONAL', 'BACHELOR', 'MASTER', 'DOCTORATE', name='educationlevel', create_type=False), nullable=False),
    sa.Column('status', postgresql.ENUM('DRAFT', 'SUBMITTED', 'CHANGES_REQUESTED', 'VALIDATED', 'ARCHIVED', name='jobprofilestatus', create_type=False), server_default='DRAFT', nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('validated_by', sa.Uuid(), nullable=True),
    sa.Column('validated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('review_comment', sa.Text(), nullable=True),
    sa.Column('evaluation_rubric', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('rubric_prepared_by', sa.Uuid(), nullable=True),
    sa.Column('rubric_prepared_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("evaluation_rubric IS NULL OR (jsonb_typeof(evaluation_rubric) = 'array' AND jsonb_array_length(evaluation_rubric) > 0)", name='ck_job_profiles_rubric_array'),
    sa.CheckConstraint("jsonb_typeof(required_skills) = 'array' AND jsonb_array_length(required_skills) > 0", name='ck_job_profiles_skills'),
    sa.CheckConstraint("status <> 'CHANGES_REQUESTED' OR review_comment IS NOT NULL", name='ck_job_profiles_changes_comment'),
    sa.CheckConstraint("status <> 'VALIDATED' OR (validated_by IS NOT NULL AND validated_at IS NOT NULL)", name='ck_job_profiles_validated'),
    sa.CheckConstraint('(evaluation_rubric IS NULL) = (rubric_prepared_by IS NULL) AND (rubric_prepared_by IS NULL) = (rubric_prepared_at IS NULL)', name='ck_job_profiles_rubric_author'),
    sa.CheckConstraint('min_years_experience BETWEEN 0 AND 50', name='ck_job_profiles_experience'),
    sa.CheckConstraint('version >= 1', name='ck_job_profiles_version'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_job_profiles_created_by_users')),
    sa.ForeignKeyConstraint(['recruitment_request_id'], ['recruitment_requests.id'], name=op.f('fk_job_profiles_recruitment_request_id_recruitment_requests')),
    sa.ForeignKeyConstraint(['rubric_prepared_by'], ['users.id'], name=op.f('fk_job_profiles_rubric_prepared_by_users')),
    sa.ForeignKeyConstraint(['validated_by'], ['users.id'], name=op.f('fk_job_profiles_validated_by_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_job_profiles')),
    sa.UniqueConstraint('recruitment_request_id', 'version', name=op.f('uq_job_profiles_recruitment_request_id_version'))
    )
    op.create_index(op.f('ix_job_profiles_status'), 'job_profiles', ['status'], unique=False)
    op.create_index('ux_job_profiles_one_open', 'job_profiles', ['recruitment_request_id'], unique=True, postgresql_where=sa.text("status IN ('DRAFT', 'SUBMITTED', 'CHANGES_REQUESTED')"))
    op.create_index('ux_job_profiles_one_validated', 'job_profiles', ['recruitment_request_id'], unique=True, postgresql_where=sa.text("status = 'VALIDATED'"))
    op.create_table('recruitment_strategies',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('job_profile_id', sa.Uuid(), nullable=False),
    sa.Column('version', sa.SmallInteger(), server_default='1', nullable=False),
    sa.Column('sourcing_channels', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('search_criteria', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('status', postgresql.ENUM('DRAFT', 'SUBMITTED', 'CHANGES_REQUESTED', 'APPROVED', 'ARCHIVED', name='recruitmentstrategystatus', create_type=False), server_default='DRAFT', nullable=False),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reviewed_by', sa.Uuid(), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('review_comment', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("jsonb_typeof(search_criteria) = 'object'", name='ck_recruitment_strategies_criteria'),
    sa.CheckConstraint("jsonb_typeof(sourcing_channels) = 'array' AND jsonb_array_length(sourcing_channels) > 0", name='ck_recruitment_strategies_channels'),
    sa.CheckConstraint("status <> 'APPROVED' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)", name='ck_recruitment_strategies_approved'),
    sa.CheckConstraint("status <> 'CHANGES_REQUESTED' OR review_comment IS NOT NULL", name='ck_recruitment_strategies_changes_comment'),
    sa.CheckConstraint('version >= 1', name='ck_recruitment_strategies_version'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_recruitment_strategies_created_by_users')),
    sa.ForeignKeyConstraint(['job_profile_id'], ['job_profiles.id'], name=op.f('fk_recruitment_strategies_job_profile_id_job_profiles')),
    sa.ForeignKeyConstraint(['reviewed_by'], ['users.id'], name=op.f('fk_recruitment_strategies_reviewed_by_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_recruitment_strategies')),
    sa.UniqueConstraint('id', 'job_profile_id', name=op.f('uq_recruitment_strategies_id_job_profile_id')),
    sa.UniqueConstraint('job_profile_id', 'version', name=op.f('uq_recruitment_strategies_job_profile_id_version'))
    )
    op.create_index('ux_recruitment_strategies_one_approved', 'recruitment_strategies', ['job_profile_id'], unique=True, postgresql_where=sa.text("status = 'APPROVED'"))
    op.create_index('ux_recruitment_strategies_one_open', 'recruitment_strategies', ['job_profile_id'], unique=True, postgresql_where=sa.text("status IN ('DRAFT', 'SUBMITTED', 'CHANGES_REQUESTED')"))
    op.create_table('job_postings',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('job_profile_id', sa.Uuid(), nullable=False),
    sa.Column('recruitment_strategy_id', sa.Uuid(), nullable=False),
    sa.Column('title', sqlmodel.sql.sqltypes.AutoString(length=200), nullable=False),
    sa.Column('public_description', sa.Text(), nullable=False),
    sa.Column('required_document_types', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text('\'["CV"]\'::jsonb'), nullable=False),
    sa.Column('status', postgresql.ENUM('DRAFT', 'PUBLISHED', 'CLOSED', 'CANCELLED', name='jobpostingstatus', create_type=False), server_default='DRAFT', nullable=False),
    sa.Column('application_deadline', sa.DateTime(timezone=True), nullable=False),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('published_by', sa.Uuid(), nullable=True),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("jsonb_typeof(required_document_types) = 'array' AND required_document_types ? 'CV'", name='ck_job_postings_required_docs'),
    sa.CheckConstraint("status NOT IN ('CLOSED', 'CANCELLED') OR closed_at IS NOT NULL", name='ck_job_postings_closed'),
    sa.CheckConstraint("status NOT IN ('PUBLISHED', 'CLOSED') OR (published_at IS NOT NULL AND published_by IS NOT NULL)", name='ck_job_postings_published'),
    sa.CheckConstraint('published_at IS NULL OR application_deadline > published_at', name='ck_job_postings_deadline'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_job_postings_created_by_users')),
    sa.ForeignKeyConstraint(['job_profile_id'], ['job_profiles.id'], name=op.f('fk_job_postings_job_profile_id_job_profiles')),
    sa.ForeignKeyConstraint(['published_by'], ['users.id'], name=op.f('fk_job_postings_published_by_users')),
    sa.ForeignKeyConstraint(['recruitment_strategy_id', 'job_profile_id'], ['recruitment_strategies.id', 'recruitment_strategies.job_profile_id'], name='fk_job_postings_strategy_profile'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_job_postings'))
    )
    op.create_index(op.f('ix_job_postings_job_profile_id'), 'job_postings', ['job_profile_id'], unique=False)
    op.create_index(op.f('ix_job_postings_recruitment_strategy_id'), 'job_postings', ['recruitment_strategy_id'], unique=False)
    op.create_index('ix_job_postings_status_deadline', 'job_postings', ['status', 'application_deadline'], unique=False)
    op.create_foreign_key(
        "fk_applications_job_posting_id_job_postings", "applications", "job_postings", ["job_posting_id"], ["id"],
    )
    _create_triggers(OLD_TRIGGERS)
