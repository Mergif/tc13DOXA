"""Free search over the CVs (the RAG example of the spec): "who worked on data analysis in banking?"

retrieve: hybrid search (vectors + keywords) over every chunk the caller may see (cv_ids = access rights)
group:    by CV, best candidates first
generate: ONE LLM call judges each candidate and answers, citing item ids; code attaches the CV's own quotes.
"""
from dataclasses import dataclass, field
from typing import Literal, Optional

from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable
from pydantic import BaseModel, Field, model_validator

from app import llm
from app.llm import tokens_used

from .prompt import SEARCH_SYSTEM, SEARCH_USER

Match = Literal["yes", "partial", "no"]
CHUNKS = 80          # chunks retrieved for the question
CANDIDATES = 8       # CVs shown to the LLM
ITEMS_PER_CV = 6     # their best items


def structured_llm(schema, temperature: float) -> Runnable:
    """Tests replace this function with a fake (see tests/conftest.py)."""
    return llm.structured_llm(schema, temperature=temperature, timeout=120)


class CandidateMatch(llm.LLMOutput):
    cv_id: str
    match: Match
    evidence_ids: list[str] = Field(default_factory=list)
    why: str = ""

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data):
        if isinstance(data, dict) and isinstance(data.get("match"), str):
            data = {**data, "match": data["match"].strip().strip("'\"").lower()}
        return data


class SearchOutput(llm.LLMOutput):
    """The answer to the recruiter's question."""

    candidates: list[CandidateMatch] = Field(description="One per candidate received.")
    answer: str = Field("", description="2-3 sentences answering the question overall.")


@dataclass
class Hit:
    cv_id: str
    match: str
    why: str
    evidence: list                     # [{item_id, text, quote}] from OUR data
    score: float                       # retrieval score (best chunk)


@dataclass
class SearchResult:
    answer: str
    hits: list                         # matches first (yes, partial), then the rest
    tokens: int
    warnings: list = field(default_factory=list)


def group_by_cv(chunks: list[dict], candidates: int = CANDIDATES, items: int = ITEMS_PER_CV) -> list[tuple]:
    """[(cv_id, best score, [chunks best first])], CVs ordered by the sum of their 3 best chunk scores."""
    by_cv: dict[str, list] = {}
    for c in sorted(chunks, key=lambda c: -c["score"]):
        by_cv.setdefault(c["cv_id"], []).append(c)
    ranked = sorted(by_cv.items(), key=lambda kv: -sum(c["score"] for c in kv[1][:3]))
    return [(cv, cs[0]["score"], cs[:items]) for cv, cs in ranked[:candidates]]


def candidates_text(groups: list[tuple]) -> str:
    blocks = []
    for cv, _, cs in groups:
        blocks.append(f"{cv}:\n" + "\n".join(f"  - {c['item_id']} | {c['text']}" for c in cs))
    return "\n".join(blocks)


def answer_question(question: str, chunks: list[dict], language: str = "fr") -> SearchResult:
    """chunks: the output of store.search_chunks for this question."""
    groups = group_by_cv(chunks)
    if not groups:
        empty = "Aucun CV ne correspond à cette recherche." if language == "fr" else "No CV matches this search."
        return SearchResult(empty, [], 0)
    lang = "French" if language == "fr" else "English"
    prompt = ChatPromptTemplate.from_messages([SystemMessage(content=SEARCH_SYSTEM.replace("{language}", lang)),
                                               ("human", SEARCH_USER)])
    chain = llm.structured_chain(prompt, structured_llm(SearchOutput, 0.0))
    result = chain.invoke({"question": question, "candidates": candidates_text(groups)})
    out: SearchOutput = result["parsed"]

    shown = {cv: (score, {c["item_id"]: c for c in cs}) for cv, score, cs in groups}
    judged = {}
    warnings = []
    for m in out.candidates:
        if m.cv_id not in shown:
            warnings.append(f"model answered about an unknown candidate '{m.cv_id}' (ignored)")
            continue
        judged.setdefault(m.cv_id, m)
    hits = []
    for cv, (score, items) in shown.items():
        m = judged.get(cv)
        if m is None:
            warnings.append(f"no judgement for {cv}")
            hits.append(Hit(cv, "no", "not assessed", [], score))
            continue
        evidence = [{"item_id": i, "text": items[i]["text"], "quote": items[i]["quote"] or items[i]["text"]}
                    for i in dict.fromkeys(m.evidence_ids) if i in items]
        match = m.match if evidence or m.match == "no" else "no"  # a match must be backed by an item we showed
        if match != m.match:
            warnings.append(f"{cv}: '{m.match}' without valid evidence (set to no)")
        hits.append(Hit(cv, match, m.why.strip(), evidence, score))
    order = {"yes": 0, "partial": 1, "no": 2}
    hits.sort(key=lambda h: (order[h.match], -h.score))
    return SearchResult(out.answer.strip(), hits, tokens_used(result.get("raw")), warnings)
