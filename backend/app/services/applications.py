"""Shared rules for applications (spec steps 5-9): who may see one, allowed status
changes (each one written to application_status_history), candidate files."""

import hashlib
import uuid
from pathlib import Path
from urllib.parse import quote

from fastapi import UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import or_
from sqlmodel import Session, select

from app.core.config import settings
from app.integrations import object_storage
from app.models import (
    Application,
    ApplicationStatusHistory,
    CandidateDocument,
    CandidateProfile,
    Evaluation,
    Interview,
    JobPosting,
    RecruitmentRequest,
)
from app.models.base import utcnow
from app.models.enums import ApplicationStatus as S
from app.models.enums import DocumentType, EvaluationStatus, InterviewStatus
from app.models.user import Permission, User, UserRole
from app.services.errors import Conflict, Forbidden, NotFound, Unprocessable

# --------------------------------------------------------------------------- #
# Status workflow (docs/database-design-decisions.md §2.4)
# --------------------------------------------------------------------------- #
TRANSITIONS: dict[S, set[S]] = {
    S.SUBMITTED: {S.UNDER_REVIEW, S.NEEDS_INFORMATION, S.SHORTLISTED, S.REJECTED, S.WITHDRAWN},
    S.UNDER_REVIEW: {S.NEEDS_INFORMATION, S.SHORTLISTED, S.REJECTED, S.WITHDRAWN},
    S.NEEDS_INFORMATION: {S.UNDER_REVIEW, S.REJECTED, S.WITHDRAWN},
    S.SHORTLISTED: {S.INTERVIEW_SCHEDULED, S.REJECTED, S.WITHDRAWN},
    S.INTERVIEW_SCHEDULED: {S.SHORTLISTED, S.INTERVIEW_COMPLETED, S.WITHDRAWN},
    S.INTERVIEW_COMPLETED: {S.INTERVIEW_SCHEDULED, S.PENDING_DECISION, S.WITHDRAWN},
    S.PENDING_DECISION: {S.INTERVIEW_SCHEDULED, S.ACCEPTED, S.REJECTED, S.WITHDRAWN},
}
FINAL = {S.ACCEPTED, S.REJECTED, S.WITHDRAWN}
ACTIVE_INTERVIEW = (InterviewStatus.SCHEDULED, InterviewStatus.CONFIRMED, InterviewStatus.RESCHEDULE_REQUESTED)


def change_status(session: Session, application: Application, new: S, user: User | None,
                  comment: str | None = None) -> None:
    """The only way to change an application's status. The caller commits."""
    if new not in TRANSITIONS.get(application.status, set()):
        raise Conflict(f"An application cannot go from {application.status.value} to {new.value}")
    session.add(ApplicationStatusHistory(application_id=application.id, from_status=application.status,
                                         to_status=new, changed_by=user.id if user else None, comment=comment))
    application.status = new
    application.updated_at = utcnow()
    session.add(application)


# --------------------------------------------------------------------------- #
# Access
# --------------------------------------------------------------------------- #
def profile_of(session: Session, user: User) -> CandidateProfile:
    profile = session.exec(select(CandidateProfile).where(CandidateProfile.user_id == user.id)).first()
    if profile is None:
        raise NotFound("Candidate profile not found: create it first (POST /candidates/me)")
    return profile


def request_of(session: Session, application: Application) -> RecruitmentRequest:
    posting = session.get(JobPosting, application.job_posting_id)
    return session.get(RecruitmentRequest, posting.recruitment_request_id)


def _is_assigned_evaluator(session: Session, user: User, application_id: uuid.UUID) -> bool:
    return session.exec(
        select(Evaluation.id).join(Interview, Interview.id == Evaluation.interview_id).where(
            Interview.application_id == application_id, Evaluation.evaluator_id == user.id,
            Evaluation.status != EvaluationStatus.CANCELLED)
    ).first() is not None


def can_view(session: Session, user: User, application: Application) -> bool:
    if user.can(Permission.APPLICATION_VIEW_ALL):
        return True
    if user.role == UserRole.CANDIDATE:
        profile = session.exec(select(CandidateProfile).where(CandidateProfile.user_id == user.id)).first()
        return profile is not None and profile.id == application.candidate_id
    if user.role == UserRole.MANAGER:
        return request_of(session, application).requested_by == user.id
    if user.role == UserRole.INTERNAL_EVALUATOR:  # organises evaluations of shortlisted candidates
        return application.status not in (S.SUBMITTED, S.UNDER_REVIEW, S.NEEDS_INFORMATION)
    if user.role == UserRole.OPERATIONAL_EVALUATOR:
        return _is_assigned_evaluator(session, user, application.id)
    return False


def get_visible(session: Session, user: User, application_id: uuid.UUID, *, for_update: bool = False) -> Application:
    query = select(Application).where(Application.id == application_id)
    if for_update:
        query = query.with_for_update().execution_options(populate_existing=True)
    application = session.exec(query).first()
    if application is None or not can_view(session, user, application):
        raise NotFound("Application not found")
    return application


def visible_filter(session: Session, user: User):
    """WHERE clause for the applications a user may list (None = all)."""
    if user.can(Permission.APPLICATION_VIEW_ALL):
        return None
    if user.role == UserRole.MANAGER:
        return Application.job_posting_id.in_(
            select(JobPosting.id).join(RecruitmentRequest, RecruitmentRequest.id == JobPosting.recruitment_request_id)
            .where(RecruitmentRequest.requested_by == user.id))
    if user.role == UserRole.INTERNAL_EVALUATOR:
        return Application.status.not_in([S.SUBMITTED, S.UNDER_REVIEW, S.NEEDS_INFORMATION])
    if user.role == UserRole.OPERATIONAL_EVALUATOR:
        return Application.id.in_(
            select(Interview.application_id).join(Evaluation, Evaluation.interview_id == Interview.id)
            .where(Evaluation.evaluator_id == user.id, Evaluation.status != EvaluationStatus.CANCELLED))
    raise Forbidden("Not enough permissions")


def require_manager_of(session: Session, user: User, application: Application) -> RecruitmentRequest:
    request = request_of(session, application)
    if user.role != UserRole.MANAGER or request.requested_by != user.id:
        raise Forbidden("Only the manager who requested this recruitment can do this")
    return request


def application_documents(session: Session, application: Application) -> list[CandidateDocument]:
    return list(session.exec(select(CandidateDocument).where(or_(
        CandidateDocument.id == application.cv_document_id,
        CandidateDocument.application_id == application.id,
    )).order_by(CandidateDocument.uploaded_at)).all())


def missing_documents(session: Session, application: Application) -> list[DocumentType]:
    posting = session.get(JobPosting, application.job_posting_id)
    present = {d.document_type for d in application_documents(session, application)}
    return [DocumentType[name] for name in posting.required_document_types if DocumentType[name] not in present]


def refresh_after_interviews(session: Session, application: Application, user: User | None) -> None:
    """INTERVIEW_SCHEDULED -> INTERVIEW_COMPLETED when nothing is planned any more and every
    evaluation of a completed interview is in; -> SHORTLISTED when all interviews were cancelled."""
    if application.status != S.INTERVIEW_SCHEDULED:
        return
    interviews = session.exec(select(Interview).where(Interview.application_id == application.id)).all()
    if any(i.status in ACTIVE_INTERVIEW for i in interviews):
        return
    completed = [i.id for i in interviews if i.status == InterviewStatus.COMPLETED]
    if not completed:
        change_status(session, application, S.SHORTLISTED, user, "All interviews were cancelled")
        return
    pending = session.exec(select(Evaluation.id).where(
        Evaluation.interview_id.in_(completed), Evaluation.status == EvaluationStatus.PENDING)).first()
    submitted = session.exec(select(Evaluation.id).where(
        Evaluation.interview_id.in_(completed), Evaluation.status == EvaluationStatus.SUBMITTED)).first()
    if pending is None and submitted is not None:
        change_status(session, application, S.INTERVIEW_COMPLETED, user, "All evaluations submitted")


# --------------------------------------------------------------------------- #
# Files (Khadidja's upload rules: PDF or DOCX, checked by content, size limit,
# the user's file name is never used as a key). The bytes go to object storage
# (Neon bucket); Postgres keeps only the key.
# --------------------------------------------------------------------------- #
FILE_TYPES = {
    ".pdf": (b"%PDF-", "application/pdf"),
    ".docx": (b"PK\x03\x04", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
}


def store_upload(session: Session, candidate: CandidateProfile, file: UploadFile, document_type: DocumentType,
                 application_id: uuid.UUID | None = None) -> CandidateDocument:
    """Check the file, put it in storage, save its row. If the row cannot be saved,
    the stored file is removed again, so no orphan file is left behind."""
    name = Path(file.filename or "document").name[-255:]
    extension = Path(name).suffix.lower()
    content = file.file.read(settings.MAX_UPLOAD_BYTES + 1)
    if len(content) > settings.MAX_UPLOAD_BYTES:
        raise Unprocessable(f"File too large (max {settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB)")
    if not content:
        raise Unprocessable("The file is empty")
    if extension not in FILE_TYPES or not content.startswith(FILE_TYPES[extension][0]):
        raise Unprocessable("Only PDF or DOCX files are accepted")
    if document_type == DocumentType.CV and extension != ".pdf":
        raise Unprocessable("A CV must be a PDF (the AI screening reads PDF CVs only)")
    key = f"candidates/{candidate.id}/{uuid.uuid4().hex}{extension}"
    mime = FILE_TYPES[extension][1]
    object_storage.put(key, content, mime)
    document = CandidateDocument(
        candidate_id=candidate.id, document_type=document_type, application_id=application_id,
        original_filename=name, storage_key=key, mime_type=mime, size_bytes=len(content),
        checksum_sha256=hashlib.sha256(content).hexdigest(),
    )
    session.add(document)
    try:
        session.commit()
    except Exception:
        session.rollback()
        object_storage.delete(key)
        raise
    session.refresh(document)
    return document


def download(document: CandidateDocument) -> StreamingResponse:
    stream = object_storage.open_stream(document.storage_key)
    if stream is None:
        raise NotFound("File missing in storage")
    safe_name = quote(document.original_filename)
    return StreamingResponse(stream, media_type=document.mime_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{safe_name}",
        "Content-Length": str(document.size_bytes),
        "X-Content-Type-Options": "nosniff",
    })
