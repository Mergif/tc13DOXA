"""recruitment workflow tables

Creates the 11 new tables of the DOXA schema (see backend/docs/database-schema.md),
adds reason / responsibilities / required_skills to recruitment_requests, and
hardens users and recruitment_requests with CHECK constraints and server-side
defaults. Enum types are created and dropped explicitly (columns use
create_type=False) so a type shared by two tables is created only once.

Revision ID: e4f6a8b0c2d4
Revises: d3e5f7a9b1c2
Create Date: 2026-12-21 15:11:57.995917

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'e4f6a8b0c2d4'
down_revision: Union[str, Sequence[str], None] = 'd3e5f7a9b1c2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


ENUMS = {
    "requestreason": ("REPLACEMENT", "NEW_POSITION", "ACTIVITY_INCREASE"),
    "educationlevel": ("NONE", "SECONDARY", "VOCATIONAL", "BACHELOR", "MASTER", "DOCTORATE"),
    "documenttype": ("CV", "COVER_LETTER", "DIPLOMA", "TRANSCRIPT", "CERTIFICATE", "RECOMMENDATION_LETTER", "OTHER"),
    "jobprofilestatus": ("DRAFT", "SUBMITTED", "CHANGES_REQUESTED", "VALIDATED", "ARCHIVED"),
    "recruitmentstrategystatus": ("DRAFT", "SUBMITTED", "CHANGES_REQUESTED", "APPROVED", "ARCHIVED"),
    "jobpostingstatus": ("DRAFT", "PUBLISHED", "CLOSED", "CANCELLED"),
    "applicationstatus": (
        "SUBMITTED", "UNDER_REVIEW", "NEEDS_INFORMATION", "SHORTLISTED", "INTERVIEW_SCHEDULED",
        "INTERVIEW_COMPLETED", "PENDING_DECISION", "ACCEPTED", "REJECTED", "WITHDRAWN",
    ),
    "hiringdecision": ("SELECT", "REJECT"),
    "screeningresult": ("SHORTLIST", "REJECT", "NEEDS_INFORMATION"),
    "interviewtype": ("INTERVIEW", "TEST", "ROLE_PLAY"),
    "interviewmode": ("IN_PERSON", "VIDEO", "PHONE"),
    "interviewstatus": ("SCHEDULED", "CONFIRMED", "RESCHEDULE_REQUESTED", "COMPLETED", "CANCELLED", "NO_SHOW"),
    "evaluationstatus": ("PENDING", "SUBMITTED", "CANCELLED"),
    "evaluationrecommendation": ("STRONG_HIRE", "HIRE", "NO_HIRE", "STRONG_NO_HIRE"),
    "notificationtype": (
        "REQUEST_SUBMITTED", "REQUEST_APPROVED", "REQUEST_REJECTED", "REQUEST_CLARIFICATION_NEEDED",
        "JOB_PROFILE_SUBMITTED", "JOB_PROFILE_REVIEWED", "RUBRIC_REQUESTED", "STRATEGY_SUBMITTED",
        "STRATEGY_REVIEWED", "APPLICATION_RECEIVED", "APPLICATION_STATUS_CHANGED", "MANAGER_INPUT_REQUESTED",
        "INTERVIEW_SCHEDULED", "INTERVIEW_UPDATED", "EVALUATION_ASSIGNED", "EVALUATION_SUBMITTED",
        "APPLICATIONS_FORWARDED_TO_HR", "MANAGER_DECISION_RECORDED", "FINAL_DECISION",
    ),
}


def _check_existing_rows(bind, sql: str, message: str) -> None:
    count = bind.execute(sa.text(sql)).scalar_one()
    if count:
        raise RuntimeError(f"{message} ({count} row(s)). Fix the data before running this migration.")


def upgrade() -> None:
    """Upgrade schema."""
    bind = op.get_bind()
    for name, values in ENUMS.items():
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    # --- existing tables: users -------------------------------------------
    _check_existing_rows(bind, "SELECT count(*) FROM users WHERE email <> lower(email)", "Users with uppercase emails")
    _check_existing_rows(
        bind,
        "SELECT count(*) FROM users WHERE role = 'CANDIDATE' AND department IS NOT NULL",
        "Candidates with a department",
    )
    op.create_check_constraint("ck_users_email_lowercase", "users", "email = lower(email)")
    op.create_check_constraint("ck_users_candidate_no_department", "users", "role <> 'CANDIDATE' OR department IS NULL")
    op.alter_column("users", "is_active", server_default=sa.text("true"))
    op.alter_column("users", "created_at", server_default=sa.text("now()"))
    op.alter_column("users", "updated_at", server_default=sa.text("now()"))

    # --- existing tables: recruitment_requests -------------------------------
    # New NOT NULL columns get a temporary default for rows that may exist.
    op.add_column("recruitment_requests", sa.Column(
        "reason", postgresql.ENUM(*ENUMS["requestreason"], name="requestreason", create_type=False),
        server_default="NEW_POSITION", nullable=False,
    ))
    op.add_column("recruitment_requests", sa.Column(
        "responsibilities", sa.Text(), server_default=sa.text("'To be completed'"), nullable=False,
    ))
    op.add_column("recruitment_requests", sa.Column(
        "required_skills", postgresql.JSONB(astext_type=sa.Text()),
        server_default=sa.text("""'[{"name": "To be completed", "essential": true}]'::jsonb"""), nullable=False,
    ))
    for column in ("reason", "responsibilities", "required_skills"):
        op.alter_column("recruitment_requests", column, server_default=None)
    _check_existing_rows(
        bind,
        "SELECT count(*) FROM recruitment_requests WHERE status <> 'PENDING' AND (reviewed_by IS NULL OR reviewed_at IS NULL)",
        "Reviewed recruitment requests without reviewer",
    )
    _check_existing_rows(
        bind,
        "SELECT count(*) FROM recruitment_requests WHERE status IN ('REJECTED', 'NEEDS_CLARIFICATION') AND hr_comment IS NULL",
        "Rejected/clarification requests without HR comment",
    )
    op.create_check_constraint(
        "ck_recruitment_requests_reviewed", "recruitment_requests",
        "status = 'PENDING' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_recruitment_requests_comment_required", "recruitment_requests",
        "status NOT IN ('REJECTED', 'NEEDS_CLARIFICATION') OR hr_comment IS NOT NULL",
    )
    op.create_check_constraint(
        "ck_recruitment_requests_skills", "recruitment_requests",
        "jsonb_typeof(required_skills) = 'array' AND jsonb_array_length(required_skills) > 0",
    )
    op.create_check_constraint(
        "ck_recruitment_requests_responsibilities_len", "recruitment_requests",
        "char_length(responsibilities) <= 5000",
    )
    op.alter_column("recruitment_requests", "created_at", server_default=sa.text("now()"))
    op.alter_column("recruitment_requests", "updated_at", server_default=sa.text("now()"))

    # --- new tables ------------------------------------------------------------
    op.create_table('candidate_profiles',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('location', sqlmodel.sql.sqltypes.AutoString(length=150), nullable=False),
    sa.Column('linkedin_url', sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True),
    sa.Column('portfolio_url', sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True),
    sa.Column('headline', sqlmodel.sql.sqltypes.AutoString(length=200), nullable=True),
    sa.Column('summary', sa.Text(), nullable=True),
    sa.Column('years_of_experience', sa.SmallInteger(), nullable=True),
    sa.Column('highest_education_level', postgresql.ENUM('NONE', 'SECONDARY', 'VOCATIONAL', 'BACHELOR', 'MASTER', 'DOCTORATE', name='educationlevel', create_type=False), nullable=True),
    sa.Column('skills', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("jsonb_typeof(skills) = 'array'", name='ck_candidate_profiles_skills_array'),
    sa.CheckConstraint("linkedin_url IS NULL OR linkedin_url ~* '^https://([a-z0-9-]+\\.)*linkedin\\.com/'", name='ck_candidate_profiles_linkedin_url'),
    sa.CheckConstraint("portfolio_url IS NULL OR portfolio_url ~* '^https?://'", name='ck_candidate_profiles_portfolio_url'),
    sa.CheckConstraint('summary IS NULL OR char_length(summary) <= 5000', name='ck_candidate_profiles_summary_len'),
    sa.CheckConstraint('years_of_experience IS NULL OR years_of_experience BETWEEN 0 AND 60', name='ck_candidate_profiles_experience'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_candidate_profiles_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_candidate_profiles')),
    sa.UniqueConstraint('user_id', name=op.f('uq_candidate_profiles_user_id'))
    )
    op.create_table('candidate_documents',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('candidate_id', sa.Uuid(), nullable=False),
    sa.Column('document_type', postgresql.ENUM('CV', 'COVER_LETTER', 'DIPLOMA', 'TRANSCRIPT', 'CERTIFICATE', 'RECOMMENDATION_LETTER', 'OTHER', name='documenttype', create_type=False), nullable=False),
    sa.Column('application_id', sa.Uuid(), nullable=True),
    sa.Column('original_filename', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
    sa.Column('storage_key', sqlmodel.sql.sqltypes.AutoString(length=500), nullable=False),
    sa.Column('mime_type', sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
    sa.Column('size_bytes', sa.BigInteger(), nullable=False),
    sa.Column('checksum_sha256', sa.String(length=64), nullable=False),
    sa.Column('extracted_text', sa.Text(), nullable=True),
    sa.Column('is_archived', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('uploaded_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("application_id IS NULL OR document_type <> 'CV'", name='ck_candidate_documents_supporting_not_cv'),
    sa.CheckConstraint("checksum_sha256 ~ '^[0-9a-f]{64}$'", name='ck_candidate_documents_checksum'),
    sa.CheckConstraint("mime_type IN ('application/pdf', 'application/msword', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'image/png', 'image/jpeg')", name='ck_candidate_documents_mime'),
    sa.CheckConstraint('size_bytes > 0 AND size_bytes <= 10485760', name='ck_candidate_documents_size'),
    sa.ForeignKeyConstraint(['candidate_id'], ['candidate_profiles.id'], name=op.f('fk_candidate_documents_candidate_id_candidate_profiles')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_candidate_documents')),
    sa.UniqueConstraint('id', 'candidate_id', name=op.f('uq_candidate_documents_id_candidate_id')),
    sa.UniqueConstraint('storage_key', name=op.f('uq_candidate_documents_storage_key'))
    )
    op.create_index(op.f('ix_candidate_documents_application_id'), 'candidate_documents', ['application_id'], unique=False)
    op.create_index('ix_candidate_documents_candidate_type_uploaded', 'candidate_documents', ['candidate_id', 'document_type', sa.literal_column('uploaded_at DESC')], unique=False)
    op.create_index('ix_candidate_documents_fulltext', 'candidate_documents', [sa.literal_column("to_tsvector('simple', coalesce(extracted_text, ''))")], unique=False, postgresql_using='gin')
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
    op.create_table('applications',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('job_posting_id', sa.Uuid(), nullable=False),
    sa.Column('candidate_id', sa.Uuid(), nullable=False),
    sa.Column('cv_document_id', sa.Uuid(), nullable=False),
    sa.Column('status', postgresql.ENUM('SUBMITTED', 'UNDER_REVIEW', 'NEEDS_INFORMATION', 'SHORTLISTED', 'INTERVIEW_SCHEDULED', 'INTERVIEW_COMPLETED', 'PENDING_DECISION', 'ACCEPTED', 'REJECTED', 'WITHDRAWN', name='applicationstatus', create_type=False), server_default='SUBMITTED', nullable=False),
    sa.Column('submitted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('recruiter_summary', sa.Text(), nullable=True),
    sa.Column('manager_decision', postgresql.ENUM('SELECT', 'REJECT', name='hiringdecision', create_type=False), nullable=True),
    sa.Column('manager_decision_by', sa.Uuid(), nullable=True),
    sa.Column('manager_decision_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('manager_comment', sa.Text(), nullable=True),
    sa.Column('decided_by', sa.Uuid(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('decision_comment', sa.Text(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("NOT (status = 'REJECTED' AND decided_by IS NOT NULL) OR manager_decision = 'REJECT'", name='ck_applications_final_reject_agreed'),
    sa.CheckConstraint("status <> 'ACCEPTED' OR (decided_by IS NOT NULL AND manager_decision = 'SELECT')", name='ck_applications_accepted_agreed'),
    sa.CheckConstraint("status NOT IN ('PENDING_DECISION', 'ACCEPTED') OR recruiter_summary IS NOT NULL", name='ck_applications_summary_before_hr'),
    sa.CheckConstraint('(decided_by IS NULL) = (decided_at IS NULL)', name='ck_applications_decision_pair'),
    sa.CheckConstraint('(manager_decision IS NULL) = (manager_decision_by IS NULL) AND (manager_decision_by IS NULL) = (manager_decision_at IS NULL)', name='ck_applications_manager_pair'),
    sa.CheckConstraint('decided_by IS NULL OR manager_decision IS NOT NULL', name='ck_applications_final_needs_manager'),
    sa.ForeignKeyConstraint(['candidate_id'], ['candidate_profiles.id'], name=op.f('fk_applications_candidate_id_candidate_profiles')),
    sa.ForeignKeyConstraint(['cv_document_id', 'candidate_id'], ['candidate_documents.id', 'candidate_documents.candidate_id'], name='fk_applications_cv_owned'),
    sa.ForeignKeyConstraint(['decided_by'], ['users.id'], name=op.f('fk_applications_decided_by_users')),
    sa.ForeignKeyConstraint(['job_posting_id'], ['job_postings.id'], name=op.f('fk_applications_job_posting_id_job_postings')),
    sa.ForeignKeyConstraint(['manager_decision_by'], ['users.id'], name=op.f('fk_applications_manager_decision_by_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_applications')),
    sa.UniqueConstraint('id', 'candidate_id', name=op.f('uq_applications_id_candidate_id')),
    sa.UniqueConstraint('job_posting_id', 'candidate_id', name=op.f('uq_applications_job_posting_id_candidate_id'))
    )
    op.create_index('ix_applications_candidate_submitted', 'applications', ['candidate_id', sa.literal_column('submitted_at DESC')], unique=False)
    op.create_index(op.f('ix_applications_cv_document_id'), 'applications', ['cv_document_id'], unique=False)
    op.create_index('ix_applications_posting_status', 'applications', ['job_posting_id', 'status'], unique=False)
    # FK cycle: candidate_documents.application_id -> applications, added now that both exist.
    op.create_foreign_key(
        'fk_candidate_documents_application_owned', 'candidate_documents', 'applications',
        ['application_id', 'candidate_id'], ['id', 'candidate_id'],
    )
    op.create_table('application_status_history',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('application_id', sa.Uuid(), nullable=False),
    sa.Column('from_status', postgresql.ENUM('SUBMITTED', 'UNDER_REVIEW', 'NEEDS_INFORMATION', 'SHORTLISTED', 'INTERVIEW_SCHEDULED', 'INTERVIEW_COMPLETED', 'PENDING_DECISION', 'ACCEPTED', 'REJECTED', 'WITHDRAWN', name='applicationstatus', create_type=False), nullable=True),
    sa.Column('to_status', postgresql.ENUM('SUBMITTED', 'UNDER_REVIEW', 'NEEDS_INFORMATION', 'SHORTLISTED', 'INTERVIEW_SCHEDULED', 'INTERVIEW_COMPLETED', 'PENDING_DECISION', 'ACCEPTED', 'REJECTED', 'WITHDRAWN', name='applicationstatus', create_type=False), nullable=False),
    sa.Column('changed_by', sa.Uuid(), nullable=True),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('changed_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("from_status IS NOT NULL OR to_status = 'SUBMITTED'", name='ck_application_status_history_initial'),
    sa.CheckConstraint('from_status IS DISTINCT FROM to_status', name='ck_application_status_history_changed'),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('fk_application_status_history_application_id_applications')),
    sa.ForeignKeyConstraint(['changed_by'], ['users.id'], name=op.f('fk_application_status_history_changed_by_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_application_status_history'))
    )
    op.create_index('ix_application_status_history_application_changed', 'application_status_history', ['application_id', 'changed_at'], unique=False)
    op.create_table('interviews',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('application_id', sa.Uuid(), nullable=False),
    sa.Column('round_number', sa.SmallInteger(), server_default='1', nullable=False),
    sa.Column('interview_type', postgresql.ENUM('INTERVIEW', 'TEST', 'ROLE_PLAY', name='interviewtype', create_type=False), nullable=False),
    sa.Column('skills_to_assess', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('interview_mode', postgresql.ENUM('IN_PERSON', 'VIDEO', 'PHONE', name='interviewmode', create_type=False), nullable=False),
    sa.Column('scheduled_start', sa.DateTime(timezone=True), nullable=False),
    sa.Column('scheduled_end', sa.DateTime(timezone=True), nullable=False),
    sa.Column('location', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=True),
    sa.Column('meeting_link', sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True),
    sa.Column('status', postgresql.ENUM('SCHEDULED', 'CONFIRMED', 'RESCHEDULE_REQUESTED', 'COMPLETED', 'CANCELLED', 'NO_SHOW', name='interviewstatus', create_type=False), server_default='SCHEDULED', nullable=False),
    sa.Column('candidate_instructions', sa.Text(), nullable=True),
    sa.Column('cancellation_reason', sa.Text(), nullable=True),
    sa.Column('scheduled_by', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("interview_mode <> 'IN_PERSON' OR location IS NOT NULL", name='ck_interviews_in_person_location'),
    sa.CheckConstraint("interview_mode <> 'VIDEO' OR meeting_link ~* '^https://'", name='ck_interviews_video_link'),
    sa.CheckConstraint("jsonb_typeof(skills_to_assess) = 'array'", name='ck_interviews_skills_array'),
    sa.CheckConstraint("status <> 'CANCELLED' OR cancellation_reason IS NOT NULL", name='ck_interviews_cancel_reason'),
    sa.CheckConstraint('round_number >= 1', name='ck_interviews_round'),
    sa.CheckConstraint('scheduled_end > scheduled_start', name='ck_interviews_time_order'),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('fk_interviews_application_id_applications')),
    sa.ForeignKeyConstraint(['scheduled_by'], ['users.id'], name=op.f('fk_interviews_scheduled_by_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_interviews')),
    sa.UniqueConstraint('application_id', 'round_number', name=op.f('uq_interviews_application_id_round_number'))
    )
    op.create_index(op.f('ix_interviews_application_id'), 'interviews', ['application_id'], unique=False)
    op.create_index(op.f('ix_interviews_scheduled_start'), 'interviews', ['scheduled_start'], unique=False)
    op.create_index(op.f('ix_interviews_status'), 'interviews', ['status'], unique=False)
    op.create_table('screening_reviews',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('application_id', sa.Uuid(), nullable=False),
    sa.Column('reviewer_id', sa.Uuid(), nullable=False),
    sa.Column('result', postgresql.ENUM('SHORTLIST', 'REJECT', 'NEEDS_INFORMATION', name='screeningresult', create_type=False), nullable=False),
    sa.Column('score', sa.SmallInteger(), nullable=True),
    sa.Column('comments', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("result = 'NEEDS_INFORMATION' OR score IS NOT NULL", name='ck_screening_reviews_score_required'),
    sa.CheckConstraint("result = 'SHORTLIST' OR (comments IS NOT NULL AND btrim(comments) <> '')", name='ck_screening_reviews_reason_required'),
    sa.CheckConstraint('score IS NULL OR score BETWEEN 0 AND 100', name='ck_screening_reviews_score_range'),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('fk_screening_reviews_application_id_applications')),
    sa.ForeignKeyConstraint(['reviewer_id'], ['users.id'], name=op.f('fk_screening_reviews_reviewer_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_screening_reviews'))
    )
    op.create_index('ix_screening_reviews_application_created', 'screening_reviews', ['application_id', sa.literal_column('created_at DESC')], unique=False)
    op.create_index(op.f('ix_screening_reviews_reviewer_id'), 'screening_reviews', ['reviewer_id'], unique=False)
    op.create_table('evaluations',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('interview_id', sa.Uuid(), nullable=False),
    sa.Column('evaluator_id', sa.Uuid(), nullable=False),
    sa.Column('status', postgresql.ENUM('PENDING', 'SUBMITTED', 'CANCELLED', name='evaluationstatus', create_type=False), server_default='PENDING', nullable=False),
    sa.Column('overall_score', sa.SmallInteger(), nullable=True),
    sa.Column('criteria_scores', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('recommendation', postgresql.ENUM('STRONG_HIRE', 'HIRE', 'NO_HIRE', 'STRONG_NO_HIRE', name='evaluationrecommendation', create_type=False), nullable=True),
    sa.Column('comments', sa.Text(), nullable=True),
    sa.Column('assigned_by', sa.Uuid(), nullable=False),
    sa.Column('assigned_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("criteria_scores IS NULL OR jsonb_typeof(criteria_scores) = 'array'", name='ck_evaluations_criteria_array'),
    sa.CheckConstraint("status <> 'SUBMITTED' OR (submitted_at IS NOT NULL AND overall_score IS NOT NULL AND recommendation IS NOT NULL)", name='ck_evaluations_submitted_complete'),
    sa.CheckConstraint("status = 'SUBMITTED' OR (submitted_at IS NULL AND overall_score IS NULL AND recommendation IS NULL)", name='ck_evaluations_pending_empty'),
    sa.CheckConstraint('overall_score IS NULL OR overall_score BETWEEN 0 AND 100', name='ck_evaluations_score_range'),
    sa.ForeignKeyConstraint(['assigned_by'], ['users.id'], name=op.f('fk_evaluations_assigned_by_users')),
    sa.ForeignKeyConstraint(['evaluator_id'], ['users.id'], name=op.f('fk_evaluations_evaluator_id_users')),
    sa.ForeignKeyConstraint(['interview_id'], ['interviews.id'], name=op.f('fk_evaluations_interview_id_interviews')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_evaluations')),
    sa.UniqueConstraint('interview_id', 'evaluator_id', name=op.f('uq_evaluations_interview_id_evaluator_id'))
    )
    op.create_index('ix_evaluations_evaluator_status', 'evaluations', ['evaluator_id', 'status'], unique=False)
    op.create_index(op.f('ix_evaluations_interview_id'), 'evaluations', ['interview_id'], unique=False)
    op.create_table('notifications',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('recipient_id', sa.Uuid(), nullable=False),
    sa.Column('notification_type', postgresql.ENUM('REQUEST_SUBMITTED', 'REQUEST_APPROVED', 'REQUEST_REJECTED', 'REQUEST_CLARIFICATION_NEEDED', 'JOB_PROFILE_SUBMITTED', 'JOB_PROFILE_REVIEWED', 'RUBRIC_REQUESTED', 'STRATEGY_SUBMITTED', 'STRATEGY_REVIEWED', 'APPLICATION_RECEIVED', 'APPLICATION_STATUS_CHANGED', 'MANAGER_INPUT_REQUESTED', 'INTERVIEW_SCHEDULED', 'INTERVIEW_UPDATED', 'EVALUATION_ASSIGNED', 'EVALUATION_SUBMITTED', 'APPLICATIONS_FORWARDED_TO_HR', 'MANAGER_DECISION_RECORDED', 'FINAL_DECISION', name='notificationtype', create_type=False), nullable=False),
    sa.Column('title', sqlmodel.sql.sqltypes.AutoString(length=200), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('recruitment_request_id', sa.Uuid(), nullable=True),
    sa.Column('application_id', sa.Uuid(), nullable=True),
    sa.Column('interview_id', sa.Uuid(), nullable=True),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('num_nonnulls(recruitment_request_id, application_id, interview_id) <= 1', name='ck_notifications_single_target'),
    sa.ForeignKeyConstraint(['application_id'], ['applications.id'], name=op.f('fk_notifications_application_id_applications')),
    sa.ForeignKeyConstraint(['interview_id'], ['interviews.id'], name=op.f('fk_notifications_interview_id_interviews')),
    sa.ForeignKeyConstraint(['recipient_id'], ['users.id'], name=op.f('fk_notifications_recipient_id_users')),
    sa.ForeignKeyConstraint(['recruitment_request_id'], ['recruitment_requests.id'], name=op.f('fk_notifications_recruitment_request_id_recruitment_requests')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_notifications'))
    )
    op.create_index('ix_notifications_recipient_created', 'notifications', ['recipient_id', sa.literal_column('created_at DESC')], unique=False)
    op.create_index('ix_notifications_recipient_unread', 'notifications', ['recipient_id'], unique=False, postgresql_where=sa.text('read_at IS NULL'))



def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('fk_candidate_documents_application_owned', 'candidate_documents', type_='foreignkey')
    op.drop_index('ix_notifications_recipient_unread', table_name='notifications', postgresql_where=sa.text('read_at IS NULL'))
    op.drop_index('ix_notifications_recipient_created', table_name='notifications')
    op.drop_table('notifications')
    op.drop_index(op.f('ix_evaluations_interview_id'), table_name='evaluations')
    op.drop_index('ix_evaluations_evaluator_status', table_name='evaluations')
    op.drop_table('evaluations')
    op.drop_index(op.f('ix_screening_reviews_reviewer_id'), table_name='screening_reviews')
    op.drop_index('ix_screening_reviews_application_created', table_name='screening_reviews')
    op.drop_table('screening_reviews')
    op.drop_index(op.f('ix_interviews_status'), table_name='interviews')
    op.drop_index(op.f('ix_interviews_scheduled_start'), table_name='interviews')
    op.drop_index(op.f('ix_interviews_application_id'), table_name='interviews')
    op.drop_table('interviews')
    op.drop_index('ix_application_status_history_application_changed', table_name='application_status_history')
    op.drop_table('application_status_history')
    op.drop_index('ix_applications_posting_status', table_name='applications')
    op.drop_index(op.f('ix_applications_cv_document_id'), table_name='applications')
    op.drop_index('ix_applications_candidate_submitted', table_name='applications')
    op.drop_table('applications')
    op.drop_index('ix_job_postings_status_deadline', table_name='job_postings')
    op.drop_index(op.f('ix_job_postings_recruitment_strategy_id'), table_name='job_postings')
    op.drop_index(op.f('ix_job_postings_job_profile_id'), table_name='job_postings')
    op.drop_table('job_postings')
    op.drop_index('ux_recruitment_strategies_one_open', table_name='recruitment_strategies', postgresql_where=sa.text("status IN ('DRAFT', 'SUBMITTED', 'CHANGES_REQUESTED')"))
    op.drop_index('ux_recruitment_strategies_one_approved', table_name='recruitment_strategies', postgresql_where=sa.text("status = 'APPROVED'"))
    op.drop_table('recruitment_strategies')
    op.drop_index('ux_job_profiles_one_validated', table_name='job_profiles', postgresql_where=sa.text("status = 'VALIDATED'"))
    op.drop_index('ux_job_profiles_one_open', table_name='job_profiles', postgresql_where=sa.text("status IN ('DRAFT', 'SUBMITTED', 'CHANGES_REQUESTED')"))
    op.drop_index(op.f('ix_job_profiles_status'), table_name='job_profiles')
    op.drop_table('job_profiles')
    op.drop_index('ix_candidate_documents_fulltext', table_name='candidate_documents', postgresql_using='gin')
    op.drop_index('ix_candidate_documents_candidate_type_uploaded', table_name='candidate_documents')
    op.drop_index(op.f('ix_candidate_documents_application_id'), table_name='candidate_documents')
    op.drop_table('candidate_documents')
    op.drop_table('candidate_profiles')

    for name in ("ck_recruitment_requests_responsibilities_len", "ck_recruitment_requests_skills",
                 "ck_recruitment_requests_comment_required", "ck_recruitment_requests_reviewed"):
        op.drop_constraint(name, "recruitment_requests", type_="check")
    op.drop_column('recruitment_requests', 'required_skills')
    op.drop_column('recruitment_requests', 'responsibilities')
    op.drop_column('recruitment_requests', 'reason')
    for column in ("created_at", "updated_at"):
        op.alter_column("recruitment_requests", column, server_default=None)

    op.drop_constraint("ck_users_candidate_no_department", "users", type_="check")
    op.drop_constraint("ck_users_email_lowercase", "users", type_="check")
    for column in ("is_active", "created_at", "updated_at"):
        op.alter_column("users", column, server_default=None)

    bind = op.get_bind()
    for name in reversed(list(ENUMS)):
        postgresql.ENUM(name=name).drop(bind, checkfirst=True)
