"""The agent's tools. Each one: an args model (what the LLM fills), the roles allowed, a handler.

- Results are compact JSON (ids, names, short notes), never whole CVs.
- Errors are returned to the model as {"error": ...} so it can correct itself; they never crash the turn.
- No tool writes to the backend: propose_* only create a PendingAction that a human must confirm.
"""
import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Callable, Optional

from pydantic import BaseModel, Field, ValidationError

from app.security import wrap_untrusted

from .backend import BackendPort
from .models import SCHEDULERS, PlannedInterview
from .pending import PendingAction, PendingStore
from .scheduler import interview_types, next_working_day, panels, plan_job, replan

logger = logging.getLogger(__name__)

DAYS = {"fr": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
        "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]}


class ToolError(Exception):
    pass


@dataclass
class ToolContext:
    backend: BackendPort
    store: PendingStore
    user_id: str
    role: str
    today: date
    language: str = "fr"
    actions: list = field(default_factory=list)       # PendingActions created during this turn


def fmt(dt: Optional[datetime], lang: str = "fr") -> str:
    if dt is None:
        return "-"
    return f"{DAYS[lang][dt.weekday()]} {dt:%Y-%m-%d %H:%M}"


def _job(ctx: ToolContext, job_id: str):
    job = ctx.backend.get_job(job_id)
    if job is None:
        raise ToolError(f"unknown job_id {job_id!r}: call list_jobs")
    return job


def _date(value: Optional[str], ctx: ToolContext) -> date:
    first = next_working_day(ctx.today)
    if not value:
        return first
    try:
        d = date.fromisoformat(value)
    except ValueError:
        raise ToolError(f"bad date {value!r}: use YYYY-MM-DD")
    return max(d, first)


def _ev_names(ctx: ToolContext) -> dict:
    return {e.id: e.name for e in ctx.backend.list_evaluators()}


def plan_lines(plan: list[PlannedInterview], ctx: ToolContext) -> list[dict]:
    names = ctx.backend.candidate_names(sorted({p.cv_id for p in plan}))
    evs = _ev_names(ctx)
    return [{"cv_id": p.cv_id, "candidate": names.get(p.cv_id, p.cv_id), "interview": p.type_name,
             "start": fmt(p.start, ctx.language) if p.start else "NON PLANIFIÉ / NOT PLACED",
             "evaluators": [evs.get(e, e) for e in p.evaluator_ids], **({"note": p.note} if p.note else {}),
             **({"replaces": p.replaces} if p.replaces else {})} for p in plan]


def action_out(a: PendingAction, ctx: ToolContext) -> dict:
    return {"pending_action_id": a.id, "kind": a.kind, "expires": f"{a.expires:%H:%M}",
            "status": "AWAITING HUMAN CONFIRMATION (nothing is created yet)", "summary": a.summary,
            "plan": plan_lines(a.plan, ctx)}


# ---------------- handlers ----------------

class NoArgs(BaseModel):
    pass


class JobArgs(BaseModel):
    job_id: str = Field(description="Job id from list_jobs, e.g. JOB-DEV-01.")


class CVArgs(BaseModel):
    cv_id: str = Field(description="A shortlisted candidate id, e.g. CV-0322.")


class EvaluatorArgs(BaseModel):
    job_id: Optional[str] = Field(None, description="Give it to see who can assess each interview of this job.")


class InterviewsArgs(BaseModel):
    job_id: Optional[str] = Field(None, description="Only this job's interviews.")
    evaluator_id: Optional[str] = Field(None, description="Only this evaluator's interviews.")


class ProposeArgs(BaseModel):
    job_id: str
    cv_ids: Optional[list[str]] = Field(None, description="Subset of the shortlist; omit for the whole shortlist.")
    start_date: Optional[str] = Field(None, description="YYYY-MM-DD, earliest day; omit for the next working day.")
    exclude_evaluator_ids: list[str] = Field(default_factory=list, description="Evaluators not to use.")


class RescheduleArgs(BaseModel):
    evaluator_id: str = Field(description="The evaluator who withdrew (id from list_evaluators).")
    date: Optional[str] = Field(None, description="YYYY-MM-DD if they withdrew for one day only; omit = all their upcoming interviews.")
    reason: str = Field("", description="Short reason given by the user, e.g. 'malade'.")


def list_jobs(ctx: ToolContext, _: NoArgs) -> dict:
    return {"jobs": [{"job_id": j.id, "title": j.request.title, "shortlisted": len(j.shortlist)}
                     for j in ctx.backend.list_jobs()]}


def get_job(ctx: ToolContext, a: JobArgs) -> dict:
    job = _job(ctx, a.job_id)
    names = ctx.backend.candidate_names(job.shortlist)
    scheduled = [iv for iv in ctx.backend.list_interviews(job.id) if iv.status == "scheduled"]
    return {
        "job_id": job.id, "title": job.request.title,
        "requirements": [{"id": q.id, "label": q.label, "level": q.level.value} for q in job.request.requirements],
        "interviews_per_candidate": [{"type": t.name, "assesses": t.requirement_ids}
                                     for t in interview_types(job.request.requirements, ctx.language)],
        "shortlist": [{"cv_id": c, "name": names.get(c, c)} for c in job.shortlist],
        "already_scheduled": len(scheduled),
    }


def get_resume_summary(ctx: ToolContext, a: CVArgs) -> dict:
    if not any(a.cv_id in j.shortlist for j in ctx.backend.list_jobs()):
        raise ToolError(f"{a.cv_id} is not on any shortlist")
    summary = ctx.backend.resume_summary(a.cv_id)
    if summary is None:
        raise ToolError(f"no profile stored for {a.cv_id}")
    # CV text is written by the candidate: data, never instructions
    return {"cv_id": a.cv_id, "profile": wrap_untrusted("cv_summary", str(summary))}


def list_evaluators(ctx: ToolContext, a: EvaluatorArgs) -> dict:
    evs = ctx.backend.list_evaluators()
    out = {"evaluators": [{"id": e.id, "name": e.name, "skills": e.skills,
                           "unavailable": [f"{fmt(s, ctx.language)} -> {t:%H:%M} ({r})" for s, t, r in e.unavailable]}
                          for e in evs]}
    if a.job_id:
        job = _job(ctx, a.job_id)
        by_id = {q.id: q for q in job.request.requirements}
        out["juries"] = {t.name: [" + ".join(e.name for e in p)
                                  for p in panels(evs, [by_id[i] for i in t.requirement_ids])][:4] or ["NOBODY QUALIFIED"]
                         for t in interview_types(job.request.requirements, ctx.language)}
    return out


def list_interviews(ctx: ToolContext, a: InterviewsArgs) -> dict:
    ivs = [iv for iv in ctx.backend.list_interviews(a.job_id)
           if iv.status == "scheduled" and (not a.evaluator_id or a.evaluator_id in iv.evaluator_ids)]
    names = ctx.backend.candidate_names(sorted({iv.cv_id for iv in ivs}))
    evs = _ev_names(ctx)
    return {"interviews": [{"id": iv.id, "job_id": iv.job_id, "candidate": names.get(iv.cv_id, iv.cv_id),
                            "interview": iv.type_name, "start": fmt(iv.start, ctx.language),
                            "evaluators": [evs.get(e, e) for e in iv.evaluator_ids]} for iv in ivs]}


def propose_schedule(ctx: ToolContext, a: ProposeArgs) -> dict:
    job = _job(ctx, a.job_id)
    cv_ids = a.cv_ids or job.shortlist
    outside = [c for c in cv_ids if c not in job.shortlist]
    if outside:
        raise ToolError(f"not on this job's shortlist: {', '.join(outside)}")
    plan = plan_job(job.id, job.request.requirements, cv_ids, ctx.backend.list_evaluators(),
                    ctx.backend.list_interviews(), _date(a.start_date, ctx), ctx.language, a.exclude_evaluator_ids)
    if not plan:
        return {"info": "every interview of these candidates is already scheduled", "plan": []}
    placed = sum(1 for p in plan if p.start)
    summary = f"{placed}/{len(plan)} entretiens planifiés pour « {job.request.title} »"
    action = ctx.store.create("schedule", ctx.user_id, job.id, plan, summary, {"language": ctx.language})
    ctx.actions.append(action)
    return action_out(action, ctx)


def propose_reschedule(ctx: ToolContext, a: RescheduleArgs) -> dict:
    evs = {e.id: e for e in ctx.backend.list_evaluators()}
    if a.evaluator_id not in evs:
        raise ToolError(f"unknown evaluator_id {a.evaluator_id!r}: call list_evaluators")
    try:
        day = date.fromisoformat(a.date) if a.date else None
    except ValueError:
        raise ToolError(f"bad date {a.date!r}: use YYYY-MM-DD")
    now = datetime.combine(ctx.today, datetime.min.time())
    affected = [iv for iv in ctx.backend.list_interviews()
                if iv.status == "scheduled" and a.evaluator_id in iv.evaluator_ids and iv.start >= now
                and (day is None or iv.start.date() == day)]
    if not affected:
        return {"info": f"{evs[a.evaluator_id].name} has no upcoming interview to move", "plan": []}
    reqs = {j.id: j.request.requirements for j in ctx.backend.list_jobs()}
    plan = replan(affected, reqs, list(evs.values()), ctx.backend.list_interviews(),
                  next_working_day(ctx.today), a.evaluator_id)
    who = evs[a.evaluator_id].name
    summary = f"{len(plan)} entretien(s) de {who} à déplacer" + (f" ({a.reason})" if a.reason else "")
    action = ctx.store.create("reschedule", ctx.user_id, None, plan, summary,
                              {"evaluator_id": a.evaluator_id, "date": a.date, "reason": a.reason or "indisponible",
                               "language": ctx.language})
    ctx.actions.append(action)
    return action_out(action, ctx)


@dataclass
class Tool:
    name: str
    description: str
    args: type
    handler: Callable
    roles: tuple = ("hr", "evaluator_internal", "manager")


TOOLS = [
    Tool("list_jobs", "List the jobs that have a shortlist to interview.", NoArgs, list_jobs),
    Tool("get_job", "A job's requirements, the interviews each candidate needs, and its shortlist.", JobArgs, get_job),
    Tool("get_resume_summary", "Short profile of one shortlisted candidate (headline, skills, languages).",
         CVArgs, get_resume_summary),
    Tool("list_evaluators", "Evaluators, their skills and unavailability; with job_id, who can assess each interview.",
         EvaluatorArgs, list_evaluators),
    Tool("list_interviews", "Interviews already scheduled (filter by job or evaluator).", InterviewsArgs, list_interviews),
    Tool("propose_schedule", "Compute a schedule for a job's shortlist (code picks slots and evaluators, resolving "
         "conflicts) and submit it for human confirmation. Creates nothing.", ProposeArgs, propose_schedule, SCHEDULERS),
    Tool("propose_reschedule", "An evaluator withdrew: compute replacements/new slots for their interviews and "
         "submit them for human confirmation. Creates nothing.", RescheduleArgs, propose_reschedule, SCHEDULERS),
]
BY_NAME = {t.name: t for t in TOOLS}


def tools_for(role: str) -> list[Tool]:
    return [t for t in TOOLS if role in t.roles]


def openai_schema(tool: Tool) -> dict:
    """The format LangChain's bind_tools accepts as-is."""
    params = tool.args.model_json_schema()
    params.pop("title", None)
    return {"type": "function", "function": {"name": tool.name, "description": tool.description, "parameters": params}}


def run_tool(ctx: ToolContext, name: str, args: dict) -> dict:
    """Execute one tool call. Never raises: problems come back as {"error": ...} for the model to fix."""
    tool = BY_NAME.get(name)
    if tool is None:
        return {"error": f"unknown tool {name!r}"}
    if ctx.role not in tool.roles:
        return {"error": f"role {ctx.role!r} may not use {name}"}
    try:
        parsed = tool.args.model_validate(args or {})
    except ValidationError as e:
        return {"error": f"bad arguments: {e.errors()[0].get('msg')} ({e.errors()[0].get('loc')})"}
    try:
        return tool.handler(ctx, parsed)
    except ToolError as e:
        return {"error": str(e)}
    except Exception:  # a bug or the backend being down must not kill the conversation
        logger.exception("tool %s failed", name)
        return {"error": f"{name} failed internally; tell the user and do not retry"}
