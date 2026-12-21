"""HTTP endpoints of the scheduling agent. The BACKEND calls them for the logged-in user and passes who they are
in X-User-Id / X-User-Role (until real auth reaches this service)."""
from datetime import date, datetime, time, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.api_common import check_key, llm_errors

from . import questions
from .backend import get_backend
from .loop import run_turn
from .models import SCHEDULERS, Interview, Role
from .pending import PendingAction, PendingError, get_store
from .scheduler import conflicts, interview_types
from .tools import ToolContext, fmt, plan_lines

router = APIRouter(prefix="/v1/assistant", tags=["assistant"], dependencies=[Depends(check_key)])


class User(BaseModel):
    id: str
    role: Role


def current_user(x_user_id: str = Header(min_length=1, max_length=64),
                 x_user_role: Role = Header()) -> User:
    return User(id=x_user_id, role=x_user_role)


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    messages: list[Message] = Field(min_length=1, max_length=40)
    today: Optional[date] = None                 # for demos/tests; default = the server's date


class ActionOut(BaseModel):
    id: str
    kind: str
    status: str
    summary: str
    expires_at: datetime
    plan: list[dict]


class ChatResponse(BaseModel):
    reply: str
    pending_action: Optional[ActionOut] = None   # show Confirm / Cancel buttons when present
    trace: list[dict]
    tokens: int
    language: str
    warnings: list[str]


class InterviewOut(BaseModel):
    id: str
    job_id: str
    cv_id: str
    candidate: str
    interview: str
    start: datetime
    end: datetime
    when: str
    evaluator_ids: list[str]
    evaluators: list[str]
    requirement_ids: list[str]
    status: str


class QuestionSetOut(BaseModel):
    type_id: str
    type_name: str
    questions: list[dict]
    followups: dict[str, list[dict]]
    warnings: list[str]


class ConfirmResponse(BaseModel):
    id: str
    kind: str
    status: str
    interviews: list[InterviewOut]
    questions: list[QuestionSetOut] = Field(default_factory=list)
    tokens: int = 0
    warnings: list[str] = Field(default_factory=list)


def _ctx(user: User, today: Optional[date] = None, language: str = "fr") -> ToolContext:
    return ToolContext(get_backend(), get_store(), user.id, user.role, today or date.today(), language)


def _action_out(a: PendingAction, ctx: ToolContext) -> ActionOut:
    return ActionOut(id=a.id, kind=a.kind, status=a.status, summary=a.summary, expires_at=a.expires,
                     plan=plan_lines(a.plan, ctx))


def interviews_out(ivs: list[Interview], language: str = "fr") -> list[InterviewOut]:
    backend = get_backend()
    names = backend.candidate_names(sorted({iv.cv_id for iv in ivs}))
    evs = {e.id: e.name for e in backend.list_evaluators()}
    return [InterviewOut(id=iv.id, job_id=iv.job_id, cv_id=iv.cv_id, candidate=names.get(iv.cv_id, iv.cv_id),
                         interview=iv.type_name, start=iv.start, end=iv.end, when=fmt(iv.start, language),
                         evaluator_ids=iv.evaluator_ids, evaluators=[evs.get(e, e) for e in iv.evaluator_ids],
                         requirement_ids=iv.requirement_ids, status=iv.status) for iv in ivs]


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, user: User = Depends(current_user)) -> ChatResponse:
    """One turn: the agent reads with tools and may PROPOSE a schedule; nothing is created here."""
    if req.messages[-1].role != "user":
        raise HTTPException(422, "the last message must be the user's")
    ctx = _ctx(user, req.today)
    with llm_errors():
        result = run_turn([m.model_dump() for m in req.messages], ctx)
    action = _action_out(result.actions[-1], ctx) if result.actions else None
    return ChatResponse(reply=result.reply, pending_action=action, trace=result.trace, tokens=result.tokens,
                        language=result.language, warnings=result.warnings)


def _apply(action: PendingAction) -> dict:
    """Runs once, under the store's lock, after the human said yes."""
    backend = get_backend()
    problems = conflicts(action.plan, backend.list_evaluators(), backend.list_interviews())
    if problems:
        raise PendingError(409, "the calendar changed since the proposal, ask the assistant again: "
                                + "; ".join(problems[:3]))
    lang = action.meta.get("language", "fr")
    if action.kind == "reschedule":
        ev = action.meta["evaluator_id"]
        day = action.meta.get("date")
        start = datetime.combine(date.fromisoformat(day), time()) if day else datetime.now()
        end = start + timedelta(days=1) if day else start + timedelta(days=30)
        backend.add_unavailability(ev, start, end, action.meta.get("reason", "indisponible"))
        return {"interviews": backend.move_interviews(action.plan), "questions": [], "tokens": 0, "warnings": []}

    created = backend.create_interviews(action.plan)
    result = {"interviews": created, "questions": [], "tokens": 0, "warnings": []}
    job = backend.get_job(action.job_id)
    if not created or job is None:
        return result
    by_id = {q.id: q for q in job.request.requirements}
    cv_ids = sorted({iv.cv_id for iv in created})
    items = backend.cv_items(cv_ids)
    for t in interview_types(job.request.requirements, lang):
        if not any(iv.type_id == t.id for iv in created):
            continue
        try:  # the interviews exist now: a question failure must not undo them
            qs = questions.generate(t.id, t.name, [by_id[i] for i in t.requirement_ids],
                                    {c: items.get(c, []) for c in cv_ids}, lang)
            result["questions"].append(qs)
            result["tokens"] += qs.tokens
        except Exception as e:  # noqa: BLE001 - no key, bad output, provider down...
            result["warnings"].append(f"questions for {t.name} not generated: {e}")
    return result


@router.post("/confirm/{action_id}", response_model=ConfirmResponse)
def confirm(action_id: str, user: User = Depends(current_user)) -> ConfirmResponse:
    """The human approved: create (or move) the interviews, then generate their questions. Idempotent."""
    if user.role not in SCHEDULERS:
        raise HTTPException(403, f"role {user.role!r} cannot confirm a schedule")
    try:
        action = get_store().run_confirm(action_id, user.id, _apply)
    except PendingError as e:
        raise HTTPException(e.status, str(e))
    r = action.result
    lang = action.meta.get("language", "fr")
    return ConfirmResponse(
        id=action.id, kind=action.kind, status=action.status, interviews=interviews_out(r["interviews"], lang),
        questions=[QuestionSetOut(type_id=q.type_id, type_name=q.type_name, questions=q.questions,
                                  followups=q.followups, warnings=q.warnings) for q in r["questions"]],
        tokens=r["tokens"], warnings=r["warnings"])


@router.post("/cancel/{action_id}")
def cancel(action_id: str, user: User = Depends(current_user)) -> dict:
    try:
        action = get_store().cancel(action_id, user.id)
    except PendingError as e:
        raise HTTPException(e.status, str(e))
    return {"id": action.id, "status": action.status}


@router.get("/interviews", response_model=list[InterviewOut])
def list_interviews(job_id: Optional[str] = None, user: User = Depends(current_user)) -> list[InterviewOut]:
    return interviews_out([iv for iv in get_backend().list_interviews(job_id) if iv.status == "scheduled"])
