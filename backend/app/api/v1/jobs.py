"""Public job board: the postings candidates can apply to (spec step 5).

Only PUBLISHED postings whose deadline is not passed, and only what was
published (the approved text). No internal data: no request, no HR comment,
no channel plan, no AI metadata. No login needed (a job board is public);
applying still needs a candidate account.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel
from sqlmodel import select

from app.core.dependencies import SessionDep
from app.models.base import utcnow
from app.models.enums import JobPostingStatus
from app.models.job import JobPosting, JobPostingVersion
from app.services.errors import NotFound

router = APIRouter(prefix="/jobs", tags=["jobs"])

PUBLIC_CONTENT = ("title", "company", "summary", "responsibilities", "required", "trainable", "bonus",
                  "locations", "terms", "how_to_apply", "full_text")


class JobRead(BaseModel):
    id: UUID
    title: str
    language: str
    application_deadline: datetime
    published_at: datetime | None
    required_document_types: list[str]
    content: dict[str, Any]


def _open():
    return (
        select(JobPosting, JobPostingVersion)
        .join(JobPostingVersion, JobPostingVersion.id == JobPosting.current_version_id)
        .where(JobPosting.status == JobPostingStatus.PUBLISHED, JobPosting.application_deadline > utcnow())
    )


def _read(posting: JobPosting, version: JobPostingVersion) -> JobRead:
    return JobRead(
        id=posting.id, title=version.title, language=version.language,
        application_deadline=posting.application_deadline, published_at=posting.published_at,
        required_document_types=[t.lower() for t in posting.required_document_types],
        content={k: version.content.get(k) for k in PUBLIC_CONTENT if k in version.content},
    )


@router.get("", response_model=list[JobRead])
def list_jobs(session: SessionDep) -> list[JobRead]:
    """Open jobs, closest deadline first."""
    rows = session.exec(_open().order_by(JobPosting.application_deadline)).all()
    return [_read(p, v) for p, v in rows]


@router.get("/{job_id}", response_model=JobRead)
def read_job(job_id: UUID, session: SessionDep) -> JobRead:
    row = session.exec(_open().where(JobPosting.id == job_id)).first()
    if row is None:
        raise NotFound("Job not found or no longer open")
    return _read(*row)
