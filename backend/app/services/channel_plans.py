"""Recruiter decision on posting versions, and channel plans (spec step 4).

The AI service ranks the catalog channels and writes captions; the backend
stores its answer as-is (ai_caption) and lets the recruiter only choose
channels (selected) and edit a separate final_caption. Every plan is kept:
asking again creates a new plan, it never replaces one.
"""

import logging
import uuid
from collections.abc import Sequence

from sqlmodel import Session, select

from app.integrations.ai_client import AIClient
from app.integrations.ai_schemas import CatalogChannel, ChannelsResponse, PostingContent
from app.models.base import utcnow
from app.models.enums import ReviewDecision
from app.models.job import ChannelPlan, JobPosting, JobPostingVersion
from app.models.user import User
from app.schemas.posting import ChannelChange
from app.services.errors import Conflict, NotFound, Unprocessable
from app.services.postings import (
    _end_read_transaction,
    _prepare,
    _require_editable,
    get_posting,
    get_version,
)

logger = logging.getLogger("doxa.channels")


def _lock_posting(session: Session, posting_id: uuid.UUID) -> JobPosting:
    posting = session.exec(
        select(JobPosting).where(JobPosting.id == posting_id).with_for_update()
        # populate_existing: use the freshly locked row, not a copy loaded earlier in this session
        .execution_options(populate_existing=True)
    ).one_or_none()
    if posting is None:
        raise NotFound("Job posting not found")
    return posting


def _require_current(posting: JobPosting, version: JobPostingVersion) -> None:
    if posting.current_version_id != version.id:
        raise Conflict(f"Version {version.version_no} is not the current version of this posting")


# --------------------------------------------------------------------------- #
# Recruiter decision on a version
# --------------------------------------------------------------------------- #
def decide_version(
    session: Session,
    user: User,
    posting_id: uuid.UUID,
    version_id: uuid.UUID,
    decision: ReviewDecision,
    comment: str | None,
) -> JobPostingVersion:
    """Approve or refuse the current version. Approval needs ready=true (AI completeness)."""
    user_id = user.id
    get_posting(session, posting_id, user)  # 404 / 403
    posting = _lock_posting(session, posting_id)
    _require_editable(posting)
    version = get_version(session, posting, version_id)
    _require_current(posting, version)
    if version.decision != ReviewDecision.PENDING:
        raise Conflict(f"Version {version.version_no} was already {version.decision.value}")
    if decision == ReviewDecision.APPROVED and not version.ready:
        raise Conflict(
            f"Version {version.version_no} is not ready according to the AI service: "
            + "; ".join(version.missing) + ". Fix it with a manual edit or a regeneration."
        )
    version.decision, version.decision_comment = decision, comment
    version.decided_by, version.decided_at = user_id, utcnow()
    session.commit()
    session.refresh(version)
    return version


# --------------------------------------------------------------------------- #
# Channel plans
# --------------------------------------------------------------------------- #
def catalog(ai: AIClient) -> list[CatalogChannel]:
    return ai.channel_catalog()


def _channels_json(response: ChannelsResponse, forced: list[str]) -> list[dict]:
    """The AI answer as stored: AI fields untouched; recommended (or explicitly
    requested) channels start selected, with the AI caption as final caption."""
    return [
        {
            "channel_id": c.channel_id, "name": c.name, "type": c.type, "fit": c.fit, "reason": c.reason,
            "recommended": c.recommended, "ai_caption": c.caption,
            "selected": c.recommended or c.channel_id in forced, "final_caption": c.caption,
            "published_at": None, "external_url": None,
        }
        for c in response.channels
    ]


def generate_plan(
    session: Session,
    ai: AIClient,
    user: User,
    posting_id: uuid.UUID,
    version_id: uuid.UUID,
    channels: list[str],
) -> ChannelPlan:
    """Ask the AI service for a channel plan for an APPROVED current version.
    Calling it again creates another plan; previous plans are kept."""
    user_id = user.id
    posting = get_posting(session, posting_id, user)
    job_request = _prepare(session, posting)
    version = get_version(session, posting, version_id)
    _require_current(posting, version)
    if version.decision != ReviewDecision.APPROVED:
        raise Conflict(f"Approve version {version.version_no} before asking for channels")
    content = PostingContent.model_validate(version.content)
    forced = list(dict.fromkeys(c.strip() for c in channels if c.strip()))
    _end_read_transaction(session)

    response = ai.plan_channels(content, job_request, forced)

    posting = _lock_posting(session, posting_id)
    _require_editable(posting, after_ai=True)
    if posting.current_version_id != version_id:
        raise Conflict("The current version changed while the AI was working. The AI answer was discarded.")
    plan = ChannelPlan(
        posting_version_id=version_id,
        strategy_note=response.strategy_note,
        warnings=response.warnings,
        channels=_channels_json(response, forced),
        tokens=response.tokens,
        created_by=user_id,
    )
    session.add(plan)
    session.commit()
    session.refresh(plan)
    logger.info("Posting %s: channel plan %s saved for version %s", posting_id, plan.id, version_id)
    return plan


def list_plans(session: Session, posting: JobPosting, version_id: uuid.UUID) -> Sequence[ChannelPlan]:
    get_version(session, posting, version_id)
    statement = (
        select(ChannelPlan)
        .where(ChannelPlan.posting_version_id == version_id)
        .order_by(ChannelPlan.created_at.desc(), ChannelPlan.id)
    )
    return session.exec(statement).all()


def get_plan(session: Session, posting: JobPosting, plan_id: uuid.UUID) -> ChannelPlan:
    plan = session.get(ChannelPlan, plan_id)
    if plan is not None:
        version = session.get(JobPostingVersion, plan.posting_version_id)
        if version is not None and version.posting_id == posting.id:
            return plan
    raise NotFound("Channel plan not found for this posting")


def update_plan(
    session: Session,
    user: User,
    posting_id: uuid.UUID,
    plan_id: uuid.UUID,
    changes: list[ChannelChange],
) -> ChannelPlan:
    """Select / deselect channels and edit final captions of a PENDING plan of the current version."""
    get_posting(session, posting_id, user)  # 404 / 403
    posting = _lock_posting(session, posting_id)
    _require_editable(posting)
    plan = get_plan(session, posting, plan_id)
    if plan.decision != ReviewDecision.PENDING:
        raise Conflict(f"This channel plan was already {plan.decision.value}; ask for a new plan to change it")
    if posting.current_version_id != plan.posting_version_id:
        raise Conflict("This channel plan belongs to an older version of the posting")

    channels = [dict(c) for c in plan.channels]
    by_id = {c["channel_id"]: c for c in channels}
    seen: set[str] = set()
    for change in changes:
        if change.channel_id not in by_id:
            raise Unprocessable(f"Unknown channel '{change.channel_id}' in this plan")
        if change.channel_id in seen:
            raise Unprocessable(f"Channel '{change.channel_id}' is listed twice")
        seen.add(change.channel_id)
        entry = by_id[change.channel_id]
        if change.selected is not None:
            entry["selected"] = change.selected
        if "final_caption" in change.model_fields_set:
            entry["final_caption"] = (change.final_caption or "").strip() or None

    plan.channels = channels  # new list: SQLAlchemy sees the JSONB change
    plan.updated_at = utcnow()
    session.commit()
    session.refresh(plan)
    return plan


# --------------------------------------------------------------------------- #
# Recruiter decision on a channel plan
# --------------------------------------------------------------------------- #
def decide_plan(
    session: Session,
    user: User,
    posting_id: uuid.UUID,
    plan_id: uuid.UUID,
    decision: ReviewDecision,
    comment: str | None,
) -> ChannelPlan:
    """Approve or refuse a PENDING plan of the current (approved) version.
    Approval needs at least one selected channel, each with a final caption."""
    user_id = user.id
    get_posting(session, posting_id, user)  # 404 / 403
    posting = _lock_posting(session, posting_id)
    _require_editable(posting)
    plan = get_plan(session, posting, plan_id)
    if plan.decision != ReviewDecision.PENDING:
        raise Conflict(f"This channel plan was already {plan.decision.value}")
    if posting.current_version_id != plan.posting_version_id:
        raise Conflict("This channel plan belongs to an older version of the posting")
    if decision == ReviewDecision.APPROVED:
        selected = [c for c in plan.channels if c.get("selected")]
        if not selected:
            raise Conflict("Select at least one channel before approving the plan")
        no_caption = [c["channel_id"] for c in selected if not (c.get("final_caption") or "").strip()]
        if no_caption:
            raise Conflict(f"Selected channels without a final caption: {', '.join(no_caption)}")
    plan.decision, plan.decision_comment = decision, comment
    plan.decided_by, plan.decided_at = user_id, utcnow()
    plan.updated_at = plan.decided_at
    session.commit()
    session.refresh(plan)
    return plan
