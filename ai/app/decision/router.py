"""HTTP endpoints of the final decision. The BACKEND calls them for the logged-in user (X-User-Id / X-User-Role):
role "hr" = HR Direction side, role "manager" = the manager side; evaluators post their interview scores."""
import uuid
from dataclasses import asdict
from datetime import date, datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api_common import check_key, llm_errors
from app.assistant.backend import get_backend
from app.assistant.models import Evaluation, InterviewType, Job
from app.assistant.pending import get_store
from app.assistant.router import User, current_user
from app.assistant.scheduler import Calendar, next_working_day, place
from app.assistant.tools import ToolContext, action_out
from app.security import detect_injection_signals, format_warning, strip_invisible

from . import board as board_mod
from . import options as options_mod
from .case import SIDES, CaseError, DecisionCase, Vote, contested, focus_requirements, get_cases

router = APIRouter(prefix="/v1/decision", tags=["decision"], dependencies=[Depends(check_key)])

NEXT = {
    "voting": "Chaque côté vote sans voir l'autre.",
    "disagreement": "Désaccord : consultez le tableau des preuves, chacun peut changer son vote une fois, "
                    "ou choisissez ensemble une option.",
    "targeted_test": "Entretien ciblé : planifiez-le, saisissez les évaluations, puis chacun revote une fois.",
    "agreed": "Accord trouvé.",
    "conditional_hire": "Embauche conditionnelle : suivre le plan d'intégration et le point de fin de période d'essai.",
    "runner_up": "Candidat non retenu : passer au candidat suivant de la liste.",
    "no_agreement": "Pas d'accord après l'entretien ciblé : sans double validation, pas d'embauche. "
                    "Le candidat suivant est proposé.",
}


class VoteIn(BaseModel):
    job_id: str
    cv_id: str
    decision: Literal["hire", "no_hire"]
    ratings: dict[str, int] = Field(description="Every requirement id of the job -> 1 (insufficient) .. 4 (exceeds)")
    argument: str = Field("", max_length=2000)


class CaseRef(BaseModel):
    job_id: str
    cv_id: str
    language: Literal["fr", "en"] = "fr"


class ChooseIn(BaseModel):
    job_id: str
    cv_id: str
    option: Literal["targeted_test", "conditional_hire", "runner_up"]
    today: Optional[date] = None
    language: Literal["fr", "en"] = "fr"


class ScoreIn(BaseModel):
    requirement_id: str
    score: int = Field(ge=1, le=4)
    comment: str = Field("", max_length=1000)


class EvaluationsIn(BaseModel):
    job_id: str
    cv_id: str
    scores: list[ScoreIn] = Field(min_length=1)


def _side(user: User) -> str:
    if user.role not in SIDES:
        raise HTTPException(403, "only the HR Direction (hr) and the manager vote on a hire")
    return user.role


def _job_case(job_id: str, cv_id: str) -> tuple[Job, DecisionCase]:
    job = get_backend().get_job(job_id)
    if job is None:
        raise HTTPException(404, "unknown job")
    if cv_id not in job.shortlist:
        raise HTTPException(404, "candidate not on this job's shortlist")
    return job, get_cases().get(job_id, cv_id)


def _available(job: Job, case: DecisionCase) -> list[str]:
    if case.status != "disagreement":
        return []
    reqs = job.request.requirements
    focus = focus_requirements(case, reqs)
    return options_mod.available(case, reqs, options_mod.comparison(get_backend(), job, case.cv_id, focus, reqs))


def case_out(job: Job, case: DecisionCase, warnings: Optional[list] = None) -> dict:
    both = all(s in case.votes for s in SIDES)
    out = {
        "job_id": job.id, "cv_id": case.cv_id,
        "candidate": get_backend().candidate_names([case.cv_id]).get(case.cv_id, case.cv_id),
        "status": case.status, "outcome": case.outcome, "next_step": NEXT.get(case.status, ""),
        "voted": [s for s in SIDES if s in case.votes],
        # blind until both sides voted: nobody anchors on the other's opinion
        "votes": {s: {"decision": v.decision, "ratings": v.ratings, "argument": v.argument, "user_id": v.user_id}
                  for s, v in case.votes.items()} if both else {},
        "ratings": contested(case, job.request.requirements) if both else [],
        "revoted": sorted(case.revoted),
        "choices": dict(case.choices),
        "available_options": _available(job, case),
        "pending_action_id": case.meta.get("pending_action_id"),
        "history": case.history,
        "warnings": warnings or [],
    }
    return out


def _errors(fn):
    try:
        return fn()
    except CaseError as e:
        raise HTTPException(e.status, str(e))


@router.post("/vote")
def vote(body: VoteIn, user: User = Depends(current_user)) -> dict:
    side = _side(user)
    job, case = _job_case(body.job_id, body.cv_id)
    req_ids = {q.id for q in job.request.requirements}
    if set(body.ratings) != req_ids or any(not 1 <= v <= 4 for v in body.ratings.values()):
        raise HTTPException(422, f"rate every requirement from 1 to 4: {', '.join(sorted(req_ids))}")
    argument = strip_invisible(body.argument).strip()
    signals = detect_injection_signals(argument)
    warnings = [format_warning("argument", signals)] if signals else []
    v = Vote(user.id, body.decision, dict(body.ratings), argument, datetime.now())
    _errors(lambda: get_cases().vote(case, side, v))
    return case_out(job, case, warnings)


@router.get("/case")
def get_case(job_id: str, cv_id: str, user: User = Depends(current_user)) -> dict:
    job, case = _job_case(job_id, cv_id)
    return case_out(job, case)


@router.post("/board")
def board(body: CaseRef, user: User = Depends(current_user)) -> dict:
    """The evidence board of a disagreement (one LLM call, cached until something changes)."""
    job, case = _job_case(body.job_id, body.cv_id)
    if not all(s in case.votes for s in SIDES):
        raise HTTPException(409, "both sides must vote first")
    key = ("board", body.language)
    if key not in case.cache:
        with llm_errors():
            case.cache[key] = asdict(board_mod.build(get_backend(), case, job.request.requirements, body.language))
    return case.cache[key]


@router.post("/options")
def options(body: CaseRef, user: User = Depends(current_user)) -> dict:
    """Ways out: targeted interview questions, conditional hire plan, runner-up comparison (cached)."""
    job, case = _job_case(body.job_id, body.cv_id)
    if case.status != "disagreement":
        raise HTTPException(409, f"options are for a disagreement (case is {case.status})")
    key = ("options", body.language)
    if key not in case.cache:
        with llm_errors():
            case.cache[key] = asdict(options_mod.build(get_backend(), job, case, body.language))
    return case.cache[key]


def plan_targeted(job: Job, case: DecisionCase, today: date, language: str) -> dict:
    """Both sides chose the targeted interview: the scheduler proposes it (HR confirms it like any schedule)."""
    backend = get_backend()
    reqs = job.request.requirements
    focus = focus_requirements(case, reqs)
    itype = InterviewType("targeted", "Entretien ciblé" if language == "fr" else "Targeted interview", focus)
    evaluators = backend.list_evaluators()
    cal = Calendar(evaluators, backend.list_interviews())
    planned = place(cal, case.cv_id, itype, [q for q in reqs if q.id in focus], evaluators,
                    next_working_day(today), job.id, {e.id: e.name for e in evaluators})
    owner = case.votes["hr"].user_id               # HR confirms schedules (managers cannot)
    ctx = ToolContext(backend, get_store(), owner, "hr", today, language)
    action = get_store().create("schedule", owner, job.id, [planned],
                                f"Entretien ciblé ({', '.join(focus)}) pour {case.cv_id}", {"language": language})
    case.meta["pending_action_id"] = action.id
    return action_out(action, ctx)


@router.post("/choose")
def choose(body: ChooseIn, user: User = Depends(current_user)) -> dict:
    side = _side(user)
    job, case = _job_case(body.job_id, body.cv_id)
    avail = _available(job, case)
    _errors(lambda: get_cases().choose(case, side, body.option, avail))
    out = case_out(job, case)
    if case.status == "targeted_test" and "pending_action_id" not in case.meta:
        out["pending_action"] = plan_targeted(job, case, body.today or date.today(), body.language)
        out["pending_action_id"] = case.meta["pending_action_id"]
    return out


@router.post("/evaluations")
def add_evaluations(body: EvaluationsIn, user: User = Depends(current_user)) -> dict:
    """An evaluator records interview scores (step 8). Mock storage until the backend owns it."""
    if user.role not in ("evaluator_internal", "hr"):
        raise HTTPException(403, "only evaluators and HR record evaluations")
    job, case = _job_case(body.job_id, body.cv_id)
    req_ids = {q.id for q in job.request.requirements}
    unknown = [s.requirement_id for s in body.scores if s.requirement_id not in req_ids]
    if unknown:
        raise HTTPException(422, f"unknown requirement ids: {', '.join(unknown)}")
    evals = [Evaluation(f"EVAL-{uuid.uuid4().hex[:6]}", job.id, body.cv_id, user.id, s.requirement_id, s.score,
                        strip_invisible(s.comment).strip()) for s in body.scores]
    get_backend().add_evaluations(evals)
    case.cache.clear()                              # the board must see the new evidence
    return {"added": [e.id for e in evals]}
