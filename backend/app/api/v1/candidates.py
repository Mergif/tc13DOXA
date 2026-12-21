from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlmodel import Session, select

from app.core.config import settings
from app.core.dependencies import SessionDep, require_permission, require_roles
from app.models.application import Application
from app.models.candidate_document import CandidateDocument
from app.models.condidate import Candidate
from app.models.user import Permission, User, UserRole
from app.schemas.candidate import (
    CandidateCreate, CandidateRead, CandidateUpdate, DocumentRead, DocumentType,
)

router = APIRouter(prefix="/candidates", tags=["candidates"])

CandidateUser = Annotated[User, Depends(require_roles(UserRole.CANDIDATE))]
Viewer = Annotated[User, Depends(require_permission(Permission.APPLICATION_VIEW_ALL))]

MAX_SIZE = 5 * 1024 * 1024  # 5 Mo
SIGNATURES = {".pdf": b"%PDF-", ".docx": b"PK\x03\x04"}


def get_profile(session: Session, user_id: UUID) -> Candidate:
    candidate = session.exec(select(Candidate).where(Candidate.user_id == user_id)).first()
    if candidate is None:
        raise HTTPException(404, "Candidate profile not found")
    return candidate


def get_document(session: Session, candidate_id: UUID, document_id: UUID) -> CandidateDocument:
    document = session.get(CandidateDocument, document_id)
    if document is None or document.candidate_id != candidate_id:
        raise HTTPException(404, "Document not found")
    return document


def file_response(document: CandidateDocument) -> FileResponse:
    path = settings.UPLOAD_DIR / document.storage_key
    if not path.is_file():
        raise HTTPException(404, "File missing on server")
    return FileResponse(path, filename=document.document_name)


@router.post("/me", response_model=CandidateRead, status_code=status.HTTP_201_CREATED)
def create_profile(data: CandidateCreate, session: SessionDep, user: CandidateUser):
    if session.exec(select(Candidate).where(Candidate.user_id == user.id)).first():
        raise HTTPException(409, "Candidate profile already exists")
    candidate = Candidate(user_id=user.id, **data.model_dump(exclude_unset=True))
    session.add(candidate)
    session.commit()
    session.refresh(candidate)
    return candidate


@router.get("/me", response_model=CandidateRead)
def read_profile(session: SessionDep, user: CandidateUser):
    return get_profile(session, user.id)


@router.patch("/me", response_model=CandidateRead)
def update_profile(data: CandidateUpdate, session: SessionDep, user: CandidateUser):
    candidate = get_profile(session, user.id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(candidate, field, value)
    session.add(candidate)
    session.commit()
    session.refresh(candidate)
    return candidate


@router.post("/me/documents", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
def upload_document(
    session: SessionDep,
    user: CandidateUser,
    file: Annotated[UploadFile, File()],
    document_type: Annotated[DocumentType, Form()] = "cv",
):
    candidate = get_profile(session, user.id)
    name = Path(file.filename or "").name[-255:]
    extension = Path(name).suffix.lower()
    content = file.file.read(MAX_SIZE + 1)
    if len(content) > MAX_SIZE:
        raise HTTPException(413, "File too large (max 5 MB)")
    if extension not in SIGNATURES or not content.startswith(SIGNATURES[extension]):
        raise HTTPException(415, "Only PDF or DOCX files are accepted")

    # Le nom envoyé par l'utilisateur n'est jamais utilisé comme chemin.
    key = f"{uuid4().hex}{extension}"
    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    (settings.UPLOAD_DIR / key).write_bytes(content)

    document = CandidateDocument(
        candidate_id=candidate.id, document_name=name, document_type=document_type,
        storage_key=key, size_bytes=len(content),
    )
    session.add(document)
    session.commit()
    session.refresh(document)
    return document


@router.get("/me/documents", response_model=list[DocumentRead])
def list_documents(session: SessionDep, user: CandidateUser):
    candidate = get_profile(session, user.id)
    return session.exec(
        select(CandidateDocument).where(CandidateDocument.candidate_id == candidate.id)
    ).all()


@router.get("/me/documents/{document_id}")
def download_document(document_id: UUID, session: SessionDep, user: CandidateUser):
    candidate = get_profile(session, user.id)
    return file_response(get_document(session, candidate.id, document_id))


@router.delete("/me/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: UUID, session: SessionDep, user: CandidateUser):
    candidate = get_profile(session, user.id)
    document = get_document(session, candidate.id, document_id)
    if document.document_type == "cv":
        cvs = session.exec(select(CandidateDocument).where(
            CandidateDocument.candidate_id == candidate.id,
            CandidateDocument.document_type == "cv",
        )).all()
        applied = session.exec(
            select(Application).where(Application.candidate_id == candidate.id)
        ).first()
        if len(cvs) == 1 and applied:
            raise HTTPException(409, "Upload another CV before deleting your only one")
    path = settings.UPLOAD_DIR / document.storage_key
    session.delete(document)
    session.commit()
    path.unlink(missing_ok=True)


@router.get("/{candidate_id}", response_model=CandidateRead)
def read_candidate(candidate_id: UUID, session: SessionDep, user: Viewer):
    candidate = session.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(404, "Candidate not found")
    return candidate
