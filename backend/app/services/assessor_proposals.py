"""AI "evaluator panel + time slot" proposals for an application's next interview (spec step 7).

    candidate shortlisted            -> 3 proposals prepared in the background, internal evaluators notified
    candidate asks for a new date    -> new slots for the SAME evaluators (reschedule proposals)
    every interview cancelled        -> new proposals
    coordinator opens the proposals  -> each option re-checked (no AI call); < 2 still valid -> regenerated
    coordinator confirms one         -> the normal scheduling path (same checks and locks as POST /interviews)

The backend sends the AI everything it owns (rubric, busy slots, load, evaluation history); the AI service
adds the assessor profiles and unavailability it keeps, and returns ranked options. Nothing is booked
without a human. Stored in applications.interview_proposals (no new table).
"""

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm.attributes import flag_modified
from sqlmodel import Session, select

from app.integrations.ai_client import AIClient, AIServiceError
from app.integrations.ai_schemas import (
    Interval,
    JobRequest,
    PastEvaluation,
    SuggestAssessor,
    SuggestCriterion,
    SuggestRequest,
)
from app.models import Application, CandidateProfile, Evaluation, Interview, JobPosting, JobPostingVersion
from app.models import RecruitmentRequest, User
from app.models.base import utcnow
from app.models.enums import ApplicationStatus as S
from app.models.enums import EvaluationStatus, InterviewType, NotificationType
from app.models.user import UserRole
from app.services.applications import ACTIVE_INTERVIEW
from app.services.errors import Conflict, Unprocessable
from app.services.interview_slots import slot_problems
from app.services.notifications import notify, users_with_role

logger = logging.getLogger("doxa.assessor_proposals")

PROPOSABLE = (S.SHORTLISTED, S.INTERVIEW_SCHEDULED, S.INTERVIEW_COMPLETED, S.PENDING_DECISION)
LEVEL_WEIGHT = {"MUST_HAVE": 3.0, "TEACHABLE": 1.0, "NICE_TO_HAVE": 0.5}  # same as AI screening
HORIZON = timedelta(days=30)       # busy slots sent (the AI searches 10 working days)
HISTORY_PER_ASSESSOR = 50
LATE_AFTER = timedelta(hours=72)   # an evaluation submitted later than this after the interview counts as late
MIN_VALID = 2                      # fewer valid options than this when opened -> regenerate


# --------------------------------------------------------------------------- #
# What the AI needs
# --------------------------------------------------------------------------- #
def criteria_for(session: Session, posting: JobPosting) -> list[SuggestCriterion]:
    """The rubric (weights sum to 100); before the rubric exists, the request's requirements weighted by level."""
    if posting.evaluation_rubric:
        return [SuggestCriterion(name=c["criterion"], description=c.get("description") or "", weight=c["weight"])
                for c in posting.evaluation_rubric]
    request = session.get(RecruitmentRequest, posting.recruitment_request_id)
    try:
        job = JobRequest.model_validate(request.job_request or {})
    except ValidationError:
        job = None
    if job is None or not job.requirements:
        raise Unprocessable("No evaluation rubric and no structured requirements to match evaluators against")
    return [SuggestCriterion(name=q.label, weight=LEVEL_WEIGHT.get(q.level.value, 1.0))
            for q in job.requirements]


def _language(session: Session, posting: JobPosting) -> str:
    version = session.get(JobPostingVersion, posting.current_version_id) if posting.current_version_id else None
    return version.language if version and version.language in ("fr", "en") else "fr"


def build_request(session: Session, application: Application, interview_type: InterviewType,
                  reschedule_of: uuid.UUID | None = None) -> SuggestRequest:
    now = utcnow()
    posting = session.get(JobPosting, application.job_posting_id)
    request = session.get(RecruitmentRequest, posting.recruitment_request_id)
    window = (Interview.scheduled_end > now - timedelta(days=1), Interview.scheduled_start < now + HORIZON)
    active = [Interview.status.in_(ACTIVE_INTERVIEW), *window]
    if reschedule_of is not None:  # the interview being moved does not block its own new slot
        active.append(Interview.id != reschedule_of)

    candidate_busy = [Interval(start=s, end=e) for s, e in session.exec(
        select(Interview.scheduled_start, Interview.scheduled_end)
        .join(Application, Application.id == Interview.application_id)
        .where(Application.candidate_id == application.candidate_id, *active))]

    assessors = session.exec(select(User).where(User.role == UserRole.OPERATIONAL_EVALUATOR,
                                                User.is_active.is_(True)).order_by(User.id)).all()
    if not assessors:
        raise Unprocessable("There is no active operational evaluator to suggest")
    ids = [u.id for u in assessors]

    busy: dict[uuid.UUID, list[Interval]] = {i: [] for i in ids}
    load: dict[uuid.UUID, int] = {i: 0 for i in ids}
    for evaluator_id, start, end in session.exec(
            select(Evaluation.evaluator_id, Interview.scheduled_start, Interview.scheduled_end)
            .join(Interview, Interview.id == Evaluation.interview_id)
            .where(Evaluation.evaluator_id.in_(ids), Evaluation.status != EvaluationStatus.CANCELLED, *active)):
        busy[evaluator_id].append(Interval(start=start, end=end))
        if now <= start < now + timedelta(days=7):
            load[evaluator_id] += 1

    history: dict[uuid.UUID, list[PastEvaluation]] = {i: [] for i in ids}
    for evaluation, ended, department in session.exec(
            select(Evaluation, Interview.scheduled_end, RecruitmentRequest.department)
            .join(Interview, Interview.id == Evaluation.interview_id)
            .join(Application, Application.id == Interview.application_id)
            .join(JobPosting, JobPosting.id == Application.job_posting_id)
            .join(RecruitmentRequest, RecruitmentRequest.id == JobPosting.recruitment_request_id)
            .where(Evaluation.evaluator_id.in_(ids), Evaluation.status == EvaluationStatus.SUBMITTED)
            .order_by(Evaluation.submitted_at.desc())):
        past = history[evaluation.evaluator_id]
        if len(past) >= HISTORY_PER_ASSESSOR:
            continue
        submitted = evaluation.submitted_at
        past.append(PastEvaluation(
            criteria=[c.get("criterion", "") for c in (evaluation.criteria_scores or []) if c.get("criterion")],
            department=department or "", submitted_at=submitted,
            late=bool(submitted and ended and submitted - ended > LATE_AFTER)))

    fixed = None
    if reschedule_of is not None:
        fixed = [str(i) for i in session.exec(select(Evaluation.evaluator_id).where(
            Evaluation.interview_id == reschedule_of, Evaluation.status != EvaluationStatus.CANCELLED))]
        missing = set(fixed) - {str(i) for i in ids}
        if not fixed or missing:
            fixed = None  # an evaluator left: propose a new panel instead

    return SuggestRequest(
        criteria=criteria_for(session, posting), interview_type=interview_type.value,
        language=_language(session, posting), job_department=(request.department or "") if request else "",
        candidate_busy=candidate_busy,
        assessors=[SuggestAssessor(id=str(u.id), name=u.full_name, department=u.department or "",
                                   upcoming_load=load[u.id], busy=busy[u.id], history=history[u.id])
                   for u in assessors],
        fixed_panel=fixed,
    )


# --------------------------------------------------------------------------- #
# Generate / store / re-check
# --------------------------------------------------------------------------- #
def _locked(session: Session, application_id: uuid.UUID) -> Application:
    return session.exec(select(Application).where(Application.id == application_id).with_for_update()
                        .execution_options(populate_existing=True)).one()


def _store(session: Session, application_id: uuid.UUID, data: dict[str, Any]) -> Application:
    application = _locked(session, application_id)
    application.interview_proposals = data
    flag_modified(application, "interview_proposals")
    return application


def generate(session: Session, ai: AIClient, application_id: uuid.UUID, user_id: uuid.UUID | None,
             interview_type: InterviewType = InterviewType.INTERVIEW,
             reschedule_of: uuid.UUID | None = None) -> dict[str, Any]:
    """Ask the AI for options and store them (the caller commits). Raises AIServiceError / ServiceError."""
    application = session.get(Application, application_id)
    if application.status not in PROPOSABLE:
        raise Conflict(f"Application is not ready for an interview ({application.status.value})")
    if reschedule_of is not None:
        interview = session.get(Interview, reschedule_of)
        if interview is None or interview.application_id != application_id or interview.status not in ACTIVE_INTERVIEW:
            raise Conflict("Only a planned interview of this application can be rescheduled")
        interview_type = interview.interview_type
    body = build_request(session, application, interview_type, reschedule_of)
    session.rollback()  # release locks and the connection during the AI call
    result = ai.suggest_assessors(body)
    known = {a.id for a in body.assessors}
    options = [{**o.model_dump(mode="json"), "valid": True, "problems": []}
               for o in result.options if set(o.evaluator_ids) <= known]  # never trust ids we did not send
    data = {
        "status": "ready" if options else "empty",
        "generated_at": utcnow().isoformat(), "generated_by": str(user_id) if user_id else None,
        "interview_type": interview_type.value, "reschedule_of": str(reschedule_of) if reschedule_of else None,
        "fixed_panel": body.fixed_panel, "options": options,
        "ranking": [r.model_dump(mode="json") for r in result.ranking],
        "uncovered": result.uncovered, "warnings": result.warnings, "error": None,
    }
    _store(session, application_id, data)
    return data


def recheck(session: Session, application: Application, ai: AIClient | None) -> dict[str, Any] | None:
    """Mark each stored option valid or not against the calendar as it is NOW (does not save)."""
    data = dict(application.interview_proposals or {})
    if not data.get("options"):
        return data or None
    now = utcnow()
    exclude = uuid.UUID(data["reschedule_of"]) if data.get("reschedule_of") else None
    users = {}
    checked = []
    for option in data["options"]:
        option = dict(option)
        start, end = datetime.fromisoformat(option["starts_at"]), datetime.fromisoformat(option["ends_at"])
        ids = [uuid.UUID(i) for i in option["evaluator_ids"]]
        for u in session.exec(select(User).where(User.id.in_([i for i in ids if i not in users]))):
            users[u.id] = u
        problems = []
        if start <= now:
            problems.append("This slot is in the past")
        inactive = [i for i in ids if i not in users or not users[i].is_active
                    or users[i].role != UserRole.OPERATIONAL_EVALUATOR]
        if inactive:
            problems.append("An evaluator of this option is no longer available")
        if not problems:
            problems = slot_problems(session, application, ids, start, end, exclude=exclude, ai=ai,
                                     names={i: users[i].full_name for i in ids if i in users})
        option["valid"], option["problems"] = not problems, problems
        checked.append(option)
    data["options"] = checked
    return data


def valid_count(data: dict[str, Any] | None) -> int:
    return sum(1 for o in (data or {}).get("options", []) if o.get("valid"))


def mark_used(session: Session, application: Application, rank: int, interview_id: uuid.UUID,
              user_id: uuid.UUID) -> None:
    data = dict(application.interview_proposals or {})
    data.update(status="used", used_rank=rank, interview_id=str(interview_id), used_by=str(user_id),
                used_at=utcnow().isoformat())
    application.interview_proposals = data
    flag_modified(application, "interview_proposals")


# --------------------------------------------------------------------------- #
# Background job (FastAPI BackgroundTasks, same pattern as app.services.ai_jobs)
# --------------------------------------------------------------------------- #
def _candidate_name(session: Session, application: Application) -> str:
    profile = session.get(CandidateProfile, application.candidate_id)
    user = session.get(User, profile.user_id) if profile else None
    return user.full_name if user else "the candidate"


def propose_in_background(runner, application_id: uuid.UUID, user_id: uuid.UUID | None, why: str,
                          reschedule_of: uuid.UUID | None = None) -> None:
    """Prepare proposals and tell the internal evaluators. Never raises (the HTTP answer is already sent)."""
    try:
        with runner.open_session() as session:
            coordinators = users_with_role(session, UserRole.INTERNAL_EVALUATOR)
            try:
                data = generate(session, runner.ai, application_id, user_id, reschedule_of=reschedule_of)
            except (AIServiceError, Unprocessable, Conflict) as exc:
                session.rollback()
                detail = str(getattr(exc, "detail", exc))[:500]
                logger.warning("Application %s: AI interview proposals failed: %s", application_id, detail)
                application = _store(session, application_id, {
                    "status": "failed", "generated_at": utcnow().isoformat(), "options": [], "error": detail,
                    "reschedule_of": str(reschedule_of) if reschedule_of else None})
                notify(session, coordinators, NotificationType.AI_TASK_FAILED, "AI interview proposals failed",
                       f"{_candidate_name(session, application)}: {detail} Schedule by hand or retry.",
                       application_id=application_id)
                session.commit()
                return
            application = session.get(Application, application_id)
            n, name = len(data["options"]), _candidate_name(session, application)
            title = "New slots proposed" if reschedule_of else "Interview proposals ready"
            message = (f"{name} ({why}): {n} ready-to-confirm proposal{'s' if n != 1 else ''}. You decide."
                       if n else f"{name} ({why}): no common free slot found; schedule by hand.")
            notify(session, coordinators, NotificationType.AI_TASK_COMPLETED if n else NotificationType.AI_TASK_FAILED,
                   title, message, application_id=application_id)
            session.commit()
    except Exception:
        logger.exception("Background interview proposals crashed for application %s", application_id)
