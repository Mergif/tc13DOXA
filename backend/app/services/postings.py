"""Job postings and their versions (spec step 3).

Every draft, AI regeneration and manual edit is saved as a NEW version; old
versions are never changed (the database refuses it too).

AI calls can take up to AI_SERVICE_TIMEOUT seconds, so each AI action runs in
three steps:
  1. read and check what is needed, then end the read transaction;
  2. call the AI service (no transaction open, no lock held);
  3. lock the posting row, check again that it can still change, save the
     version and make it current, commit.
If the AI fails, step 3 never runs: nothing is saved.
"""

import logging
import uuid
from collections.abc import Sequence

from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.integrations.ai_client import AIClient
from app.integrations.ai_schemas import (
    JobRequest,
    PostingContent,
    Requirement,
    RequirementCategory,
    RequirementLevel,
    Responsibility,
    Terms,
)
from app.models.base import utcnow
from app.models.enums import DocumentType, JobPostingStatus, PostingVersionSource
from app.models.job import EDITABLE_POSTING_STATUSES, JobPosting, JobPostingVersion
from app.models.recruitment import RecruitmentRequest, RecruitmentRequestStatus
from app.models.user import Permission, User
from app.services.errors import Conflict, Forbidden, NotFound, Unprocessable

logger = logging.getLogger("doxa.postings")

ACTIVE_STATUSES_EXCLUDED = (JobPostingStatus.CLOSED, JobPostingStatus.CANCELLED)


# --------------------------------------------------------------------------- #
# Access
# --------------------------------------------------------------------------- #
def can_view_all(user: User) -> bool:
    return user.can(Permission.JOB_POSTING_MANAGE) or user.can(Permission.JOB_DESCRIPTION_VALIDATE)


def get_posting(session: Session, posting_id: uuid.UUID, user: User) -> JobPosting:
    """The posting, if ``user`` may see it: recruiters and the HR Director see all,
    a manager sees the postings of their own requests."""
    posting = session.get(JobPosting, posting_id)
    if posting is None:
        raise NotFound("Job posting not found")
    if can_view_all(user):
        return posting
    if user.can(Permission.JOB_REQUEST_VIEW_OWN):
        request = session.get(RecruitmentRequest, posting.recruitment_request_id)
        if request is not None and request.requested_by == user.id:
            return posting
    raise Forbidden("Not enough permissions")


def list_postings(
    session: Session,
    user: User,
    status: JobPostingStatus | None = None,
    recruitment_request_id: uuid.UUID | None = None,
) -> Sequence[tuple[JobPosting, str | None]]:
    """Postings visible to ``user`` with the title of their current version, newest first."""
    statement = (
        select(JobPosting, JobPostingVersion.title)
        .join(JobPostingVersion, JobPostingVersion.id == JobPosting.current_version_id, isouter=True)
        .order_by(JobPosting.created_at.desc())
    )
    if not can_view_all(user):
        if not user.can(Permission.JOB_REQUEST_VIEW_OWN):
            raise Forbidden("Not enough permissions")
        statement = statement.join(
            RecruitmentRequest, RecruitmentRequest.id == JobPosting.recruitment_request_id
        ).where(RecruitmentRequest.requested_by == user.id)
    if status is not None:
        statement = statement.where(JobPosting.status == status)
    if recruitment_request_id is not None:
        statement = statement.where(JobPosting.recruitment_request_id == recruitment_request_id)
    return session.exec(statement).all()


def list_versions(session: Session, posting: JobPosting) -> Sequence[JobPostingVersion]:
    statement = (
        select(JobPostingVersion)
        .where(JobPostingVersion.posting_id == posting.id)
        .order_by(JobPostingVersion.version_no.desc())
    )
    return session.exec(statement).all()


def get_version(session: Session, posting: JobPosting, version_id: uuid.UUID) -> JobPostingVersion:
    version = session.get(JobPostingVersion, version_id)
    if version is None or version.posting_id != posting.id:
        raise NotFound("Version not found for this posting")
    return version


# --------------------------------------------------------------------------- #
# Creating a posting
# --------------------------------------------------------------------------- #
def _job_request_from_form(request: RecruitmentRequest) -> JobRequest:
    """A request written with the classic form, in the AI service's format. Nothing is invented: the
    form columns hold no city, so ``positions`` stays empty and the posting reports "no location"."""
    lines = [line.strip().lstrip("-•*").strip() for line in (request.responsibilities or "").splitlines()]
    return JobRequest(
        title=request.title,
        reason=request.description or "",
        responsibilities=[
            Responsibility(id=f"r{i}", text=text) for i, text in enumerate(filter(None, lines), start=1)
        ],
        requirements=[
            Requirement(
                id=f"q{i}", label=skill["name"], category=RequirementCategory.skill, reason="",
                level=RequirementLevel.MUST_HAVE if skill.get("essential", True) else RequirementLevel.TEACHABLE,
            )
            for i, skill in enumerate(request.required_skills or [], start=1)
        ],
    )


def job_request_of(request: RecruitmentRequest) -> JobRequest:
    if request.job_request is None:
        return _job_request_from_form(request)
    try:
        return JobRequest.model_validate(request.job_request)
    except ValidationError as exc:
        raise Unprocessable(f"The stored job_request of this recruitment request is invalid: {exc.errors()[:3]}") from None


def create_posting(
    session: Session, user: User, recruitment_request_id: uuid.UUID, required_document_types: list[DocumentType]
) -> JobPosting:
    request = session.get(RecruitmentRequest, recruitment_request_id)
    if request is None:
        raise NotFound("Recruitment request not found")
    if request.status != RecruitmentRequestStatus.APPROVED:
        raise Conflict(f"A posting needs an approved recruitment request (this one is {request.status.value})")
    job_request_of(request)
    active = session.exec(
        select(JobPosting.id).where(
            JobPosting.recruitment_request_id == request.id,
            JobPosting.status.not_in(ACTIVE_STATUSES_EXCLUDED),
        )
    ).first()
    if active is not None:
        raise Conflict(f"This recruitment request already has an active posting ({active})")

    posting = JobPosting(
        recruitment_request_id=request.id,
        required_document_types=[t.name for t in required_document_types],
        created_by=user.id,
    )
    session.add(posting)
    try:
        session.commit()
    except IntegrityError:  # another recruiter created one at the same moment
        session.rollback()
        raise Conflict("This recruitment request already has an active posting") from None
    session.refresh(posting)
    return posting


# --------------------------------------------------------------------------- #
# Versions
# --------------------------------------------------------------------------- #
def _require_editable(posting: JobPosting, after_ai: bool = False) -> None:
    if posting.status not in EDITABLE_POSTING_STATUSES:
        suffix = " The AI answer was discarded." if after_ai else ""
        raise Conflict(
            f"The posting is {posting.status.value}: new versions can only be added while it is "
            f"draft or refused by HR.{suffix}"
        )


def _prepare(session: Session, posting: JobPosting) -> JobRequest:
    """Step 1 checks shared by every AI action. Returns the request to send to the AI."""
    _require_editable(posting)
    request = session.get(RecruitmentRequest, posting.recruitment_request_id)
    return job_request_of(request)


def _base_version(session: Session, posting: JobPosting, base_version_id: uuid.UUID | None) -> JobPostingVersion | None:
    if base_version_id is not None:
        return get_version(session, posting, base_version_id)
    if posting.current_version_id is None:
        return None
    return session.get(JobPostingVersion, posting.current_version_id)


def _end_read_transaction(session: Session) -> None:
    """Release the database connection before the (slow) AI call."""
    session.rollback()


def save_version(
    session: Session,
    posting_id: uuid.UUID,
    created_by: uuid.UUID,
    *,
    source: PostingVersionSource,
    content: PostingContent,
    terms: Terms,
    missing: list[str],
    ready: bool,
    tokens: int = 0,
    base_version_id: uuid.UUID | None = None,
    instruction: str | None = None,
    first_only: bool = False,
) -> JobPostingVersion:
    """Step 3: lock the posting, number the version, save it, make it current, commit."""
    posting = session.exec(
        select(JobPosting).where(JobPosting.id == posting_id).with_for_update()
        # populate_existing: use the freshly locked row, not a copy loaded earlier in this session
        .execution_options(populate_existing=True)
    ).one_or_none()
    if posting is None:
        raise NotFound("Job posting not found")
    _require_editable(posting, after_ai=True)
    if first_only and posting.current_version_id is not None:
        raise Conflict("The posting already has a draft; use regenerate or a manual edit. The AI answer was discarded.")

    last = session.exec(
        select(func.coalesce(func.max(JobPostingVersion.version_no), 0)).where(JobPostingVersion.posting_id == posting.id)
    ).one()
    version = JobPostingVersion(
        posting_id=posting.id,
        version_no=last + 1,
        source=source,
        base_version_id=base_version_id,
        instruction=instruction,
        content=content.model_dump(mode="json"),
        title=content.title.strip(),
        language=content.language,
        terms=terms.model_dump(mode="json"),
        missing=missing,
        ready=ready,
        tokens=tokens,
        created_by=created_by,
    )
    session.add(version)
    session.flush()  # the version must exist before the posting points at it

    posting.current_version_id = version.id
    if posting.status == JobPostingStatus.HR_REFUSED:
        # Revising after an HR refusal: back to the recruiter's draft; the old
        # channel plan belonged to the previous version. HR's comment is kept.
        posting.status = JobPostingStatus.DRAFT
        posting.channel_plan_id = None
    posting.updated_at = utcnow()
    session.commit()
    session.refresh(version)
    logger.info("Posting %s: version %s saved (%s)", posting.id, version.version_no, source.value)
    return version


def generate_draft(session: Session, ai: AIClient, user: User, posting_id: uuid.UUID, terms: Terms) -> JobPostingVersion:
    """First AI draft from the approved request and the recruiter's terms."""
    user_id = user.id
    posting = get_posting(session, posting_id, user)
    job_request = _prepare(session, posting)
    if posting.current_version_id is not None:
        raise Conflict("The posting already has a draft; use regenerate or a manual edit")
    _end_read_transaction(session)

    result = ai.draft_posting(job_request, terms)

    return save_version(
        session, posting_id, user_id, source=PostingVersionSource.AI_DRAFT, content=result.posting,
        terms=terms, missing=result.missing, ready=result.ready, tokens=result.tokens, first_only=True,
    )


def regenerate(
    session: Session,
    ai: AIClient,
    user: User,
    posting_id: uuid.UUID,
    instruction: str,
    base_version_id: uuid.UUID | None = None,
    terms: Terms | None = None,
) -> JobPostingVersion:
    """AI revision of a version (current by default) following the recruiter's instruction."""
    user_id = user.id
    posting = get_posting(session, posting_id, user)
    job_request = _prepare(session, posting)
    base = _base_version(session, posting, base_version_id)
    if base is None:
        raise Conflict("There is no version to regenerate yet; generate the first draft")
    base_id = base.id
    previous = PostingContent.model_validate(base.content)
    terms = terms or Terms.model_validate(base.terms)
    _end_read_transaction(session)

    result = ai.draft_posting(job_request, terms, previous, instruction)

    return save_version(
        session, posting_id, user_id, source=PostingVersionSource.AI_REGENERATE, content=result.posting,
        terms=terms, missing=result.missing, ready=result.ready, tokens=result.tokens,
        base_version_id=base_id, instruction=instruction,
    )


def manual_edit(
    session: Session,
    ai: AIClient,
    user: User,
    posting_id: uuid.UUID,
    content: PostingContent,
    base_version_id: uuid.UUID | None = None,
) -> JobPostingVersion:
    """Content edited by the recruiter, checked for completeness by the AI service (no LLM)."""
    user_id = user.id
    posting = get_posting(session, posting_id, user)
    job_request = _prepare(session, posting)
    base = _base_version(session, posting, base_version_id)
    base_id = base.id if base is not None else None
    _end_read_transaction(session)

    check = ai.check_completeness(content, job_request)

    return save_version(
        session, posting_id, user_id, source=PostingVersionSource.MANUAL_EDIT, content=content,
        terms=content.terms, missing=check.missing, ready=check.ready, tokens=0, base_version_id=base_id,
    )
