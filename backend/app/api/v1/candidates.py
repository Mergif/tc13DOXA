"""Candidate space: profile and documents (spec step 5). Adapted from Khadidja's version."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from fastapi.responses import FileResponse
from sqlmodel import select

from app.core.dependencies import SessionDep, require_permission, require_roles
from app.models import CandidateDocument, CandidateProfile
from app.models.base import utcnow
from app.models.enums import DocumentType
from app.models.user import Permission, User, UserRole
from app.schemas.candidate import CandidateCreate, CandidateRead, CandidateStaffRead, CandidateUpdate, DocumentRead
from app.services.applications import file_path, profile_of, save_upload
from app.services.errors import Conflict, NotFound

router = APIRouter(prefix="/candidates", tags=["candidates"])

CandidateUser = Annotated[User, Depends(require_roles(UserRole.CANDIDATE))]
Viewer = Annotated[User, Depends(require_permission(Permission.APPLICATION_VIEW_ALL))]


def own_document(session, candidate: CandidateProfile, document_id: UUID) -> CandidateDocument:
    document = session.get(CandidateDocument, document_id)
    if document is None or document.candidate_id != candidate.id:
        raise NotFound("Document not found")
    return document


@router.post("/me", response_model=CandidateRead, status_code=status.HTTP_201_CREATED)
def create_profile(data: CandidateCreate, session: SessionDep, user: CandidateUser):
    if session.exec(select(CandidateProfile).where(CandidateProfile.user_id == user.id)).first():
        raise Conflict("Candidate profile already exists")
    values = data.model_dump(exclude_none=True)
    candidate = CandidateProfile(user_id=user.id, **values)
    session.add(candidate)
    session.commit()
    session.refresh(candidate)
    return candidate


@router.get("/me", response_model=CandidateRead)
def read_profile(session: SessionDep, user: CandidateUser):
    return profile_of(session, user)


@router.patch("/me", response_model=CandidateRead)
def update_profile(data: CandidateUpdate, session: SessionDep, user: CandidateUser):
    candidate = profile_of(session, user)
    for field, value in data.model_dump(exclude_unset=True).items():
        if field == "location" and value is None:
            continue  # location is required
        setattr(candidate, field, value if field != "skills" else (value or []))
    candidate.updated_at = utcnow()
    session.add(candidate)
    session.commit()
    session.refresh(candidate)
    return candidate


@router.post("/me/documents", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
def upload_document(
    session: SessionDep,
    user: CandidateUser,
    file: Annotated[UploadFile, File()],
    document_type: Annotated[DocumentType, Form()] = DocumentType.CV,
):
    """Add a document to the candidate's library (a new CV is a new document; old ones are kept)."""
    document = save_upload(profile_of(session, user), file, document_type)
    session.add(document)
    session.commit()
    session.refresh(document)
    return document


@router.get("/me/documents", response_model=list[DocumentRead])
def list_documents(session: SessionDep, user: CandidateUser, include_archived: bool = False):
    candidate = profile_of(session, user)
    query = select(CandidateDocument).where(CandidateDocument.candidate_id == candidate.id)
    if not include_archived:
        query = query.where(CandidateDocument.is_archived.is_(False))
    return session.exec(query.order_by(CandidateDocument.uploaded_at.desc())).all()


@router.get("/me/documents/{document_id}")
def download_document(document_id: UUID, session: SessionDep, user: CandidateUser):
    document = own_document(session, profile_of(session, user), document_id)
    return FileResponse(file_path(document), filename=document.original_filename, media_type=document.mime_type)


@router.delete("/me/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_document(document_id: UUID, session: SessionDep, user: CandidateUser):
    """Hide a document from the library. It is archived, not deleted: an application that
    used it keeps the exact file that was submitted."""
    document = own_document(session, profile_of(session, user), document_id)
    document.is_archived = True
    session.add(document)
    session.commit()


@router.get("/{candidate_id}", response_model=CandidateStaffRead)
def read_candidate(candidate_id: UUID, session: SessionDep, user: Viewer):
    candidate = session.get(CandidateProfile, candidate_id)
    if candidate is None:
        raise NotFound("Candidate not found")
    account = session.get(User, candidate.user_id)
    return CandidateStaffRead(**CandidateRead.model_validate(candidate).model_dump(), first_name=account.first_name,
                              last_name=account.last_name, email=account.email, phone=account.phone)
