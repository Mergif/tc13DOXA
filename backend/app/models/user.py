"""User model, roles and permissions.

The six roles of the specification are implemented in this file:
    UserRole          the six roles (stored in the ``users.role`` column)
    Permission        every action the system can allow or refuse
    ROLE_PERMISSIONS  which role gets which permissions
    User.can()        the check used by core/dependencies.py to protect endpoints

Permissions are derived from the five audit interviews. A permission says what
a role may do *in general*; it does not say on which recruitment.

Naming convention for scope:
    *_all       -> every record
    *_assigned  -> only recruitments the user is assigned to (assignment table)
    *_own       -> only records the user created or is the subject of

``_assigned`` and ``_own`` permissions must ALSO be checked against the record
itself. For evaluators the assignment is their row in ``evaluations``; for a
manager it is ``recruitment_requests.requested_by``.
"""

import uuid
from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import CheckConstraint, DateTime, func, text
from sqlmodel import Field, SQLModel

import app.models.base  # noqa: F401  (sets the constraint naming convention first)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# The six roles
# --------------------------------------------------------------------------- #
class UserRole(str, Enum):
    MANAGER = "manager"                              # Nassim
    RECRUITER = "recruiter"                          # Inès
    HR_DIRECTOR = "hr_director"                      # Samira
    INTERNAL_EVALUATOR = "internal_evaluator"        # Evaluation Coordinator
    OPERATIONAL_EVALUATOR = "operational_evaluator"  # Mehdi
    CANDIDATE = "candidate"                          # Sarah


class Permission(str, Enum):
    # Hiring requests
    JOB_REQUEST_CREATE = "job_request:create"
    JOB_REQUEST_VIEW_OWN = "job_request:view_own"    # follow status without calling HR
    JOB_REQUEST_VIEW_ALL = "job_request:view_all"
    JOB_REQUEST_DECIDE = "job_request:decide"        # approve / return for completion / reject

    # Job description and sourcing
    JOB_DESCRIPTION_VALIDATE = "job_description:validate"
    JOB_POSTING_MANAGE = "job_posting:manage"        # draft ads, propose channels
    SOURCING_STRATEGY_APPROVE = "sourcing_strategy:approve"

    # Applications. *_assigned includes the job description version in force.
    APPLICATION_SUBMIT = "application:submit"
    APPLICATION_VIEW_OWN = "application:view_own"    # track status
    APPLICATION_VIEW_ASSIGNED = "application:view_assigned"
    APPLICATION_VIEW_ALL = "application:view_all"
    APPLICATION_SCREEN = "application:screen"        # shortlist or reject (with a reason)

    # Interviews
    INTERVIEW_SCHEDULE = "interview:schedule"
    INTERVIEW_VIEW_OWN = "interview:view_own"        # type, time, place
    INTERVIEW_RESPOND = "interview:respond"          # confirm, decline, ask to reschedule

    # Evaluation and decision
    EVALUATION_SUBMIT = "evaluation:submit"
    EVALUATION_VIEW_ASSIGNED = "evaluation:view_assigned"
    EVALUATION_VIEW_ALL = "evaluation:view_all"
    CANDIDATE_OPINION_GIVE = "candidate_opinion:give"
    SHORTLIST_SUBMIT = "shortlist:submit"            # recruiter -> HR director
    DECISION_MAKE = "decision:make"

    # Administration
    AUDIT_VIEW = "audit:view"
    USER_MANAGE = "user:manage"


P = Permission

# Operational evaluators (the spec's "external evaluators / operational
# assessors") conduct interviews, tests and role-plays and fill in the form.
_EVALUATOR = frozenset({
    P.APPLICATION_VIEW_ASSIGNED,
    P.INTERVIEW_VIEW_OWN,
    P.INTERVIEW_RESPOND,
    P.EVALUATION_SUBMIT,
})

ROLE_PERMISSIONS: dict[UserRole, frozenset[Permission]] = {
    UserRole.MANAGER: frozenset({
        P.JOB_REQUEST_CREATE,
        P.JOB_REQUEST_VIEW_OWN,
        P.APPLICATION_VIEW_ASSIGNED,
        P.EVALUATION_VIEW_ASSIGNED,
        P.CANDIDATE_OPINION_GIVE,
    }),
    UserRole.RECRUITER: frozenset({
        P.JOB_REQUEST_VIEW_ALL,
        P.JOB_POSTING_MANAGE,
        P.APPLICATION_VIEW_ALL,
        P.APPLICATION_SCREEN,
        P.INTERVIEW_SCHEDULE,
        P.EVALUATION_VIEW_ALL,
        P.SHORTLIST_SUBMIT,
    }),
    UserRole.HR_DIRECTOR: frozenset({
        P.JOB_REQUEST_VIEW_ALL,
        P.JOB_REQUEST_DECIDE,
        P.JOB_DESCRIPTION_VALIDATE,
        P.SOURCING_STRATEGY_APPROVE,
        P.APPLICATION_VIEW_ALL,
        P.INTERVIEW_SCHEDULE,        # can order an extra interview
        P.EVALUATION_VIEW_ALL,
        P.DECISION_MAKE,
        P.AUDIT_VIEW,
        P.USER_MANAGE,
    }),
    UserRole.INTERNAL_EVALUATOR: frozenset({
        P.APPLICATION_VIEW_ASSIGNED,
        P.INTERVIEW_SCHEDULE,
        P.EVALUATION_VIEW_ASSIGNED,
    }),
    UserRole.OPERATIONAL_EVALUATOR: _EVALUATOR,
    UserRole.CANDIDATE: frozenset({
        P.APPLICATION_SUBMIT,
        P.APPLICATION_VIEW_OWN,
        P.INTERVIEW_VIEW_OWN,
        P.INTERVIEW_RESPOND,
    }),
}

# Adding a role without defining its permissions fails at import time.
assert set(ROLE_PERMISSIONS) == set(UserRole), "Every role needs a permission set"


# --------------------------------------------------------------------------- #
# Shared fields
# --------------------------------------------------------------------------- #
class UserBase(SQLModel):
    email: str = Field(unique=True, index=True, max_length=255)
    first_name: str = Field(max_length=100)
    last_name: str = Field(max_length=100)
    phone: str | None = Field(default=None, max_length=30)
    role: UserRole = Field(index=True)
    # Internal staff only (e.g. "Commercial"). Could become a FK to a
    # Department table if departments need their own attributes later.
    department: str | None = Field(default=None, max_length=100)


# --------------------------------------------------------------------------- #
# Table
# --------------------------------------------------------------------------- #
class User(UserBase, table=True):
    # "user" is a reserved word in PostgreSQL, so the table is pluralised.
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="ck_users_email_lowercase"),
        CheckConstraint(
            "role <> 'CANDIDATE' OR department IS NULL",
            name="ck_users_candidate_no_department",
        ),
    )

    # UUID so candidate IDs can't be guessed or enumerated in URLs.
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    hashed_password: str = Field(max_length=255)

    # Accounts are deactivated, never deleted: past recruitments must stay
    # reconstructable for audits.
    is_active: bool = Field(default=True, index=True, sa_column_kwargs={"server_default": text("true")})

    created_at: datetime = Field(
        default_factory=utcnow,
        sa_type=DateTime(timezone=True),
        sa_column_kwargs={"server_default": func.now()},
        nullable=False,
    )
    updated_at: datetime = Field(
        default_factory=utcnow,
        sa_type=DateTime(timezone=True),
        sa_column_kwargs={"server_default": func.now(), "onupdate": utcnow},
        nullable=False,
    )

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    @property
    def is_staff(self) -> bool:
        return self.role != UserRole.CANDIDATE

    @property
    def is_evaluator(self) -> bool:
        return self.role == UserRole.OPERATIONAL_EVALUATOR

    @property
    def permissions(self) -> frozenset[Permission]:
        # A deactivated account has no permissions, whatever its role.
        return ROLE_PERMISSIONS[self.role] if self.is_active else frozenset()

    def can(self, permission: Permission) -> bool:
        """Role-level check only. For ``*_assigned`` / ``*_own`` permissions the
        caller must also verify the user's link to the specific record."""
        return permission in self.permissions