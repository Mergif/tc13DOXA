from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from sqlmodel import select

from app.integrations.ai_client import AIClient, get_ai_client
from app.services import ai_jobs, request_assistant
from app.services.ai_jobs import JobRunnerDep
from app.services.notifications import notify, users_with_role

from app.core.dependencies import CurrentUser, SessionDep, require_permission
from app.models.enums import NotificationType
from app.models.recruitment import RecruitmentRequest, RecruitmentRequestStatus
from app.models.user import Permission, User, UserRole
from app.schemas.recruitment import (
    AssistantMessage,
    AssistantSubmit,
    RecruitmentRequestCreate,
    RecruitmentRequestDecision,
    RecruitmentRequestRead,
)

router = APIRouter(prefix="/recruitment", tags=["recruitment"])

CreatePermissionUser = Annotated[
    User,
    Depends(require_permission(Permission.JOB_REQUEST_CREATE)),
]
DecisionPermissionUser = Annotated[
    User,
    Depends(require_permission(Permission.JOB_REQUEST_DECIDE)),
]


def _get_request_or_404(session: SessionDep, request_id: UUID) -> RecruitmentRequest:
    request = session.get(RecruitmentRequest, request_id)
    if request is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recruitment request not found")
    return request


def _can_view_request(user: User, request: RecruitmentRequest) -> bool:
    if request.status == RecruitmentRequestStatus.DRAFT:  # a draft is private to its author
        return request.requested_by == user.id
    if user.can(Permission.JOB_REQUEST_VIEW_ALL):
        return True
    return user.can(Permission.JOB_REQUEST_VIEW_OWN) and request.requested_by == user.id


def _read(user: User, request: RecruitmentRequest) -> RecruitmentRequestRead:
    """The evaluation conditions are for the evaluators: other staff never see them here."""
    data = RecruitmentRequestRead.model_validate(request)
    if request.requested_by != user.id:
        data.evaluation_conditions = None
    return data


def _require_hr_director(user: User) -> None:
    # The permission dependency is authoritative; this explicit role guard also
    # protects the policy if role permissions are changed unintentionally.
    if user.role != UserRole.HR_DIRECTOR:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only HR Directors can decide requests")


def _decide(
    session: SessionDep,
    request_id: UUID,
    user: User,
    new_status: RecruitmentRequestStatus,
    payload: RecruitmentRequestDecision,
) -> RecruitmentRequest:
    _require_hr_director(user)
    request = _get_request_or_404(session, request_id)

    allowed_transitions = {
        RecruitmentRequestStatus.PENDING: {
            RecruitmentRequestStatus.APPROVED,
            RecruitmentRequestStatus.REJECTED,
            RecruitmentRequestStatus.NEEDS_CLARIFICATION,
        },
        RecruitmentRequestStatus.NEEDS_CLARIFICATION: {
            RecruitmentRequestStatus.APPROVED,
            RecruitmentRequestStatus.REJECTED,
        },
    }
    if new_status not in allowed_transitions.get(request.status, set()):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot change request from {request.status.value} to {new_status.value}",
        )

    if new_status in {RecruitmentRequestStatus.REJECTED, RecruitmentRequestStatus.NEEDS_CLARIFICATION} and not payload.comment:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A comment is required when rejecting or requesting clarification",
        )

    request.status = new_status
    request.hr_comment = payload.comment
    request.reviewed_by = user.id
    request.reviewed_at = datetime.now(timezone.utc)
    request.updated_at = request.reviewed_at
    session.add(request)
    session.commit()
    session.refresh(request)
    return request


@router.post(
    "/requests",
    response_model=RecruitmentRequestRead,
    status_code=status.HTTP_201_CREATED,
    responses={403: {"description": "User lacks request creation permission"}},
)
def create_request(
    payload: RecruitmentRequestCreate,
    session: SessionDep,
    user: CreatePermissionUser,
) -> RecruitmentRequest:
    data = payload.model_dump(exclude={"job_request"})
    if payload.job_request is not None:
        data["job_request"] = payload.job_request.model_dump(mode="json")
    request = RecruitmentRequest(
        **data,
        requested_by=user.id,
        status=RecruitmentRequestStatus.PENDING,
    )
    session.add(request)
    session.flush()  # the notification refers to the request
    notify(session, users_with_role(session, UserRole.HR_DIRECTOR), NotificationType.REQUEST_SUBMITTED,
           "Recruitment request submitted", f"{user.full_name} submitted '{request.title}'.",
           recruitment_request_id=request.id)
    session.commit()
    session.refresh(request)
    return request


@router.get("/requests", response_model=list[RecruitmentRequestRead])
def list_requests(session: SessionDep, user: CurrentUser) -> list[RecruitmentRequestRead]:
    if user.can(Permission.JOB_REQUEST_VIEW_ALL):
        statement = select(RecruitmentRequest).where(
            (RecruitmentRequest.status != RecruitmentRequestStatus.DRAFT) | (RecruitmentRequest.requested_by == user.id)
        )
    elif user.can(Permission.JOB_REQUEST_VIEW_OWN):
        statement = select(RecruitmentRequest).where(RecruitmentRequest.requested_by == user.id)
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not enough permissions")

    return [_read(user, r) for r in session.exec(statement.order_by(RecruitmentRequest.created_at.desc())).all()]


@router.get("/requests/{request_id}", response_model=RecruitmentRequestRead)
def read_request(request_id: UUID, session: SessionDep, user: CurrentUser) -> RecruitmentRequestRead:
    request = _get_request_or_404(session, request_id)
    if not _can_view_request(user, request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not enough permissions")
    return _read(user, request)


@router.post("/requests/{request_id}/approve", response_model=RecruitmentRequestRead)
def approve_request(
    request_id: UUID,
    payload: RecruitmentRequestDecision,
    session: SessionDep,
    user: DecisionPermissionUser,
    background: BackgroundTasks,
    runner: JobRunnerDep,
) -> RecruitmentRequestRead:
    request = _decide(session, request_id, user, RecruitmentRequestStatus.APPROVED, payload)
    # Q4: the posting and its first AI draft are prepared after the answer (HR does not wait).
    background.add_task(ai_jobs.draft_posting_after_approval, runner, request.id, user.id)
    return _read(user, request)


@router.post("/requests/{request_id}/reject", response_model=RecruitmentRequestRead)
def reject_request(
    request_id: UUID,
    payload: RecruitmentRequestDecision,
    session: SessionDep,
    user: DecisionPermissionUser,
) -> RecruitmentRequestRead:
    return _read(user, _decide(session, request_id, user, RecruitmentRequestStatus.REJECTED, payload))


@router.post("/requests/{request_id}/clarification", response_model=RecruitmentRequestRead)
def request_clarification(
    request_id: UUID,
    payload: RecruitmentRequestDecision,
    session: SessionDep,
    user: DecisionPermissionUser,
) -> RecruitmentRequestRead:
    return _read(user, _decide(session, request_id, user, RecruitmentRequestStatus.NEEDS_CLARIFICATION, payload))


# --------------------------------------------------------------------------- #
# Writing a request with the AI request assistant (DRAFT -> submit -> PENDING)
# --------------------------------------------------------------------------- #
AIDep = Annotated[AIClient, Depends(get_ai_client)]


@router.post("/requests/assistant", response_model=RecruitmentRequestRead, status_code=status.HTTP_201_CREATED)
def start_with_assistant(payload: AssistantMessage, session: SessionDep, user: CreatePermissionUser,
                         ai: AIDep) -> RecruitmentRequest:
    """New draft request + the assistant's first answer (``assistant.last_reply``)."""
    return request_assistant.start(session, ai, user, payload.message)


@router.post("/requests/{request_id}/assistant", response_model=RecruitmentRequestRead)
def assistant_turn(request_id: UUID, payload: AssistantMessage, session: SessionDep, user: CreatePermissionUser,
                   ai: AIDep) -> RecruitmentRequest:
    """One more message (a draft, or a request HR returned for clarification)."""
    return request_assistant.turn(session, ai, user, request_id, payload.message)


@router.post("/requests/{request_id}/submit", response_model=RecruitmentRequestRead)
def submit_request(request_id: UUID, payload: AssistantSubmit, session: SessionDep,
                   user: CreatePermissionUser) -> RecruitmentRequest:
    """Send the draft to HR once the assistant says it is complete (also resubmits after clarification)."""
    return request_assistant.submit(session, user, request_id, payload.reason, payload.department,
                                    payload.evaluation_conditions)


@router.delete("/requests/{request_id}", status_code=status.HTTP_204_NO_CONTENT)
def discard_draft(request_id: UUID, session: SessionDep, user: CreatePermissionUser) -> Response:
    request_assistant.discard(session, user, request_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
