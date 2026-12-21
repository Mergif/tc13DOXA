"""Evidence board: for each contested criterion, what we really know (interview evaluations + CV items), and each
side's argument split into claims checked against that evidence. Code gathers the evidence and attaches quotes;
the LLM only reads and cites ids; invented ids are dropped and unsupported claims are said to be so."""
import re
from dataclasses import dataclass, field
from typing import Literal

from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from pydantic import Field

from app import llm
from app.assistant.backend import BackendPort
from app.cv.text import has_word, keywords, plain
from app.llm import tokens_used
from app.request_assistant.schema import Requirement
from app.security import wrap_untrusted

from . import fairness
from .case import DecisionCase, contested, focus_requirements
from .prompt import BOARD_SYSTEM, BOARD_USER

CV_ITEMS_PER_CRITERION = 3
TIMEOUT = 120
SCORE_WORDS = {1: "insuffisant", 2: "en dessous", 3: "conforme", 4: "au-dessus"}


def structured_llm(schema, temperature: float):
    """Tests replace this function with a fake."""
    return llm.structured_llm(schema, temperature=temperature, timeout=TIMEOUT)


class CriterionView(llm.LLMOutput):
    requirement_id: str
    summary: str
    evidence_ids: list[str] = Field(default_factory=list)


class Claim(llm.LLMOutput):
    side: Literal["hr", "manager"]
    claim: str
    requirement_id: str = "none"
    support: Literal["supported", "contradicted", "mixed", "no_evidence"] = "no_evidence"
    evidence_ids: list[str] = Field(default_factory=list)


class BoardOutput(llm.LLMOutput):
    criteria: list[CriterionView] = Field(description="One per contested requirement id.")
    claims: list[Claim] = Field(default_factory=list, description="Each side's argument split into claims.")


@dataclass
class Evidence:
    id: str
    source: str            # "request" (the approved request), "evaluation" or "cv"
    requirement_id: str
    text: str              # evaluation: "score 2/4 (en dessous) - comment - evaluator"; cv: the item
    quote: str = ""        # exact CV words (code-attached)
    score: int = 0


def gather(backend: BackendPort, case: DecisionCase, reqs: list[Requirement], focus: list[str]) -> dict[str, list[Evidence]]:
    evs = {e.id: e.name for e in backend.list_evaluators()}
    evaluations = backend.list_evaluations(case.job_id, case.cv_id)
    items = backend.cv_items([case.cv_id]).get(case.cv_id, [])
    by_id = {q.id: q for q in reqs}
    out = {}
    for rid in focus:
        ev = [Evidence(e.id, "evaluation", rid,
                       f"note {e.score}/4 ({SCORE_WORDS.get(e.score, '')}) - {e.comment} - {evs.get(e.evaluator_id, e.evaluator_id)}",
                       score=e.score)
              for e in evaluations if e.requirement_id == rid]
        words = keywords(by_id[rid].label)
        cv = [Evidence(it["item_id"], "cv", rid, it["text"], it["quote"]) for it in items
              if any(has_word(w, plain(f"{it['text']} {it['quote']}")) for w in words)][:CV_ITEMS_PER_CRITERION]
        out[rid] = [_from_request(by_id[rid])] + ev + cv
    return out


LEVEL_WORDS = {"MUST_HAVE": "indispensable dès le premier jour", "TEACHABLE": "peut s'apprendre après l'embauche",
               "NICE_TO_HAVE": "un plus, non bloquant"}


def _from_request(q: Requirement) -> Evidence:
    """What both sides approved at step 2: the level of the requirement is evidence too."""
    learn = f", apprentissage estimé : {q.learn_time}" if q.learn_time else ""
    return Evidence(f"REQ-{q.id}", "request", q.id,
                    f"Demande approuvée : {q.level.value} ({LEVEL_WORDS[q.level.value]}{learn}). Raison : {q.reason}")


def criteria_text(reqs: list[Requirement], evidence: dict[str, list[Evidence]]) -> str:
    by_id = {q.id: q for q in reqs}
    blocks = []
    for rid, items in evidence.items():
        q = by_id[rid]
        lines = "\n".join(f"  [{e.id}] ({e.source}) {e.text}" for e in items) or "  (no evidence)"
        blocks.append(f"- {rid} [{q.level.value}] {q.label} (why: {q.reason})\n" + wrap_untrusted("evidence", lines))
    return "\n".join(blocks)


def other_text(reqs: list[Requirement], focus: list[str], evidence: dict[str, list[Evidence]]) -> str:
    """The requirements both sides agree on, with their evaluations: claims may be about them too."""
    blocks = []
    for q in reqs:
        if q.id in focus:
            continue
        lines = "\n".join(f"  [{e.id}] ({e.source}) {e.text}" for e in evidence.get(q.id, [])) or "  (no evidence)"
        blocks.append(f"- {q.id} [{q.level.value}] {q.label}\n" + wrap_untrusted("evidence", lines))
    return "\n".join(blocks) or "(none)"


_CITED = re.compile(r"\[([A-Za-z0-9_\-]+)\]")


@dataclass
class Board:
    ratings: list[dict]
    focus: list[str]
    evidence: dict[str, list[dict]]
    criteria: list[dict]
    claims: list[dict]
    flags: dict[str, list[dict]]
    tokens: int = 0
    warnings: list[str] = field(default_factory=list)


def build(backend: BackendPort, case: DecisionCase, reqs: list[Requirement], language: str = "fr") -> Board:
    focus = focus_requirements(case, reqs)
    evidence = gather(backend, case, reqs, focus)
    others = gather(backend, case, reqs, [q.id for q in reqs if q.id not in focus])
    others = {rid: [e for e in items if e.source in ("request", "evaluation")] for rid, items in others.items()}
    known = {e.id for group in (evidence, others) for items in group.values() for e in items}
    hr, mg = case.votes["hr"], case.votes["manager"]
    lang = "French" if language == "fr" else "English"
    prompt = ChatPromptTemplate.from_messages([SystemMessage(BOARD_SYSTEM.replace("{language}", lang)),
                                               ("human", BOARD_USER)])
    res = llm.structured_chain(prompt, structured_llm(BoardOutput, 0.1)).invoke({
        "criteria": criteria_text(reqs, evidence),
        "others": other_text(reqs, focus, others),
        "hr_decision": hr.decision, "hr_argument": wrap_untrusted("hr_argument", hr.argument or "(none)"),
        "manager_decision": mg.decision, "manager_argument": wrap_untrusted("manager_argument", mg.argument or "(none)"),
    })
    out: BoardOutput = res["parsed"]
    board = Board(contested(case, reqs), focus,
                  {rid: [vars(e) for e in items] for rid, items in {**evidence, **others}.items()},
                  [], [], {}, tokens_used(res["raw"]))
    req_ids = {q.id for q in reqs}

    for c in out.criteria:
        if c.requirement_id not in focus:
            board.warnings.append(f"summary for non-contested {c.requirement_id!r} dropped")
            continue
        cited = list(dict.fromkeys([*c.evidence_ids, *_CITED.findall(c.summary)]))  # some models cite inline
        board.criteria.append({"requirement_id": c.requirement_id, "summary": c.summary.strip(),
                               "evidence_ids": [i for i in cited if i in known]})
    for cl in out.claims:
        ids = [i for i in cl.evidence_ids if i in known]
        support = cl.support if ids or cl.support == "no_evidence" else "no_evidence"
        if len(ids) < len(cl.evidence_ids):
            board.warnings.append(f"invented evidence ids dropped from a claim of {cl.side}")
        off = cl.requirement_id not in req_ids
        board.claims.append({"side": cl.side, "claim": cl.claim.strip(), "requirement_id": None if off else cl.requirement_id,
                             "off_criteria": off, "support": support, "evidence_ids": ids})
    missing = set(focus) - {c["requirement_id"] for c in board.criteria}
    if missing:
        board.warnings.append(f"no summary for {', '.join(sorted(missing))}")

    for side, vote in (("hr", hr), ("manager", mg)):     # code check, whatever the LLM said
        board.flags[side] = [{**f, "message": fairness.message(f, language)} for f in fairness.flags(vote.argument)]
    return board
