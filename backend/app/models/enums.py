"""Enums for the recruitment workflow.

PostgreSQL stores the member NAMES (UPPERCASE), like the existing ``userrole``
and ``recruitmentrequeststatus`` types. The PG type name is given next to each
class and used by the models and migrations.
"""

from enum import Enum


class RequestReason(str, Enum):  # requestreason
    REPLACEMENT = "replacement"
    NEW_POSITION = "new_position"
    ACTIVITY_INCREASE = "activity_increase"


class EducationLevel(str, Enum):  # educationlevel
    NONE = "none"
    SECONDARY = "secondary"
    VOCATIONAL = "vocational"
    BACHELOR = "bachelor"
    MASTER = "master"
    DOCTORATE = "doctorate"


class JobProfileStatus(str, Enum):  # jobprofilestatus
    DRAFT = "draft"
    SUBMITTED = "submitted"
    CHANGES_REQUESTED = "changes_requested"
    VALIDATED = "validated"
    ARCHIVED = "archived"


class RecruitmentStrategyStatus(str, Enum):  # recruitmentstrategystatus
    DRAFT = "draft"
    SUBMITTED = "submitted"
    CHANGES_REQUESTED = "changes_requested"
    APPROVED = "approved"
    ARCHIVED = "archived"


class JobPostingStatus(str, Enum):  # jobpostingstatus
    DRAFT = "draft"
    PUBLISHED = "published"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class DocumentType(str, Enum):  # documenttype
    CV = "cv"
    COVER_LETTER = "cover_letter"
    DIPLOMA = "diploma"
    TRANSCRIPT = "transcript"
    CERTIFICATE = "certificate"
    RECOMMENDATION_LETTER = "recommendation_letter"
    OTHER = "other"


class ApplicationStatus(str, Enum):  # applicationstatus
    SUBMITTED = "submitted"
    UNDER_REVIEW = "under_review"
    NEEDS_INFORMATION = "needs_information"
    SHORTLISTED = "shortlisted"
    INTERVIEW_SCHEDULED = "interview_scheduled"
    INTERVIEW_COMPLETED = "interview_completed"
    PENDING_DECISION = "pending_decision"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


FINAL_APPLICATION_STATUSES = frozenset({
    ApplicationStatus.ACCEPTED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.WITHDRAWN,
})


class HiringDecision(str, Enum):  # hiringdecision
    SELECT = "select"
    REJECT = "reject"


class ScreeningResult(str, Enum):  # screeningresult
    SHORTLIST = "shortlist"
    REJECT = "reject"
    NEEDS_INFORMATION = "needs_information"


class InterviewType(str, Enum):  # interviewtype
    INTERVIEW = "interview"
    TEST = "test"
    ROLE_PLAY = "role_play"


class InterviewMode(str, Enum):  # interviewmode
    IN_PERSON = "in_person"
    VIDEO = "video"
    PHONE = "phone"


class InterviewStatus(str, Enum):  # interviewstatus
    SCHEDULED = "scheduled"
    CONFIRMED = "confirmed"
    RESCHEDULE_REQUESTED = "reschedule_requested"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"


class EvaluationStatus(str, Enum):  # evaluationstatus
    PENDING = "pending"
    SUBMITTED = "submitted"
    CANCELLED = "cancelled"


class EvaluationRecommendation(str, Enum):  # evaluationrecommendation
    STRONG_HIRE = "strong_hire"
    HIRE = "hire"
    NO_HIRE = "no_hire"
    STRONG_NO_HIRE = "strong_no_hire"


class NotificationType(str, Enum):  # notificationtype
    REQUEST_SUBMITTED = "request_submitted"
    REQUEST_APPROVED = "request_approved"
    REQUEST_REJECTED = "request_rejected"
    REQUEST_CLARIFICATION_NEEDED = "request_clarification_needed"
    JOB_PROFILE_SUBMITTED = "job_profile_submitted"
    JOB_PROFILE_REVIEWED = "job_profile_reviewed"
    RUBRIC_REQUESTED = "rubric_requested"
    STRATEGY_SUBMITTED = "strategy_submitted"
    STRATEGY_REVIEWED = "strategy_reviewed"
    APPLICATION_RECEIVED = "application_received"
    APPLICATION_STATUS_CHANGED = "application_status_changed"
    MANAGER_INPUT_REQUESTED = "manager_input_requested"
    INTERVIEW_SCHEDULED = "interview_scheduled"
    INTERVIEW_UPDATED = "interview_updated"
    EVALUATION_ASSIGNED = "evaluation_assigned"
    EVALUATION_SUBMITTED = "evaluation_submitted"
    APPLICATIONS_FORWARDED_TO_HR = "applications_forwarded_to_hr"
    MANAGER_DECISION_RECORDED = "manager_decision_recorded"
    FINAL_DECISION = "final_decision"
