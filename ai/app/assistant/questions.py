"""Interview questions, generated once the schedule is CONFIRMED: one LLM call per interview type (not per candidate).

- Common questions: per requirement of the interview, with what a good answer shows (the evaluator's rubric).
- Follow-ups: 1-2 per candidate, each tied to one item of THEIR CV (cited by id; code attaches the real quote).
Guards drop questions on requirements outside the interview and follow-ups citing items the candidate does not have.
"""
import re
from dataclasses import dataclass, field

from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from pydantic import Field

from app import llm
from app.cv.text import has_word, keywords, plain
from app.llm import tokens_used
from app.request_assistant.schema import Requirement
from app.security import UNTRUSTED_DATA_RULE, wrap_untrusted

ITEMS_PER_CANDIDATE = 6
_FOREIGN_SCRIPT = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")  # the model sometimes slips into CJK
TIMEOUT = 120

SYSTEM = f"""You prepare a Doxa interviewer for ONE interview type, given the job requirements it assesses and, for
each candidate, a few items of their CV (each with an id).

1. questions: for EACH requirement id, 2 open questions that make the candidate show the skill (a situation, a
   problem to solve, how they did it), never yes/no. For each, look_for = what a good answer contains (1 sentence).
   Respect the level: MUST_HAVE = check real mastery; TEACHABLE = check the basics and the ability to learn;
   NICE_TO_HAVE = a quick check.
2. followups: for EACH candidate, 1 or 2 questions about a precise item of THEIR CV (cite its item_id), to verify
   or deepen it. Use only the item ids given for that candidate.
Write in {{language}}. No candidate names.

{UNTRUSTED_DATA_RULE}"""

USER = """INTERVIEW: {interview}
REQUIREMENTS:
{requirements}

CANDIDATES:
{candidates}"""


class Question(llm.LLMOutput):
    requirement_id: str
    question: str
    look_for: str = ""


class FollowUp(llm.LLMOutput):
    cv_id: str
    item_id: str
    question: str


class QuestionsOutput(llm.LLMOutput):
    questions: list[Question] = Field(description="2 per requirement id.")
    followups: list[FollowUp] = Field(default_factory=list, description="1-2 per candidate, about their own CV items.")


def structured_llm(schema, temperature: float):
    """Tests replace this function with a fake."""
    return llm.structured_llm(schema, temperature=temperature, timeout=TIMEOUT)


@dataclass
class QuestionSet:
    type_id: str
    type_name: str
    questions: list[dict]                                   # {requirement_id, label, question, look_for}
    followups: dict[str, list[dict]] = field(default_factory=dict)  # cv_id -> [{item_id, question, quote}]
    tokens: int = 0
    warnings: list[str] = field(default_factory=list)


def relevant_items(items: list[dict], reqs: list[Requirement]) -> list[dict]:
    """The CV items that mention a word of the requirements first, then the rest, capped."""
    words = {w for q in reqs for w in keywords(q.label)}
    hits = [it for it in items if any(has_word(w, plain(f"{it['text']} {it['quote']}")) for w in words)]
    rest = [it for it in items if it not in hits]
    return (hits + rest)[:ITEMS_PER_CANDIDATE]


def generate(type_id: str, type_name: str, reqs: list[Requirement], cv_items: dict[str, list[dict]],
             language: str = "fr") -> QuestionSet:
    shown = {cv: relevant_items(items, reqs) for cv, items in cv_items.items()}
    req_text = "\n".join(f"- {q.id} [{q.level.value}] {q.label} (why: {q.reason})" for q in reqs)
    cand_text = "\n".join(
        f"{cv}:\n" + wrap_untrusted("cv_items", "\n".join(f"  {it['item_id']}: {it['text']}" for it in its))
        for cv, its in shown.items()) or "(none)"
    lang = "French" if language == "fr" else "English"
    prompt = ChatPromptTemplate.from_messages([SystemMessage(SYSTEM.replace("{language}", lang)), ("human", USER)])
    chain = llm.structured_chain(prompt, structured_llm(QuestionsOutput, 0.4))
    res = chain.invoke({"interview": type_name, "requirements": req_text, "candidates": cand_text})
    out: QuestionsOutput = res["parsed"]
    labels = {q.id: q.label for q in reqs}
    qs = QuestionSet(type_id, type_name, [], tokens=tokens_used(res["raw"]))
    for q in out.questions:
        if _FOREIGN_SCRIPT.search(q.question + q.look_for):
            qs.warnings.append(f"garbled question on {q.requirement_id} dropped")
            continue
        if q.requirement_id not in labels:
            qs.warnings.append(f"question on unknown requirement {q.requirement_id!r} dropped")
            continue
        qs.questions.append({"requirement_id": q.requirement_id, "label": labels[q.requirement_id],
                             "question": q.question.strip(), "look_for": q.look_for.strip()})
    for f in out.followups:
        item = next((it for it in shown.get(f.cv_id, []) if it["item_id"] == f.item_id), None)
        if _FOREIGN_SCRIPT.search(f.question):
            qs.warnings.append(f"garbled follow-up for {f.cv_id} dropped")
            continue
        if item is None:
            qs.warnings.append(f"follow-up citing {f.cv_id}/{f.item_id} dropped (not in that CV)")
            continue
        qs.followups.setdefault(f.cv_id, []).append({"item_id": f.item_id, "question": f.question.strip(),
                                                     "quote": item["quote"]})
    missing = set(labels) - {q["requirement_id"] for q in qs.questions}
    if missing:
        qs.warnings.append(f"no question for {', '.join(sorted(missing))}")
    return qs
