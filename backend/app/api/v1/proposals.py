"""AI interview proposals (step 7) and operational evaluators' profiles.

    read proposals (re-checked; regenerated when < 2 still valid)   internal evaluator, recruiter, HR director
    regenerate proposals                                             same
    confirm one proposal (creates or moves the interview)            same
    read / write an evaluator's profile (skills, unavailability)    same, or the evaluator for themself

The AI only suggests; confirming goes through the same checks and locks as POST /interviews.
"""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlmodel import select
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from app.api.v1.interviews import _read, move_interview, schedule_interview
from app.core.dependencies import CurrentUser, SessionDep, require_permission
from app.integrations.ai_client import AIClient, AIServiceError, get_ai_client
from app.integrations.ai_schemas import AssessorProfile, AssessorProfileIn
from app.models import Application
from app.models.enums import InterviewMode, InterviewType
from app.models.user import Permission, User, UserRole
from app.schemas.interview import InterviewCreate, InterviewRead, RescheduleCreate
from app.services import assessor_proposals as proposals
from app.services.applications import get_visible
from app.services.errors import Conflict, Forbidden, NotFound, Unprocessable

router = APIRouter(tags=["interview proposals"])

Scheduler = Annotated[User, Depends(require_permission(Permission.INTERVIEW_SCHEDULE))]
AI = Annotated[AIClient, Depends(get_ai_client)]


class ProposalsRead(BaseModel):
    application_id: UUID
    status: str | None = None              # ready / empty / failed / used / None (never generated)
    generated_at: datetime | None = None
    interview_type: str | None = None
    reschedule_of: UUID | None = None
    options: list[dict[str, Any]] = []
    ranking: list[dict[str, Any]] = []
    uncovered: list[str] = []
    warnings: list[str] = []
    error: str | None = None
    regenerated: bool = False              # True when this read had to ask the AI for new options


class ProposalsGenerate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    interview_type: InterviewType = InterviewType.INTERVIEW
    reschedule_of: UUID | None = None      # an interview to move: same evaluators, new slots


class ProposalConfirm(BaseModel):
    """What the AI does not decide: how the interview takes place."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    interview_mode: InterviewMode = InterviewMode.VIDEO
    location: str | None = Field(default=None, max_length=255)
    meeting_link: str | None = Field(default=None, max_length=500)
    skills_to_assess: list[str] | None = Field(default=None, max_length=30)
    candidate_instructions: str | None = Field(default=None, max_length=4000)
    comment: str | None = Field(default=None, max_length=1000)   # reschedule only


def _out(application: Application, data: dict | None, regenerated: bool = False) -> ProposalsRead:
    data = data or {}
    return ProposalsRead(application_id=application.id, regenerated=regenerated,
                         **{k: data.get(k) for k in ("status", "generated_at", "interview_type", "reschedule_of",
                                                     "error")},
                         **{k: data.get(k) or [] for k in ("options", "ranking", "uncovered", "warnings")})


@router.get("/applications/{application_id}/interview-proposals", response_model=ProposalsRead)
def read_proposals(application_id: UUID, session: SessionDep, user: Scheduler, ai: AI):
    """The stored options, each re-checked against the calendar as it is now. When fewer than 2 are still
    valid (and the application still needs an interview), new options are asked for."""
    application = get_visible(session, user, application_id)
    data = proposals.recheck(session, application, ai)
    status = (data or {}).get("status")
    if (status in ("ready", "empty") and proposals.valid_count(data) < proposals.MIN_VALID
            and application.status in proposals.PROPOSABLE):
        try:
            reschedule_of = UUID(data["reschedule_of"]) if data.get("reschedule_of") else None
            fresh = proposals.generate(session, ai, application_id, user.id,
                                       InterviewType(data.get("interview_type") or "interview"), reschedule_of)
            session.commit()
            return _out(session.get(Application, application_id), fresh, regenerated=True)
        except (AIServiceError, Conflict) as exc:  # keep what we have; say why it was not refreshed
            session.rollback()
            data = {**(data or {}), "error": f"Could not refresh the proposals: {exc.detail}"}
    return _out(application, data)


@router.post("/applications/{application_id}/interview-proposals", response_model=ProposalsRead)
def generate_proposals(application_id: UUID, payload: ProposalsGenerate, session: SessionDep, user: Scheduler,
                       ai: AI):
    """Ask the AI for new options now (pure code on the AI side: a few seconds, no tokens)."""
    get_visible(session, user, application_id)
    data = proposals.generate(session, ai, application_id, user.id, payload.interview_type, payload.reschedule_of)
    session.commit()
    return _out(session.get(Application, application_id), data)


@router.post("/applications/{application_id}/interview-proposals/{rank}/confirm", response_model=InterviewRead)
def confirm_proposal(application_id: UUID, rank: int, payload: ProposalConfirm, session: SessionDep,
                     user: Scheduler, ai: AI):
    """Book option `rank`: the slot is checked again under lock (409 if it was taken meanwhile).
    Locks: interview (reschedule) then application, the same order as cancelling an interview."""
    application = get_visible(session, user, application_id)
    data = application.interview_proposals or {}
    if data.get("status") == "used":
        raise Conflict("These proposals were already used; generate new ones")
    option = next((o for o in data.get("options", []) if o.get("rank") == rank), None)
    if option is None:
        raise NotFound("No such proposal")
    starts_at, ends_at = datetime.fromisoformat(option["starts_at"]), datetime.fromisoformat(option["ends_at"])
    if data.get("reschedule_of"):
        interview = move_interview(session, UUID(data["reschedule_of"]),
                                   RescheduleCreate(starts_at=starts_at, ends_at=ends_at, comment=payload.comment), ai, user)
    else:
        try:
            create = InterviewCreate(
                application_id=application_id, interview_type=InterviewType(data.get("interview_type") or "interview"),
                interview_mode=payload.interview_mode, starts_at=starts_at, ends_at=ends_at,
                evaluator_ids=[UUID(i) for i in option["evaluator_ids"]], location=payload.location,
                meeting_link=payload.meeting_link, skills_to_assess=payload.skills_to_assess,
                candidate_instructions=payload.candidate_instructions)
        except ValidationError as exc:
            raise Unprocessable(exc.errors()[0]["msg"].removeprefix("Value error, ")) from None
        interview = schedule_interview(session, user, create, ai)
    application = session.exec(select(Application).where(Application.id == application_id).with_for_update()
                               .execution_options(populate_existing=True)).one()
    if (application.interview_proposals or {}).get("status") == "used":  # confirmed twice at the same moment
        raise Conflict("These proposals were already used; generate new ones")
    proposals.mark_used(session, application, rank, interview.id, user.id)
    session.commit()
    session.refresh(interview)
    return _read(session, interview, user)


# --------------------------------------------------------------------------- #
# Evaluator profiles (kept by the AI service)
# --------------------------------------------------------------------------- #
def _profile_target(session, user: User, evaluator_id: UUID) -> User:
    if not (user.can(Permission.INTERVIEW_SCHEDULE) or user.id == evaluator_id):
        raise Forbidden("Not enough permissions")
    target = session.get(User, evaluator_id)
    if target is None or target.role != UserRole.OPERATIONAL_EVALUATOR:
        raise NotFound("Operational evaluator not found")
    return target


@router.get("/evaluators/{evaluator_id}/profile", response_model=AssessorProfile)
def read_profile(evaluator_id: UUID, session: SessionDep, user: CurrentUser, ai: AI):
    _profile_target(session, user, evaluator_id)
    return ai.get_assessor_profile(str(evaluator_id)) or AssessorProfile(assessor_id=str(evaluator_id))


@router.put("/evaluators/{evaluator_id}/profile", response_model=AssessorProfile)
def write_profile(evaluator_id: UUID, payload: AssessorProfileIn, session: SessionDep, user: CurrentUser, ai: AI):
    """Skills, languages, a short description and unavailable periods (leave, training...)."""
    _profile_target(session, user, evaluator_id)
    return ai.put_assessor_profile(str(evaluator_id), payload, updated_by=str(user.id))
