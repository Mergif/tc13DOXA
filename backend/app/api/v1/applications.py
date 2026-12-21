from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlmodel import Session, select

from app.api.v1.candidates import file_response, get_document, get_profile
from app.core.dependencies import SessionDep, require_permission
from app.models.application import Application, ApplicationStatus, ApplicationStatusHistory
from app.models.candidate_document import CandidateDocument
from app.models.condidate import Candidate
from app.models.job_profile import JobProfile
from app.models.user import Permission, User
from app.schemas.application import (
    ApplicationCreate, ApplicationDetail, ApplicationRead, HistoryRead,
)

router = APIRouter(prefix="/applications", tags=["applications"])

Applicant = Annotated[User, Depends(require_permission(Permission.APPLICATION_SUBMIT))]
Owner = Annotated[User, Depends(require_permission(Permission.APPLICATION_VIEW_OWN))]
Viewer = Annotated[User, Depends(require_permission(Permission.APPLICATION_VIEW_ALL))]


def get_application(session: Session, application_id: UUID) -> Application:
    application = session.get(Application, application_id)
    if application is None:
        raise HTTPException(404, "Application not found")
    return application


@router.post("", response_model=ApplicationRead, status_code=status.HTTP_201_CREATED)
def submit(data: ApplicationCreate, session: SessionDep, user: Applicant):
    candidate = get_profile(session, user.id)
    if session.get(JobProfile, data.job_profile_id) is None:
        raise HTTPException(404, "Job profile not found")
    if not session.exec(select(CandidateDocument).where(
        CandidateDocument.candidate_id == candidate.id,
        CandidateDocument.document_type == "cv",
    )).first():
        raise HTTPException(400, "Upload a CV before applying")
    if session.exec(select(Application).where(
        Application.candidate_id == candidate.id,
        Application.job_profile_id == data.job_profile_id,
    )).first():
        raise HTTPException(409, "You already applied to this job")

    application = Application(candidate_id=candidate.id, job_profile_id=data.job_profile_id)
    session.add(application)
    session.flush()  # la candidature doit exister avant son historique
    session.add(ApplicationStatusHistory(
        application_id=application.id, new_status=application.status, changed_by=user.id,
    ))
    session.commit()
    session.refresh(application)
    return application


@router.get("/me", response_model=list[ApplicationRead])
def my_applications(session: SessionDep, user: Owner):
    candidate = get_profile(session, user.id)
    return session.exec(
        select(Application).where(Application.candidate_id == candidate.id)
        .order_by(Application.created_at.desc())
    ).all()


@router.get("/me/{application_id}", response_model=ApplicationRead)
def my_application(application_id: UUID, session: SessionDep, user: Owner):
    candidate = get_profile(session, user.id)
    application = get_application(session, application_id)
    if application.candidate_id != candidate.id:
        raise HTTPException(404, "Application not found")
    return application


@router.get("", response_model=list[ApplicationRead])
def list_applications(
    session: SessionDep,
    user: Viewer,
    status_filter: Annotated[ApplicationStatus | None, Query(alias="status")] = None,
    job_profile_id: UUID | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    query = select(Application)
    if status_filter:
        query = query.where(Application.status == status_filter)
    if job_profile_id:
        query = query.where(Application.job_profile_id == job_profile_id)
    query = query.order_by(Application.created_at.desc()).offset(offset).limit(limit)
    return session.exec(query).all()


@router.get("/{application_id}", response_model=ApplicationDetail)
def read_application(application_id: UUID, session: SessionDep, user: Viewer):
    application = get_application(session, application_id)
    candidate = session.get(Candidate, application.candidate_id)
    account = session.get(User, candidate.user_id)
    documents = session.exec(
        select(CandidateDocument).where(CandidateDocument.candidate_id == candidate.id)
    ).all()
    return ApplicationDetail(
        **application.model_dump(),
        candidate_name=account.full_name,
        candidate_email=account.email,
        candidate=candidate.model_dump(),
        documents=[d.model_dump() for d in documents],
    )


@router.get("/{application_id}/documents/{document_id}")
def download_cv(application_id: UUID, document_id: UUID, session: SessionDep, user: Viewer):
    application = get_application(session, application_id)
    return file_response(get_document(session, application.candidate_id, document_id))


@router.get("/{application_id}/history", response_model=list[HistoryRead])
def history(application_id: UUID, session: SessionDep, user: Viewer):
    get_application(session, application_id)
    return session.exec(
        select(ApplicationStatusHistory)
        .where(ApplicationStatusHistory.application_id == application_id)
        .order_by(ApplicationStatusHistory.changed_at)
    ).all()
