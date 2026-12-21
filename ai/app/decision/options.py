"""Ways out of a disagreement. Code decides WHICH options apply; the LLM only writes the targeted questions and,
when relevant, the onboarding plan.

  targeted_test     always: a short interview on the contested criteria only (the scheduling agent plans it)
  conditional_hire  only if no contested criterion is a MUST_HAVE (a gap that can be closed after hiring)
  runner_up         if another shortlisted candidate was evaluated on the contested criteria
"""
from dataclasses import dataclass, field
from statistics import mean

from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from pydantic import Field

from app import llm
from app.assistant.backend import BackendPort
from app.assistant.models import Job
from app.llm import tokens_used
from app.request_assistant.schema import Level, Requirement

from .board import criteria_text, gather
from .case import DecisionCase, focus_requirements
from .prompt import OPTIONS_SYSTEM, OPTIONS_USER

TIMEOUT = 120


def structured_llm(schema, temperature: float):
    """Tests replace this function with a fake."""
    return llm.structured_llm(schema, temperature=temperature, timeout=TIMEOUT)


class TargetedQuestion(llm.LLMOutput):
    requirement_id: str
    question: str
    look_for: str = ""


class OnboardingStep(llm.LLMOutput):
    requirement_id: str
    action: str
    check: str = ""


class OptionsOutput(llm.LLMOutput):
    questions: list[TargetedQuestion] = Field(description="Exactly 3, on the contested requirement ids.")
    onboarding: list[OnboardingStep] = Field(default_factory=list, description="Only if asked.")


def _avg(scores: list[int]):
    return round(mean(scores), 2) if scores else None


def comparison(backend: BackendPort, job: Job, cv_id: str, focus: list[str], reqs: list[Requirement]) -> list[dict]:
    """Every evaluated shortlisted candidate on the contested criteria (and the must-haves), best first."""
    must = [q.id for q in reqs if q.level == Level.MUST_HAVE]
    names = backend.candidate_names(job.shortlist)
    rows = []
    for c in job.shortlist:
        evals = backend.list_evaluations(job.id, c)
        scores = {e.requirement_id: e.score for e in evals}
        if not any(r in scores for r in focus):
            continue
        rows.append({"cv_id": c, "name": names.get(c, c), "current": c == cv_id,
                     "contested_avg": _avg([scores[r] for r in focus if r in scores]),
                     "must_have_avg": _avg([scores[r] for r in must if r in scores]),
                     "scores": {r: scores.get(r) for r in [q.id for q in reqs]}})
    rows.sort(key=lambda r: (-(r["contested_avg"] or 0), -(r["must_have_avg"] or 0)))
    return rows


def available(case: DecisionCase, reqs: list[Requirement], compare: list[dict]) -> list[str]:
    focus = focus_requirements(case, reqs)
    levels = {q.id: q.level for q in reqs}
    out = ["targeted_test"]
    if all(levels[r] != Level.MUST_HAVE for r in focus):
        out.append("conditional_hire")
    if any(not r["current"] for r in compare):
        out.append("runner_up")
    return out


@dataclass
class Options:
    focus: list[str]
    available: list[str]
    questions: list[dict]
    onboarding: list[dict]
    comparison: list[dict]
    tokens: int = 0
    warnings: list[str] = field(default_factory=list)


def build(backend: BackendPort, job: Job, case: DecisionCase, language: str = "fr") -> Options:
    reqs = job.request.requirements
    focus = focus_requirements(case, reqs)
    compare = comparison(backend, job, case.cv_id, focus, reqs)
    avail = available(case, reqs, compare)
    lang = "French" if language == "fr" else "English"
    prompt = ChatPromptTemplate.from_messages([SystemMessage(OPTIONS_SYSTEM.replace("{language}", lang)),
                                               ("human", OPTIONS_USER)])
    res = llm.structured_chain(prompt, structured_llm(OptionsOutput, 0.3)).invoke({
        "criteria": criteria_text(reqs, gather(backend, case, reqs, focus)),
        "onboarding": "yes" if "conditional_hire" in avail else "no",
    })
    out: OptionsOutput = res["parsed"]
    labels = {q.id: q.label for q in reqs}
    opts = Options(focus, avail, [], [], compare, tokens_used(res["raw"]))
    for q in out.questions:
        if q.requirement_id not in focus:
            opts.warnings.append(f"question on non-contested {q.requirement_id!r} dropped")
            continue
        opts.questions.append({"requirement_id": q.requirement_id, "label": labels[q.requirement_id],
                               "question": q.question.strip(), "look_for": q.look_for.strip()})
    if "conditional_hire" in avail:
        opts.onboarding = [{"requirement_id": s.requirement_id, "label": labels[s.requirement_id],
                            "action": s.action.strip(), "check": s.check.strip()}
                           for s in out.onboarding if s.requirement_id in focus]
        if not opts.onboarding:
            opts.warnings.append("no onboarding plan written")
    return opts
