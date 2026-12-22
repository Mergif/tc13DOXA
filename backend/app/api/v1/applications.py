"""Applications (spec step 5): candidates apply to a PUBLISHED posting; staff follow them.
Adapted from Khadidja's version to job_postings and the 13-table schema."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from app.core.dependencies import CurrentUser, SessionDep, require_permission
from app.models import Application, ApplicationStatusHistory, CandidateDocument, CandidateProfile, JobPosting
from app.models.job import JobPostingVersion
from app.models.base import utcnow
from app.models.enums import ApplicationStatus as S
from app.models.enums import DocumentType, JobPostingStatus, NotificationType as NT
from app.models.user import Permission, User, UserRole
from app.schemas.application import (
    ApplicationCreate,
    ApplicationDetail,
    ApplicationListed,
    ApplicationRead,
    ApplicationStaffListed,
    ApplicationStaffRead,
    HistoryRead,
)
from app.schemas.candidate import CandidateRead, CandidateStaffRead, DocumentRead
from app.services.applications import (
    FINAL,
    application_documents,
    change_status,
    download,
    get_visible,
    missing_documents,
    profile_of,
    store_upload,
    visible_filter,
)
from app.services import ai_jobs
from app.services.ai_jobs import JobRunnerDep
from app.services.errors import Conflict, Forbidden, NotFound, Unprocessable
from app.services.notifications import notify, users_with_role

router = APIRouter(prefix="/applications", tags=["applications"])

Applicant = Annotated[User, Depends(require_permission(Permission.APPLICATION_SUBMIT))]
Owner = Annotated[User, Depends(require_permission(Permission.APPLICATION_VIEW_OWN))]


def _own(session, user: User, application_id: UUID) -> Application:
    candidate = profile_of(session, user)
    application = session.get(Application, application_id)
    if application is None or application.candidate_id != candidate.id:
        raise NotFound("Application not found")
    return application


@router.post("", response_model=ApplicationRead, status_code=status.HTTP_201_CREATED)
def submit(data: ApplicationCreate, session: SessionDep, user: Applicant, background: BackgroundTasks,
           runner: JobRunnerDep):
    candidate = profile_of(session, user)
    posting = session.get(JobPosting, data.job_posting_id)
    if posting is None:
        raise NotFound("Job posting not found")
    if posting.status != JobPostingStatus.PUBLISHED or posting.application_deadline <= utcnow():
        raise Conflict("This job posting is not open for applications")
    if data.cv_document_id is not None:
        cv = session.get(CandidateDocument, data.cv_document_id)
        if cv is None or cv.candidate_id != candidate.id:
            raise NotFound("CV not found")
        if cv.document_type != DocumentType.CV or cv.application_id is not None or cv.is_archived:
            raise Unprocessable("This document cannot be used as the CV of an application")
    else:
        cv = session.exec(select(CandidateDocument).where(
            CandidateDocument.candidate_id == candidate.id, CandidateDocument.document_type == DocumentType.CV,
            CandidateDocument.application_id.is_(None), CandidateDocument.is_archived.is_(False),
        ).order_by(CandidateDocument.uploaded_at.desc())).first()
        if cv is None:
            raise Unprocessable("Upload a CV before applying")
    if session.exec(select(Application.id).where(Application.candidate_id == candidate.id,
                                                 Application.job_posting_id == posting.id)).first():
        raise Conflict("You already applied to this job")

    application = Application(job_posting_id=posting.id, candidate_id=candidate.id, cv_document_id=cv.id)
    session.add(application)
    try:
        session.flush()  # the application must exist before its history
    except IntegrityError:
        session.rollback()
        raise Conflict("You already applied to this job, or the posting just closed") from None
    session.add(ApplicationStatusHistory(application_id=application.id, to_status=S.SUBMITTED, changed_by=user.id))
    notify(session, users_with_role(session, UserRole.RECRUITER), NT.APPLICATION_RECEIVED, "New application",
           f"{user.full_name} applied.", application_id=application.id)
    session.commit()
    session.refresh(application)
    # Q14: the AI service profiles and indexes the CV after the answer (screening and search need it).
    background.add_task(ai_jobs.index_cv_after_apply, runner, application.id)
    return application


def _titles(session, applications) -> dict:
    """posting id -> title of its current version (one query for the whole list)."""
    ids = {a.job_posting_id for a in applications}
    if not ids:
        return {}
    rows = session.exec(select(JobPosting.id, JobPostingVersion.title)
                        .join(JobPostingVersion, JobPostingVersion.id == JobPosting.current_version_id)
                        .where(JobPosting.id.in_(ids))).all()
    return dict(rows)


def _information_request(session, application: Application) -> str | None:
    """The recruiter's latest question, while it is waiting for the candidate."""
    if application.status != S.NEEDS_INFORMATION:
        return None
    return session.exec(select(ApplicationStatusHistory.comment).where(
        ApplicationStatusHistory.application_id == application.id,
        ApplicationStatusHistory.to_status == S.NEEDS_INFORMATION,
    ).order_by(ApplicationStatusHistory.changed_at.desc())).first()


@router.get("/me", response_model=list[ApplicationListed])
def my_applications(session: SessionDep, user: Owner):
    candidate = profile_of(session, user)
    applications = session.exec(select(Application).where(Application.candidate_id == candidate.id)
                                .order_by(Application.submitted_at.desc())).all()
    titles = _titles(session, applications)
    return [ApplicationListed(**ApplicationRead.model_validate(a).model_dump(), job_title=titles.get(a.job_posting_id),
                              information_request=_information_request(session, a)) for a in applications]


@router.get("/me/{application_id}", response_model=ApplicationRead)
def my_application(application_id: UUID, session: SessionDep, user: Owner):
    return _own(session, user, application_id)


@router.post("/me/{application_id}/documents", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
def upload_supporting_document(
    application_id: UUID,
    session: SessionDep,
    user: Owner,
    file: Annotated[UploadFile, File()],
    document_type: Annotated[DocumentType, Form()],
):
    """Cover letter, diploma... requested by the posting, attached to this application."""
    application = _own(session, user, application_id)
    if document_type == DocumentType.CV:
        raise Unprocessable("The CV is chosen when applying; upload other documents here")
    if application.status in FINAL:
        raise Conflict(f"This application is {application.status.value}")
    asked = application.status == S.NEEDS_INFORMATION
    document = store_upload(session, profile_of(session, user), file, document_type, application_id=application.id)
    if asked:
        notify(session, users_with_role(session, UserRole.RECRUITER), NT.APPLICATION_STATUS_CHANGED,
               "Information received", f"{user.full_name} sent {document.original_filename}.",
               application_id=application.id)
        session.commit()
        session.refresh(document)
    return document


@router.post("/me/{application_id}/withdraw", response_model=ApplicationRead)
def withdraw(application_id: UUID, session: SessionDep, user: Owner):
    application = _own(session, user, application_id)
    change_status(session, application, S.WITHDRAWN, user, "Withdrawn by the candidate")
    session.commit()
    session.refresh(application)
    return application


@router.get("", response_model=list[ApplicationStaffListed])
def list_applications(
    session: SessionDep,
    user: CurrentUser,
    status_filter: Annotated[S | None, Query(alias="status")] = None,
    job_posting_id: UUID | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    if user.role == UserRole.CANDIDATE:
        raise Forbidden("Candidates use GET /applications/me")
    query = select(Application)
    where = visible_filter(session, user)
    if where is not None:
        query = query.where(where)
    if status_filter:
        query = query.where(Application.status == status_filter)
    if job_posting_id:
        query = query.where(Application.job_posting_id == job_posting_id)
    applications = session.exec(query.order_by(Application.submitted_at.desc()).offset(offset).limit(limit)).all()
    titles = _titles(session, applications)
    people = dict(session.exec(
        select(CandidateProfile.id, User).join(User, User.id == CandidateProfile.user_id)
        .where(CandidateProfile.id.in_({a.candidate_id for a in applications}))).all())
    return [ApplicationStaffListed(
        **ApplicationStaffRead.model_validate(a).model_dump(), job_title=titles.get(a.job_posting_id),
        candidate_name=people[a.candidate_id].full_name if a.candidate_id in people else None,
        candidate_email=people[a.candidate_id].email if a.candidate_id in people else None,
    ) for a in applications]


@router.get("/{application_id}", response_model=ApplicationDetail)
def read_application(application_id: UUID, session: SessionDep, user: CurrentUser):
    if user.role == UserRole.CANDIDATE:
        raise Forbidden("Candidates use GET /applications/me/{id}")
    application = get_visible(session, user, application_id)
    candidate = session.get(CandidateProfile, application.candidate_id)
    account = session.get(User, candidate.user_id)
    return ApplicationDetail(
        **ApplicationStaffRead.model_validate(application).model_dump(),
        candidate=CandidateStaffRead(**CandidateRead.model_validate(candidate).model_dump(),
                                     first_name=account.first_name, last_name=account.last_name,
                                     email=account.email, phone=account.phone),
        documents=[DocumentRead.model_validate(d) for d in application_documents(session, application)],
        missing_documents=missing_documents(session, application),
    )


@router.get("/{application_id}/documents/{document_id}")
def download_document(application_id: UUID, document_id: UUID, session: SessionDep, user: CurrentUser):
    application = get_visible(session, user, application_id)
    document = next((d for d in application_documents(session, application) if d.id == document_id), None)
    if document is None:
        raise NotFound("Document not found")
    return download(document)


@router.get("/{application_id}/history", response_model=list[HistoryRead])
def history(application_id: UUID, session: SessionDep, user: CurrentUser):
    get_visible(session, user, application_id)
    return session.exec(select(ApplicationStatusHistory)
                        .where(ApplicationStatusHistory.application_id == application_id)
                        .order_by(ApplicationStatusHistory.changed_at)).all()
