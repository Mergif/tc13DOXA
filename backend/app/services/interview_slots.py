"""Can these evaluators and this candidate meet in [start, end)? The single authority for every scheduling
(manual interview, AI proposal confirmed, evaluators added, reschedule).

Rules (settings): no other active interview of an evaluator or of the candidate within
INTERVIEW_BUFFER_MINUTES, at most INTERVIEW_MAX_PER_DAY interviews per evaluator per local day, and no
unavailability declared in the evaluator's profile (kept by the AI service).

The evaluators' and the candidate's rows are locked (SELECT ... FOR UPDATE, in id order) before checking, so
two coordinators confirming at the same moment cannot double-book: the second waits, then sees the first.
"""

import logging
from datetime import datetime, time, timedelta, timezone, tzinfo
from uuid import UUID

from sqlmodel import Session, select

from app.core.config import settings
from app.integrations.ai_client import AIClient, AIServiceError
from app.models import Application, CandidateProfile, Evaluation, Interview, User
from app.models.enums import EvaluationStatus
from app.services.applications import ACTIVE_INTERVIEW
from app.services.errors import Conflict

logger = logging.getLogger("doxa.interview_slots")


def local_zone() -> tzinfo:
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(settings.INTERVIEW_TIMEZONE)
    except Exception:  # no tz database (Windows without tzdata): Algeria is UTC+1 all year
        return timezone(timedelta(hours=1))


def local_when(moment: datetime) -> str:
    """Date and time as people read them in notifications (the database answers in UTC)."""
    return f"{moment.astimezone(local_zone()):%d/%m/%Y %H:%M}"


def local_day_bounds(moment: datetime) -> tuple[datetime, datetime]:
    tz = local_zone()
    day = moment.astimezone(tz).date()
    start = datetime.combine(day, time(0), tzinfo=tz)
    return start, start + timedelta(days=1)


def lock_participants(session: Session, application: Application, evaluator_ids: list[UUID]) -> None:
    """Serialise schedulings touching the same people (released at commit/rollback)."""
    if evaluator_ids:
        session.exec(select(User.id).where(User.id.in_(evaluator_ids)).order_by(User.id).with_for_update()).all()
    session.exec(select(CandidateProfile.id).where(CandidateProfile.id == application.candidate_id)
                 .with_for_update()).all()


def slot_problems(session: Session, application: Application, evaluator_ids: list[UUID], start: datetime,
                  end: datetime, exclude: UUID | None = None, ai: AIClient | None = None,
                  names: dict[UUID, str] | None = None) -> list[str]:
    """Everything that prevents this slot ([] = free). Does not lock: see ensure_slot_is_free."""
    names = names or {}
    buf = timedelta(minutes=settings.INTERVIEW_BUFFER_MINUTES)
    active = select(Interview).where(Interview.status.in_(ACTIVE_INTERVIEW))
    if exclude is not None:
        active = active.where(Interview.id != exclude)
    problems: list[str] = []

    if evaluator_ids:
        def of(evaluator_id: UUID):
            return active.join(Evaluation, Evaluation.interview_id == Interview.id).where(
                Evaluation.evaluator_id == evaluator_id, Evaluation.status != EvaluationStatus.CANCELLED)

        day0, day1 = local_day_bounds(start)
        for evaluator_id in evaluator_ids:
            who = names.get(evaluator_id, "An evaluator")
            near = session.exec(of(evaluator_id).where(Interview.scheduled_start < end + buf,
                                                       start - buf < Interview.scheduled_end)).first()
            if near is not None:
                problems.append(f"{who} has another interview at that time (or less than "
                                f"{settings.INTERVIEW_BUFFER_MINUTES} min before/after)")
                continue
            same_day = session.exec(of(evaluator_id).where(Interview.scheduled_start >= day0,
                                                           Interview.scheduled_start < day1)).all()
            if len(same_day) >= settings.INTERVIEW_MAX_PER_DAY:
                problems.append(f"{who} already has {settings.INTERVIEW_MAX_PER_DAY} interviews that day")

    clash = session.exec(active.join(Application, Application.id == Interview.application_id).where(
        Application.candidate_id == application.candidate_id,
        Interview.scheduled_start < end + buf, start - buf < Interview.scheduled_end)).first()
    if clash is not None:
        problems.append("The candidate has another interview at that time")

    if ai is not None and evaluator_ids:
        try:
            result = ai.unavailability_conflicts([str(i) for i in evaluator_ids], start, end)
            for c in result.conflicts:
                who = names.get(UUID(c.assessor_id), "An evaluator") if _is_uuid(c.assessor_id) else "An evaluator"
                problems.append(f"{who} is unavailable then" + (f" ({c.reason})" if c.reason else ""))
        except AIServiceError as exc:  # profiles live in the AI service: never block scheduling on its outage
            logger.warning("Unavailability not checked (AI service): %s", exc.detail)
    return problems


def ensure_slot_is_free(session: Session, application: Application, evaluator_ids: list[UUID], start: datetime,
                        end: datetime, exclude: UUID | None = None, ai: AIClient | None = None) -> None:
    lock_participants(session, application, evaluator_ids)
    users = session.exec(select(User).where(User.id.in_(evaluator_ids))).all() if evaluator_ids else []
    problems = slot_problems(session, application, evaluator_ids, start, end, exclude, ai,
                             {u.id: u.full_name for u in users})
    if problems:
        raise Conflict("; ".join(problems))


def _is_uuid(value: str) -> bool:
    try:
        UUID(value)
        return True
    except ValueError:
        return False
