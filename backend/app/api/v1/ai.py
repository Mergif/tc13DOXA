"""AI screening of a posting's applicants, and free search over applicants' CVs (RAG).

The AI only suggests. The recruiter's decision is still a screening review
(POST /applications/{id}/reviews) and the status changes there.

Who may do what (decision Q15):
    run AI screening          recruiter
    read AI screening         recruiter, HR director, the manager who owns the request
    search CVs                recruiter + HR director (all applicants), manager (applicants of own requests)
    candidates                never
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, status
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import select

from app.core.dependencies import CurrentUser, SessionDep, require_permission
from app.integrations.ai_client import AIClient, get_ai_client
from app.models import Application, CandidateProfile, JobPosting, RecruitmentRequest, User
from app.models.enums import ApplicationStatus
from app.models.user import Permission, UserRole
from app.services import ai_jobs
from app.services.ai_jobs import JobRunnerDep
from app.services.errors import Forbidden, NotFound, Unprocessable

router = APIRouter(tags=["ai"])

RecruiterUser = Annotated[User, Depends(require_permission(Permission.JOB_POSTING_MANAGE))]
AIDep = Annotated[AIClient, Depends(get_ai_client)]
STAFF_ALL = (UserRole.RECRUITER, UserRole.HR_DIRECTOR)


class ScreeningRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    top_n: int = Field(default=30, ge=0, le=100, description="How many the AI reads in detail (0 = ranking only)")


class ScreeningStarted(BaseModel):
    posting_id: UUID
    applications: int
    message: str


class ApplicantScreening(BaseModel):
    application_id: UUID
    candidate_id: UUID
    candidate_name: str
    status: ApplicationStatus
    cv: dict[str, Any] | None
    screening: dict[str, Any] | None


class SearchQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=3, max_length=500, examples=["Who has built Power BI dashboards in a bank?"])
    posting_id: UUID | None = Field(default=None, description="Only this posting's applicants")
    language: str | None = Field(default=None, pattern="^(fr|en)$")


class SearchHitRead(BaseModel):
    application_id: UUID
    candidate_id: UUID
    candidate_name: str
    posting_id: UUID
    match: str
    why: str
    evidence: list[dict[str, Any]]
    score: float


class SearchResult(BaseModel):
    answer: str
    hits: list[SearchHitRead]
    searched_cvs: int
    warnings: list[str]


def _posting_for_reader(session, user: User, posting_id: UUID) -> JobPosting:
    posting = session.get(JobPosting, posting_id)
    if posting is None:
        raise NotFound("Job posting not found")
    if user.role in STAFF_ALL:
        return posting
    if user.role == UserRole.MANAGER:
        request = session.get(RecruitmentRequest, posting.recruitment_request_id)
        if request.requested_by == user.id:
            return posting
    raise Forbidden("Not enough permissions")


@router.post("/postings/{posting_id}/ai-screening", response_model=ScreeningStarted,
             status_code=status.HTTP_202_ACCEPTED)
def run_screening(posting_id: UUID, payload: ScreeningRun, session: SessionDep, user: RecruiterUser,
                  background: BackgroundTasks, runner: JobRunnerDep):
    """Start the AI screening in the background (CVs not indexed yet are indexed first).
    A notification says when the suggestions are ready."""
    posting = session.get(JobPosting, posting_id)
    if posting is None:
        raise NotFound("Job posting not found")
    ai_jobs.screening_inputs(session, posting)  # 422 now rather than in a notification
    count = len(session.exec(select(Application.id).where(
        Application.job_posting_id == posting_id, Application.status.in_(ai_jobs.SCREENABLE))).all())
    if count == 0:
        raise Unprocessable("This posting has no applicant to screen")
    background.add_task(ai_jobs.screen_posting, runner, posting_id, user.id, payload.top_n)
    return ScreeningStarted(posting_id=posting_id, applications=count,
                            message="AI screening started; you will be notified when it is ready")


@router.get("/postings/{posting_id}/ai-screening", response_model=list[ApplicantScreening])
def read_screening(posting_id: UUID, session: SessionDep, user: CurrentUser):
    """Every applicant of the posting with the AI's last suggestion, best ranked first."""
    _posting_for_reader(session, user, posting_id)
    rows = session.exec(
        select(Application, CandidateProfile, User)
        .join(CandidateProfile, CandidateProfile.id == Application.candidate_id)
        .join(User, User.id == CandidateProfile.user_id)
        .where(Application.job_posting_id == posting_id)
    ).all()
    out = [ApplicantScreening(
        application_id=a.id, candidate_id=c.id, candidate_name=u.full_name, status=a.status,
        cv=(a.ai_screening or {}).get("cv"), screening=(a.ai_screening or {}).get("screening"),
    ) for a, c, u in rows]
    return sorted(out, key=lambda r: (r.screening is None, (r.screening or {}).get("rank", 10**6)))


@router.post("/search/cvs", response_model=SearchResult)
def search_cvs(payload: SearchQuery, session: SessionDep, user: CurrentUser, ai: AIDep):
    """Natural-language question over the CVs this user may see (indexed CVs of applicants only)."""
    query = (select(Application, CandidateProfile, User)
             .join(CandidateProfile, CandidateProfile.id == Application.candidate_id)
             .join(User, User.id == CandidateProfile.user_id))
    if user.role == UserRole.MANAGER:
        query = query.join(JobPosting, JobPosting.id == Application.job_posting_id).join(
            RecruitmentRequest, RecruitmentRequest.id == JobPosting.recruitment_request_id
        ).where(RecruitmentRequest.requested_by == user.id)
    elif user.role not in STAFF_ALL:
        raise Forbidden("Not enough permissions")
    if payload.posting_id is not None:
        _posting_for_reader(session, user, payload.posting_id)
        query = query.where(Application.job_posting_id == payload.posting_id)

    by_cv: dict[str, tuple[Application, CandidateProfile, User]] = {}
    for application, candidate, owner in session.exec(query.order_by(Application.submitted_at.desc())).all():
        cv = (application.ai_screening or {}).get("cv") or {}
        if cv.get("status") == "indexed":
            by_cv.setdefault(cv["document_id"], (application, candidate, owner))  # latest application per CV
    if not by_cv:
        return SearchResult(answer="", hits=[], searched_cvs=0, warnings=["No indexed CV to search yet"])
    session.rollback()  # release the connection during the AI call

    result = ai.search(payload.question, list(by_cv), payload.language)

    hits = []
    for hit in result.hits:
        if hit.cv_id not in by_cv:  # never show a CV this user was not allowed to search
            continue
        application, candidate, owner = by_cv[hit.cv_id]
        hits.append(SearchHitRead(
            application_id=application.id, candidate_id=candidate.id, candidate_name=owner.full_name,
            posting_id=application.job_posting_id, match=hit.match, why=hit.why,
            evidence=[e.model_dump() for e in hit.evidence], score=hit.score,
        ))
    # The AI only knows CVs by id: show the recruiter names instead.
    answer = result.answer
    for cv_id, (_, _, owner) in by_cv.items():
        answer = answer.replace(cv_id, owner.full_name)
    return SearchResult(answer=answer, hits=hits, searched_cvs=len(by_cv), warnings=result.warnings)
