"""Posting workflow after the recruiter's work.

    DRAFT / HR_REFUSED --submit (recruiter)--> PENDING_HR
    PENDING_HR --hr_decide (HR Director)--> HR_APPROVED | HR_REFUSED (comment required)
    HR_APPROVED --publish (recruiter, with deadline)--> PUBLISHED   (on DOXA; candidates can apply)
    PUBLISHED --close (recruiter)--> CLOSED
    any status before PUBLISHED --cancel (recruiter)--> CANCELLED

Publication on external channels is not automated: the recruiter posts the
approved captions and records where (record_channel_publication).
"""

import logging
import uuid

from sqlmodel import Session, select

from app.models.base import utcnow
from app.models.enums import JobPostingStatus, NotificationType, ReviewDecision
from datetime import datetime

from app.models.job import EDITABLE_POSTING_STATUSES, ChannelPlan, JobPosting, JobPostingVersion
from app.models.recruitment import RecruitmentRequest
from app.models.notification import Notification
from app.models.user import User, UserRole
from app.services.channel_plans import _lock_posting, get_plan
from app.services.errors import Conflict, Unprocessable
from app.services.postings import get_posting

logger = logging.getLogger("doxa.postings")


def _notify(session: Session, recipient_id: uuid.UUID, notification_type: NotificationType, title: str, message: str,
            recruitment_request_id: uuid.UUID) -> None:
    session.add(Notification(
        recipient_id=recipient_id, notification_type=notification_type, title=title[:200], message=message,
        recruitment_request_id=recruitment_request_id,
    ))


def _notify_role(session: Session, role: UserRole, notification_type: NotificationType, title: str, message: str,
                 recruitment_request_id: uuid.UUID) -> None:
    recipients = session.exec(select(User.id).where(User.role == role, User.is_active.is_(True))).all()
    for recipient_id in recipients:
        session.add(Notification(
            recipient_id=recipient_id, notification_type=notification_type, title=title[:200], message=message,
            recruitment_request_id=recruitment_request_id,
        ))


def _latest_approved_plan(session: Session, version_id: uuid.UUID) -> ChannelPlan | None:
    return session.exec(
        select(ChannelPlan)
        .where(ChannelPlan.posting_version_id == version_id, ChannelPlan.decision == ReviewDecision.APPROVED)
        .order_by(ChannelPlan.decided_at.desc())
    ).first()


def submit_to_hr(session: Session, user: User, posting_id: uuid.UUID, plan_id: uuid.UUID | None) -> JobPosting:
    """Send the approved current version and an approved channel plan of it to the HR Director.
    Without ``plan_id`` the most recently approved plan of the current version is used."""
    get_posting(session, posting_id, user)  # 404 / 403
    posting = _lock_posting(session, posting_id)
    if posting.status not in EDITABLE_POSTING_STATUSES:
        raise Conflict(f"The posting is {posting.status.value}; only a draft or a posting refused by HR can be submitted")
    if posting.current_version_id is None:
        raise Conflict("The posting has no version yet")
    version = session.get(JobPostingVersion, posting.current_version_id)
    if version.decision != ReviewDecision.APPROVED:
        raise Conflict(f"Approve version {version.version_no} before submitting to HR")

    if plan_id is not None:
        plan = get_plan(session, posting, plan_id)
        if plan.posting_version_id != version.id:
            raise Conflict("This channel plan belongs to an older version of the posting")
        if plan.decision != ReviewDecision.APPROVED:
            raise Conflict(f"This channel plan is {plan.decision.value}; approve it before submitting")
    else:
        plan = _latest_approved_plan(session, version.id)
        if plan is None:
            raise Conflict(f"Approve a channel plan for version {version.version_no} before submitting to HR")

    resubmission = posting.status == JobPostingStatus.HR_REFUSED
    posting.channel_plan_id = plan.id
    posting.status = JobPostingStatus.PENDING_HR
    posting.submitted_at = posting.updated_at = utcnow()
    selected = ", ".join(c["name"] for c in plan.channels if c.get("selected"))
    _notify_role(
        session, UserRole.HR_DIRECTOR, NotificationType.POSTING_SUBMITTED,
        f"Job posting to review: {version.title}",
        f"{'Resubmitted after your refusal' if resubmission else 'Submitted'} by the recruiter: "
        f"version {version.version_no}, channels: {selected}.",
        posting.recruitment_request_id,
    )
    session.commit()
    session.refresh(posting)
    logger.info("Posting %s submitted to HR (version %s, plan %s)", posting.id, version.version_no, plan.id)
    return posting


def _title(session: Session, posting: JobPosting) -> str:
    version = session.get(JobPostingVersion, posting.current_version_id) if posting.current_version_id else None
    return version.title if version else "job posting"


def _require_status(posting: JobPosting, *allowed: JobPostingStatus, action: str) -> None:
    if posting.status not in allowed:
        expected = " or ".join(s.value for s in allowed)
        raise Conflict(f"Cannot {action}: the posting is {posting.status.value} (expected {expected})")


# --------------------------------------------------------------------------- #
# HR Director
# --------------------------------------------------------------------------- #
def hr_decide(session: Session, user: User, posting_id: uuid.UUID, approve: bool, comment: str | None) -> JobPosting:
    """The HR Director approves or refuses the submitted version + channel plan."""
    get_posting(session, posting_id, user)
    posting = _lock_posting(session, posting_id)
    _require_status(posting, JobPostingStatus.PENDING_HR, action="decide")
    if not approve and not comment:
        raise Unprocessable("A comment is required to refuse a posting (it tells the recruiter what to change)")

    posting.status = JobPostingStatus.HR_APPROVED if approve else JobPostingStatus.HR_REFUSED
    posting.hr_comment = comment
    posting.hr_decided_by, posting.hr_decided_at = user.id, utcnow()
    posting.updated_at = posting.hr_decided_at
    title = _title(session, posting)
    _notify(
        session, posting.created_by, NotificationType.POSTING_REVIEWED,
        f"{'Approved' if approve else 'Refused'} by HR: {title}",
        ("The HR Director approved the posting; you can publish it." if approve
         else f"The HR Director refused the posting: {comment}"),
        posting.recruitment_request_id,
    )
    session.commit()
    session.refresh(posting)
    logger.info("Posting %s %s by HR", posting.id, posting.status.value)
    return posting


# --------------------------------------------------------------------------- #
# Publication and end of life (recruiter)
# --------------------------------------------------------------------------- #
def publish(session: Session, user: User, posting_id: uuid.UUID, application_deadline: datetime) -> JobPosting:
    """Publish an HR-approved posting on DOXA: candidates can apply until the deadline."""
    get_posting(session, posting_id, user)
    posting = _lock_posting(session, posting_id)
    _require_status(posting, JobPostingStatus.HR_APPROVED, action="publish")
    now = utcnow()
    if application_deadline <= now:
        raise Unprocessable("The application deadline must be in the future")

    posting.status = JobPostingStatus.PUBLISHED
    posting.application_deadline = application_deadline
    posting.published_at, posting.published_by = now, user.id
    posting.updated_at = now
    request = session.get(RecruitmentRequest, posting.recruitment_request_id)
    _notify(
        session, request.requested_by, NotificationType.POSTING_PUBLISHED,
        f"Published: {_title(session, posting)}",
        f"The job posting for your request is published. Applications are open until "
        f"{application_deadline.date().isoformat()}.",
        posting.recruitment_request_id,
    )
    session.commit()
    session.refresh(posting)
    return posting


def record_channel_publication(
    session: Session,
    user: User,
    posting_id: uuid.UUID,
    channel_id: str,
    external_url: str | None,
    published_at: datetime | None,
) -> ChannelPlan:
    """Record where a selected channel of the submitted plan was actually posted."""
    get_posting(session, posting_id, user)
    posting = _lock_posting(session, posting_id)
    _require_status(posting, JobPostingStatus.PUBLISHED, action="record a publication")
    plan = session.get(ChannelPlan, posting.channel_plan_id)
    channels = [dict(c) for c in plan.channels]
    entry = next((c for c in channels if c["channel_id"] == channel_id), None)
    if entry is None:
        raise Unprocessable(f"Unknown channel '{channel_id}' in the approved plan")
    if not entry.get("selected"):
        raise Conflict(f"Channel '{channel_id}' was not selected in the approved plan")
    when = published_at or utcnow()
    if when > utcnow():
        raise Unprocessable("published_at cannot be in the future")
    entry["published_at"] = when.isoformat()
    entry["external_url"] = external_url
    plan.channels = channels
    plan.updated_at = utcnow()
    session.commit()
    session.refresh(plan)
    return plan


def close(session: Session, user: User, posting_id: uuid.UUID) -> JobPosting:
    """Stop accepting applications."""
    get_posting(session, posting_id, user)
    posting = _lock_posting(session, posting_id)
    _require_status(posting, JobPostingStatus.PUBLISHED, action="close")
    posting.status = JobPostingStatus.CLOSED
    posting.closed_at = posting.updated_at = utcnow()
    session.commit()
    session.refresh(posting)
    return posting


def cancel(session: Session, user: User, posting_id: uuid.UUID) -> JobPosting:
    """Abandon a posting that was never published (the request can then get a new one)."""
    get_posting(session, posting_id, user)
    posting = _lock_posting(session, posting_id)
    _require_status(
        posting, JobPostingStatus.DRAFT, JobPostingStatus.PENDING_HR, JobPostingStatus.HR_REFUSED,
        JobPostingStatus.HR_APPROVED, action="cancel",
    )
    posting.status = JobPostingStatus.CANCELLED
    posting.closed_at = posting.updated_at = utcnow()
    session.commit()
    session.refresh(posting)
    return posting
