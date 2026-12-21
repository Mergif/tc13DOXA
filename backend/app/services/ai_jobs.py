"""AI work that runs AFTER the HTTP answer (FastAPI BackgroundTasks), so nobody waits 30-90 s.

    after HR approves a request      -> create the posting + first AI draft (empty terms: the recruiter fills them)
    after a version is approved      -> AI channel plan for it
    after a candidate applies        -> CV profiled + indexed by the AI service (screening / search need it)
    recruiter clicks "AI screening"  -> CVs not indexed yet are indexed, then all applicants are screened

Every job opens its own session (the request's one is closed by then), never raises (a failure is logged
and notified), and reuses the same services as the manual endpoints, so the same checks and locks apply.
The AI only suggests: nothing here changes an application's status.

Tests replace ``get_job_runner`` so the jobs use the test transaction and the fake AI.
"""

import functools
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends
from pydantic import ValidationError
from sqlalchemy.orm.attributes import flag_modified
from sqlmodel import Session, select

from app.database.session import engine
from app.integrations import object_storage
from app.core.config import settings
from app.integrations.ai_client import AIClient, AIServiceError
from app.integrations.ai_schemas import JobRequest, Terms
from app.models import Application, CandidateDocument, JobPosting, JobPostingVersion, RecruitmentRequest, User
from app.models.base import utcnow
from app.models.enums import ApplicationStatus, DocumentType, NotificationType
from app.models.user import UserRole
from app.services import channel_plans, postings
from app.services.errors import ServiceError, Unprocessable
from app.services.notifications import notify, users_with_role

logger = logging.getLogger("doxa.ai_jobs")

# Applications the AI still looks at (not withdrawn / already decided).
SCREENABLE = (
    ApplicationStatus.SUBMITTED, ApplicationStatus.UNDER_REVIEW, ApplicationStatus.NEEDS_INFORMATION,
    ApplicationStatus.SHORTLISTED,
)
PDF = "application/pdf"


@dataclass
class JobRunner:
    """What a background job needs: a way to open a session, and the AI client."""

    open_session: Callable[[], Session]
    ai: AIClient


BACKGROUND_TIMEOUT = 600.0  # nobody waits on these: CV profiling ~1-3 min, screening 30 CVs several minutes


def get_job_runner() -> JobRunner:
    ai = AIClient(settings.AI_SERVICE_URL, settings.AI_SERVICE_KEY,
                  max(settings.AI_SERVICE_TIMEOUT, BACKGROUND_TIMEOUT))
    return JobRunner(lambda: Session(engine), ai)


JobRunnerDep = Annotated[JobRunner, Depends(get_job_runner)]


def _safe(job: Callable) -> Callable:
    """A background job must never raise: log the crash instead (the HTTP answer is already sent)."""
    @functools.wraps(job)
    def run(*args, **kwargs):
        try:
            return job(*args, **kwargs)
        except Exception:
            logger.exception("Background AI job %s crashed", job.__name__)
    return run


def _error(exc: Exception) -> str:
    detail = getattr(exc, "detail", None) or str(exc) or type(exc).__name__
    return str(detail)[:500]


def _tell(session: Session, recipients: list[User | None], ok: bool, title: str, message: str,
          request_id: uuid.UUID | None = None) -> None:
    notify(session, recipients, NotificationType.AI_TASK_COMPLETED if ok else NotificationType.AI_TASK_FAILED,
           title, message, recruitment_request_id=request_id)
    session.commit()


# --------------------------------------------------------------------------- #
# Posting draft after HR approval (Q4/Q5)
# --------------------------------------------------------------------------- #
@_safe
def draft_posting_after_approval(runner: JobRunner, request_id: uuid.UUID, approver_id: uuid.UUID) -> None:
    with runner.open_session() as session:
        approver = session.get(User, approver_id)
        title = (session.get(RecruitmentRequest, request_id) or RecruitmentRequest(title="?")).title
        recruiters = users_with_role(session, UserRole.RECRUITER)
        try:
            posting = postings.create_posting(session, approver, request_id, [DocumentType.CV])
        except ServiceError as exc:  # no job_request (request written without the assistant), already a posting...
            session.rollback()
            logger.info("Request %s: no automatic posting (%s)", request_id, _error(exc))
            _tell(session, recruiters, False, "Posting not drafted automatically",
                  f"'{title}': {_error(exc)} Create the posting by hand.", request_id)
            return
        posting_id = posting.id
        try:
            version = postings.generate_draft(session, runner.ai, approver, posting_id, Terms())
        except (AIServiceError, ServiceError) as exc:
            session.rollback()
            logger.warning("Posting %s: automatic draft failed: %s", posting_id, _error(exc))
            _tell(session, recruiters, False, "AI posting draft failed",
                  f"'{title}': the posting was created but the AI draft failed ({_error(exc)}). "
                  "Use 'generate draft' on the posting to retry.", request_id)
            return
        todo = "" if version.ready else " Still to complete: " + "; ".join(version.missing[:5]) + "."
        _tell(session, recruiters, True, "AI posting draft ready",
              f"'{title}': version {version.version_no} is ready for review.{todo}", request_id)


# --------------------------------------------------------------------------- #
# Channel plan after the recruiter approved a version (Q6)
# --------------------------------------------------------------------------- #
@_safe
def channel_plan_after_version_approval(runner: JobRunner, posting_id: uuid.UUID, version_id: uuid.UUID,
                                        user_id: uuid.UUID) -> None:
    with runner.open_session() as session:
        user = session.get(User, user_id)
        posting = session.get(JobPosting, posting_id)
        request_id = posting.recruitment_request_id if posting else None
        try:
            plan = channel_plans.generate_plan(session, runner.ai, user, posting_id, version_id, [])
        except (AIServiceError, ServiceError) as exc:
            session.rollback()
            logger.warning("Posting %s: automatic channel plan failed: %s", posting_id, _error(exc))
            _tell(session, [session.get(User, user_id)], False, "AI channel plan failed",
                  f"{_error(exc)} Use 'channel plan' on the posting to retry.", request_id)
            return
        picked = [c["name"] for c in plan.channels if c.get("selected")]
        _tell(session, [session.get(User, user_id)], True, "AI channel plan ready",
              "Suggested channels: " + (", ".join(picked) or "none") + ". Review and approve the plan.", request_id)


# --------------------------------------------------------------------------- #
# CV indexing (Q14) - stored in applications.ai_screening["cv"]
# --------------------------------------------------------------------------- #
def _set(session: Session, application_id: uuid.UUID, key: str, value: Any) -> None:
    application = session.exec(
        select(Application).where(Application.id == application_id).with_for_update()
        .execution_options(populate_existing=True)
    ).one()
    data = dict(application.ai_screening or {})
    data[key] = value
    application.ai_screening = data
    flag_modified(application, "ai_screening")
    session.commit()


def _indexed_elsewhere(session: Session, document_id: uuid.UUID) -> dict | None:
    """The same CV document indexed for another application (cv_id = document id): no new AI call."""
    for data in session.exec(select(Application.ai_screening).where(Application.cv_document_id == document_id)):
        cv = (data or {}).get("cv") or {}
        if cv.get("status") == "indexed":
            return cv
    return None


def _read(document: CandidateDocument) -> bytes:
    stream = object_storage.open_stream(document.storage_key)
    if stream is None:
        raise FileNotFoundError("CV file missing in storage")
    return b"".join(stream)


def index_cv(session: Session, ai: AIClient, application_id: uuid.UUID) -> dict:
    """Index the application's CV unless already done. Returns the stored "cv" state."""
    application = session.get(Application, application_id)
    current = (application.ai_screening or {}).get("cv") or {}
    if current.get("status") == "indexed":
        return current
    document = session.get(CandidateDocument, application.cv_document_id)
    if document.mime_type != PDF:
        state = {"status": "unsupported", "error": "The AI reads PDF CVs only", "at": utcnow().isoformat()}
        _set(session, application_id, "cv", state)
        return state
    done = _indexed_elsewhere(session, document.id)
    if done is not None:
        _set(session, application_id, "cv", done)
        return done
    as_of = document.uploaded_at.date().isoformat()
    try:
        pdf = _read(document)
        session.rollback()  # release the connection during the AI call
        result = ai.profile_cv(str(document.id), pdf, as_of)
        state = {"status": "indexed", "document_id": str(document.id), "chunks": result.indexed_chunks,
                 "language": result.language, "warnings": result.warnings, "tokens": result.tokens,
                 "at": utcnow().isoformat()}
    except (AIServiceError, ServiceError, FileNotFoundError) as exc:
        session.rollback()
        logger.warning("Application %s: CV indexing failed: %s", application_id, _error(exc))
        state = {"status": "failed", "document_id": str(document.id), "error": _error(exc), "at": utcnow().isoformat()}
    _set(session, application_id, "cv", state)
    return state


@_safe
def index_cv_after_apply(runner: JobRunner, application_id: uuid.UUID) -> None:
    with runner.open_session() as session:
        index_cv(session, runner.ai, application_id)


# --------------------------------------------------------------------------- #
# AI screening of a posting's applicants (Q13/Q14) - applications.ai_screening["screening"]
# --------------------------------------------------------------------------- #
def screening_inputs(session: Session, posting: JobPosting) -> tuple[JobRequest, str]:
    request = session.get(RecruitmentRequest, posting.recruitment_request_id)
    try:
        job = JobRequest.model_validate(request.job_request or {})
    except ValidationError:
        raise Unprocessable("This request has no valid structured job request to screen against") from None
    if not job.requirements:
        raise Unprocessable("This request has no requirements to screen against")
    version = session.get(JobPostingVersion, posting.current_version_id) if posting.current_version_id else None
    return job, (version.language if version else "fr")


@_safe
def screen_posting(runner: JobRunner, posting_id: uuid.UUID, user_id: uuid.UUID, top_n: int = 30) -> None:
    with runner.open_session() as session:
        posting = session.get(JobPosting, posting_id)
        request_id = posting.recruitment_request_id
        try:
            job, language = screening_inputs(session, posting)
            application_ids = list(session.exec(select(Application.id).where(
                Application.job_posting_id == posting_id, Application.status.in_(SCREENABLE))))
            by_cv: dict[str, uuid.UUID] = {}
            for application_id in application_ids:
                state = index_cv(session, runner.ai, application_id)
                if state.get("status") == "indexed":
                    by_cv.setdefault(state["document_id"], application_id)
            if not by_cv:
                raise Unprocessable("No applicant has an indexed PDF CV yet")
            session.rollback()
            result = runner.ai.screen(job, list(by_cv), top_n=min(top_n, len(by_cv)), language=language)
        except (AIServiceError, ServiceError) as exc:
            session.rollback()
            logger.warning("Posting %s: AI screening failed: %s", posting_id, _error(exc))
            _tell(session, [session.get(User, user_id)], False, "AI screening failed", _error(exc), request_id)
            return
        run_at = utcnow().isoformat()
        for candidate in result.candidates:
            application_id = by_cv.get(candidate.cv_id)
            if application_id is None:  # the AI answered about a CV we did not send: ignore it
                continue
            _set(session, application_id, "screening", {
                **candidate.model_dump(mode="json"), "pool_size": result.pool_size, "run_at": run_at,
                "run_by": str(user_id),
            })
        shortlist = sum(c.suggestion == "shortlist" for c in result.candidates)
        _tell(session, [session.get(User, user_id)], True, "AI screening ready",
              f"{len(result.candidates)} applicants ranked, {result.judged} read in detail, "
              f"{shortlist} suggested for the shortlist. You decide.", request_id)
