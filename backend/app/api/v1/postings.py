"""Job postings and versions (spec step 3). Business rules live in
app/services/postings.py; this module only maps HTTP to service calls."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

from app.core.dependencies import CurrentUser, SessionDep, require_permission
from app.integrations.ai_client import AIClient, get_ai_client
from app.integrations.ai_schemas import CatalogChannel
from app.services import ai_jobs
from app.services.ai_jobs import JobRunnerDep
from app.models.enums import JobPostingStatus, ReviewDecision
from app.models.job import ChannelPlan, JobPosting, JobPostingVersion
from app.models.user import Permission, User
from app.schemas.posting import (
    ChannelPlanCreate,
    ChannelPlanRead,
    ChannelPlanUpdate,
    DecisionCreate,
    ChannelPublicationCreate,
    DraftCreate,
    HRRefusalCreate,
    PublishCreate,
    SubmitCreate,
    ManualEditCreate,
    PostingCreate,
    PostingDetail,
    PostingListItem,
    RegenerateCreate,
    VersionRead,
    VersionSummary,
)
from app.services import channel_plans as channels_service
from app.services import posting_workflow as workflow
from app.services import postings as service

router = APIRouter(prefix="/postings", tags=["postings"])

RecruiterUser = Annotated[User, Depends(require_permission(Permission.JOB_POSTING_MANAGE))]


def _staff_reader(user: CurrentUser) -> User:
    if not service.can_view_all(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not enough permissions")
    return user


StaffReader = Annotated[User, Depends(_staff_reader)]


def _hr_director(user: CurrentUser) -> User:
    # Approving a posting = validating the job description AND the sourcing (channel) strategy.
    if not (user.can(Permission.JOB_DESCRIPTION_VALIDATE) and user.can(Permission.SOURCING_STRATEGY_APPROVE)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the HR Director can decide postings")
    return user


HRDirectorUser = Annotated[User, Depends(_hr_director)]
AIDep = Annotated[AIClient, Depends(get_ai_client)]

AI_ERRORS = {
    502: {"description": "The AI service failed or answered something invalid; nothing was saved"},
    503: {"description": "The AI service is unreachable or not configured; nothing was saved"},
    504: {"description": "The AI service did not answer in time; nothing was saved"},
}
STATE_ERRORS = {
    404: {"description": "Posting or version not found"},
    409: {"description": "Not possible in the posting's current status"},
    422: {"description": "Invalid input, or the request has no structured job_request"},
}


def _detail(session: SessionDep, posting: JobPosting) -> PostingDetail:
    detail = PostingDetail.model_validate(posting)
    if posting.current_version_id is not None:
        detail.current_version = VersionRead.model_validate(session.get(JobPostingVersion, posting.current_version_id))
    if posting.channel_plan_id is not None:
        detail.channel_plan = ChannelPlanRead.model_validate(session.get(ChannelPlan, posting.channel_plan_id))
    return detail


# --------------------------------------------------------------------------- #
# Postings
# --------------------------------------------------------------------------- #
@router.post("", response_model=PostingDetail, status_code=status.HTTP_201_CREATED, responses=STATE_ERRORS)
def create_posting(payload: PostingCreate, session: SessionDep, user: RecruiterUser) -> PostingDetail:
    """Start a posting for an APPROVED recruitment request (no AI call)."""
    posting = service.create_posting(session, user, payload.recruitment_request_id, payload.required_document_types)
    return _detail(session, posting)


@router.get("", response_model=list[PostingListItem])
def list_postings(
    session: SessionDep,
    user: CurrentUser,
    status_filter: Annotated[JobPostingStatus | None, Query(alias="status")] = None,
    recruitment_request_id: UUID | None = None,
) -> list[PostingListItem]:
    """Recruiters and the HR Director see every posting; a manager sees those of their own requests."""
    rows = service.list_postings(session, user, status_filter, recruitment_request_id)
    items = []
    for posting, title in rows:
        item = PostingListItem.model_validate(posting)
        item.current_title = title
        items.append(item)
    return items


@router.get("/channel-catalog", response_model=list[CatalogChannel], responses=AI_ERRORS)
def channel_catalog(user: StaffReader, ai: AIDep):
    """Channels the AI service can recommend (read from the AI service, no LLM cost)."""
    return channels_service.catalog(ai)


@router.get("/{posting_id}", response_model=PostingDetail, responses=STATE_ERRORS)
def read_posting(posting_id: UUID, session: SessionDep, user: CurrentUser) -> PostingDetail:
    return _detail(session, service.get_posting(session, posting_id, user))


# --------------------------------------------------------------------------- #
# Versions
# --------------------------------------------------------------------------- #
@router.post(
    "/{posting_id}/draft", response_model=VersionRead, status_code=status.HTTP_201_CREATED,
    responses={**STATE_ERRORS, **AI_ERRORS},
)
def generate_draft(posting_id: UUID, payload: DraftCreate, session: SessionDep, user: RecruiterUser, ai: AIDep):
    """First draft written by the AI service from the approved request and the terms. Saved as version 1."""
    return service.generate_draft(session, ai, user, posting_id, payload.terms)


@router.post(
    "/{posting_id}/regenerate", response_model=VersionRead, status_code=status.HTTP_201_CREATED,
    responses={**STATE_ERRORS, **AI_ERRORS},
)
def regenerate(posting_id: UUID, payload: RegenerateCreate, session: SessionDep, user: RecruiterUser, ai: AIDep):
    """The AI service revises a version (the current one by default) following the instruction. Saved as a new version."""
    return service.regenerate(session, ai, user, posting_id, payload.instruction, payload.base_version_id, payload.terms)


@router.post(
    "/{posting_id}/versions", response_model=VersionRead, status_code=status.HTTP_201_CREATED,
    responses={**STATE_ERRORS, **AI_ERRORS},
)
def manual_edit(posting_id: UUID, payload: ManualEditCreate, session: SessionDep, user: RecruiterUser, ai: AIDep):
    """Save content edited by the recruiter as a new version. The AI service only re-checks
    what is missing (no text is generated)."""
    return service.manual_edit(session, ai, user, posting_id, payload.content, payload.base_version_id)


@router.get("/{posting_id}/versions", response_model=list[VersionSummary], responses=STATE_ERRORS)
def list_versions(posting_id: UUID, session: SessionDep, user: CurrentUser):
    """Full history, newest first (without the content; read one version for it)."""
    return service.list_versions(session, service.get_posting(session, posting_id, user))


@router.get("/{posting_id}/versions/{version_id}", response_model=VersionRead, responses=STATE_ERRORS)
def read_version(posting_id: UUID, version_id: UUID, session: SessionDep, user: CurrentUser):
    return service.get_version(session, service.get_posting(session, posting_id, user), version_id)


# --------------------------------------------------------------------------- #
# Recruiter decision on a version
# --------------------------------------------------------------------------- #
@router.post("/{posting_id}/versions/{version_id}/approve", response_model=VersionRead, responses=STATE_ERRORS)
def approve_version(posting_id: UUID, version_id: UUID, payload: DecisionCreate, session: SessionDep, user: RecruiterUser,
                    background: BackgroundTasks, runner: JobRunnerDep):
    """Approve the current version. Refused (409) if the AI service said it is not ready.
    The AI channel plan for it is then prepared in the background (Q6)."""
    version = channels_service.decide_version(session, user, posting_id, version_id, ReviewDecision.APPROVED,
                                              payload.comment)
    background.add_task(ai_jobs.channel_plan_after_version_approval, runner, posting_id, version_id, user.id)
    return version


@router.post("/{posting_id}/versions/{version_id}/refuse", response_model=VersionRead, responses=STATE_ERRORS)
def refuse_version(posting_id: UUID, version_id: UUID, payload: DecisionCreate, session: SessionDep, user: RecruiterUser):
    return channels_service.decide_version(session, user, posting_id, version_id, ReviewDecision.REFUSED, payload.comment)


# --------------------------------------------------------------------------- #
# Channel plans
# --------------------------------------------------------------------------- #
@router.post(
    "/{posting_id}/versions/{version_id}/channel-plans", response_model=ChannelPlanRead,
    status_code=status.HTTP_201_CREATED, responses={**STATE_ERRORS, **AI_ERRORS},
)
def generate_channel_plan(
    posting_id: UUID, version_id: UUID, payload: ChannelPlanCreate, session: SessionDep, user: RecruiterUser, ai: AIDep,
):
    """The AI service ranks the channels and writes captions for an APPROVED current version.
    Call again for another plan: every plan is kept."""
    return channels_service.generate_plan(session, ai, user, posting_id, version_id, payload.channels)


@router.get(
    "/{posting_id}/versions/{version_id}/channel-plans", response_model=list[ChannelPlanRead], responses=STATE_ERRORS,
)
def list_channel_plans(posting_id: UUID, version_id: UUID, session: SessionDep, user: CurrentUser):
    """Every plan of a version, newest first."""
    return channels_service.list_plans(session, service.get_posting(session, posting_id, user), version_id)


@router.get("/{posting_id}/channel-plans/{plan_id}", response_model=ChannelPlanRead, responses=STATE_ERRORS)
def read_channel_plan(posting_id: UUID, plan_id: UUID, session: SessionDep, user: CurrentUser):
    return channels_service.get_plan(session, service.get_posting(session, posting_id, user), plan_id)


@router.patch("/{posting_id}/channel-plans/{plan_id}", response_model=ChannelPlanRead, responses=STATE_ERRORS)
def update_channel_plan(
    posting_id: UUID, plan_id: UUID, payload: ChannelPlanUpdate, session: SessionDep, user: RecruiterUser,
):
    """Select / deselect channels and edit final captions. The AI captions stay as they were."""
    return channels_service.update_plan(session, user, posting_id, plan_id, payload.channels)



@router.post("/{posting_id}/channel-plans/{plan_id}/approve", response_model=ChannelPlanRead, responses=STATE_ERRORS)
def approve_channel_plan(posting_id: UUID, plan_id: UUID, payload: DecisionCreate, session: SessionDep, user: RecruiterUser):
    """Approve a plan: at least one selected channel, each with a final caption. Selections are then frozen."""
    return channels_service.decide_plan(session, user, posting_id, plan_id, ReviewDecision.APPROVED, payload.comment)


@router.post("/{posting_id}/channel-plans/{plan_id}/refuse", response_model=ChannelPlanRead, responses=STATE_ERRORS)
def refuse_channel_plan(posting_id: UUID, plan_id: UUID, payload: DecisionCreate, session: SessionDep, user: RecruiterUser):
    return channels_service.decide_plan(session, user, posting_id, plan_id, ReviewDecision.REFUSED, payload.comment)


# --------------------------------------------------------------------------- #
# Submission to the HR Director
# --------------------------------------------------------------------------- #
@router.post("/{posting_id}/submit", response_model=PostingDetail, responses=STATE_ERRORS)
def submit_to_hr(posting_id: UUID, payload: SubmitCreate, session: SessionDep, user: RecruiterUser) -> PostingDetail:
    """Send the approved current version and an approved channel plan to the HR Director
    (also after an HR refusal). Notifies the HR Directors. Nothing can change while HR reviews."""
    posting = workflow.submit_to_hr(session, user, posting_id, payload.channel_plan_id)
    return _detail(session, posting)



# --------------------------------------------------------------------------- #
# HR Director decision
# --------------------------------------------------------------------------- #
@router.post("/{posting_id}/hr-approve", response_model=PostingDetail, responses=STATE_ERRORS)
def hr_approve(posting_id: UUID, payload: DecisionCreate, session: SessionDep, user: HRDirectorUser) -> PostingDetail:
    """Approve the submitted version and channel plan. The recruiter is notified and can publish."""
    return _detail(session, workflow.hr_decide(session, user, posting_id, True, payload.comment))


@router.post("/{posting_id}/hr-refuse", response_model=PostingDetail, responses=STATE_ERRORS)
def hr_refuse(posting_id: UUID, payload: HRRefusalCreate, session: SessionDep, user: HRDirectorUser) -> PostingDetail:
    """Send the posting back to the recruiter with a comment (required)."""
    return _detail(session, workflow.hr_decide(session, user, posting_id, False, payload.comment))


# --------------------------------------------------------------------------- #
# Publication and end of life
# --------------------------------------------------------------------------- #
@router.post("/{posting_id}/publish", response_model=PostingDetail, responses=STATE_ERRORS)
def publish(posting_id: UUID, payload: PublishCreate, session: SessionDep, user: RecruiterUser) -> PostingDetail:
    """Publish an HR-approved posting on DOXA; candidates can apply until the deadline.
    (External channels are not posted to automatically: record them with /publications.)"""
    return _detail(session, workflow.publish(session, user, posting_id, payload.application_deadline))


@router.post("/{posting_id}/publications", response_model=ChannelPlanRead, responses=STATE_ERRORS)
def record_publication(
    posting_id: UUID, payload: ChannelPublicationCreate, session: SessionDep, user: RecruiterUser,
):
    """Record where a selected channel's caption was posted (date and link)."""
    return workflow.record_channel_publication(
        session, user, posting_id, payload.channel_id, payload.external_url, payload.published_at,
    )


@router.post("/{posting_id}/close", response_model=PostingDetail, responses=STATE_ERRORS)
def close(posting_id: UUID, session: SessionDep, user: RecruiterUser) -> PostingDetail:
    """Stop accepting applications for a published posting."""
    return _detail(session, workflow.close(session, user, posting_id))


@router.post("/{posting_id}/cancel", response_model=PostingDetail, responses=STATE_ERRORS)
def cancel(posting_id: UUID, session: SessionDep, user: RecruiterUser) -> PostingDetail:
    """Abandon a posting that was never published; the request can then get a new posting."""
    return _detail(session, workflow.cancel(session, user, posting_id))
