"""Pre-screening (step 6): stage 1 ranks every applicant for free, stage 2 has the LLM judge the top N.

Code decides the suggestion from the judge's verdicts:
  every must-have met  -> shortlist
  a must-have not met  -> not_a_fit
  otherwise            -> to_review
The AI never rejects anyone: the recruiter decides, and edits the reason the backend stores.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Literal, Optional

from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable
from pydantic import BaseModel, Field, model_validator

from app import embeddings, llm
from app.llm import tokens_used
from app.request_assistant.schema import JobRequest, Level
from app.security import detect_injection_signals, format_warning, scrub_prompt_leak, wrap_untrusted

from .prompt import JUDGE_SYSTEM, JUDGE_USER
from .rank import PoolChunk, Ranked, rank_pool

Verdict = Literal["met", "partial", "not_met", "unclear"]
Suggestion = Literal["shortlist", "to_review", "not_a_fit"]
PARALLEL = 5
MAX_ITEMS = 30  # items shown to the judge per candidate (the most relevant ones + the headline)
TIMEOUT = 120   # the gateway slows down under load (e.g. during a bulk extraction)
NOTE_CHARS = 110
_PROMPT_MARKERS = (
    "You help Doxa's recruiter pre-screen ONE candidate",
    "WEIGH THE EVIDENCE",
)


def structured_llm(schema, temperature: float) -> Runnable:
    """Tests replace this function with a fake (see tests/conftest.py)."""
    return llm.structured_llm(schema, temperature=temperature, timeout=TIMEOUT)


# ---------------- judge output ----------------

class RequirementVerdict(llm.LLMOutput):
    requirement_id: str
    verdict: Verdict
    evidence_ids: list[str] = Field(default_factory=list)
    note: str = ""

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data):
        if isinstance(data, dict) and isinstance(data.get("verdict"), str):
            v = data["verdict"].strip().strip("'\"").lower().replace(" ", "_").replace("-", "_")
            data = {**data, "verdict": {"not met": "not_met", "notmet": "not_met"}.get(v, v)}
        return data


class JudgeOutput(llm.LLMOutput):
    """The judge's reading of one candidate."""

    verdicts: list[RequirementVerdict] = Field(description="One per requirement id.")
    summary: str = Field("", description="1-2 sentences for the recruiter: main strength and main gap for this job.")


def _prompt(language: str) -> ChatPromptTemplate:
    lang = "French" if language == "fr" else "English"
    return ChatPromptTemplate.from_messages([SystemMessage(content=JUDGE_SYSTEM.replace("{language}", lang)),
                                             ("human", JUDGE_USER)])


# ---------------- results ----------------

@dataclass
class CheckedVerdict:
    requirement_id: str
    label: str
    level: str
    verdict: str
    note: str
    evidence: list  # [{item_id, text, quote}] taken from OUR data, never written by the model


@dataclass
class ScreenedCandidate:
    cv_id: str
    rank: int
    score: float                               # stage 1
    best_evidence: dict                        # requirement id -> {item_id, text, quote, score} | None (stage 1)
    judged: bool = False
    verdicts: list = field(default_factory=list)
    suggestion: Optional[str] = None
    reason: str = ""                           # draft for the recruiter, editable
    summary: str = ""
    warnings: list = field(default_factory=list)


def requirements_text(req: JobRequest) -> str:
    lines = []
    for q in req.requirements:
        extra = f" (taught after hiring in {q.learn_time})" if q.level == Level.TEACHABLE and q.learn_time else ""
        lines.append(f"- {q.id} | {q.level.value} | {q.label}{extra}")
    return "\n".join(lines)


def items_text(chunks: list[PoolChunk], wanted: list[str]) -> str:
    by_id = {c.item_id: c for c in chunks}
    ids = [i for i in dict.fromkeys(["h0", *wanted]) if i in by_id][:MAX_ITEMS]
    return "\n".join(f"- {i} | {by_id[i].text}" for i in ids)


def check_verdicts(out: JudgeOutput, req: JobRequest, chunks: list[PoolChunk]) -> tuple:
    """Every requirement gets exactly one verdict; evidence ids must exist; 'met' without evidence becomes 'unclear'."""
    by_id = {c.item_id: c for c in chunks}
    given = {}
    for v in out.verdicts:
        given.setdefault(v.requirement_id, v)
    checked, warnings = [], []
    for q in req.requirements:
        v = given.get(q.id)
        if v is None:
            warnings.append(f"no verdict for {q.id} (set to unclear)")
            checked.append(CheckedVerdict(q.id, q.label, q.level.value, "unclear", "not assessed", []))
            continue
        unknown = [i for i in v.evidence_ids if i not in by_id]
        if unknown:
            warnings.append(f"{q.id}: unknown evidence ids {unknown} (ignored)")
        evidence = [{"item_id": i, "text": by_id[i].text, "quote": by_id[i].quote or by_id[i].text}
                    for i in dict.fromkeys(v.evidence_ids) if i in by_id]
        verdict = v.verdict
        if verdict in ("met", "partial") and not evidence:
            warnings.append(f"{q.id}: '{verdict}' without valid evidence (set to unclear)")
            verdict = "unclear"
        checked.append(CheckedVerdict(q.id, q.label, q.level.value, verdict, v.note.strip(), evidence))
    extra = sorted(set(given) - {q.id for q in req.requirements})
    if extra:
        warnings.append(f"verdicts for unknown requirements {extra} (ignored)")
    return checked, warnings


def suggest(verdicts: list) -> str:
    must = [v for v in verdicts if v.level == Level.MUST_HAVE.value]
    if any(v.verdict == "not_met" for v in must):
        return "not_a_fit"
    if all(v.verdict == "met" for v in must):
        return "shortlist"
    return "to_review"


_WORDS = {
    "fr": {"must": "Indispensables", "teach": "Formables", "nice": "Atouts", "met": "acquis", "partial": "partiel",
           "not_met": "absent", "unclear": "à vérifier", "shortlist": "À présélectionner", "to_review": "À examiner",
           "not_a_fit": "Ne correspond pas"},
    "en": {"must": "Must-haves", "teach": "Trainable", "nice": "Nice to have", "met": "met", "partial": "partial",
           "not_met": "missing", "unclear": "to check", "shortlist": "Shortlist", "to_review": "To review",
           "not_a_fit": "Not a fit"},
}


def _short(note: str) -> str:
    note = note.strip().rstrip(".")
    return note if len(note) <= NOTE_CHARS else note[:NOTE_CHARS].rsplit(" ", 1)[0] + "…"


def draft_reason(suggestion: str, verdicts: list, language: str) -> str:
    """The reason the recruiter starts from (and edits). Written by code from the checked verdicts."""
    w = _WORDS["fr" if language == "fr" else "en"]
    groups = [("must", Level.MUST_HAVE.value), ("teach", Level.TEACHABLE.value), ("nice", Level.NICE_TO_HAVE.value)]
    parts = [w[suggestion] + "."]
    for key, level in groups:
        vs = [v for v in verdicts if v.level == level]
        if vs:
            items = "; ".join(f"{v.label}: {w[v.verdict]}" + (f" ({_short(v.note)})" if v.note else "") for v in vs)
            parts.append(f"{w[key]} - {items}.")
    return " ".join(parts)


# ---------------- the two stages ----------------

def judge_one(req: JobRequest, chunks: list[PoolChunk], ranked: Ranked, language: str) -> tuple:
    wanted = [i for q in req.requirements for i in ranked.top_items.get(q.id, [])]
    wanted += [c.item_id for c in chunks if c.section == "languages"]  # cheap, and language requirements are common
    chain = llm.structured_chain(_prompt(language), structured_llm(JudgeOutput, 0.0))
    result = chain.invoke({
        "requirements": wrap_untrusted("requirements", requirements_text(req)),
        "items": wrap_untrusted("candidate_items", items_text(chunks, wanted)),
    })
    verdicts, warnings = check_verdicts(result["parsed"], req, chunks)
    scrubbed_verdicts = []
    for v in verdicts:
        note, n_warn = scrub_prompt_leak(v.note, language, _PROMPT_MARKERS)
        warnings.extend(n_warn)
        scrubbed_verdicts.append(CheckedVerdict(v.requirement_id, v.label, v.level, v.verdict, note, v.evidence))
    summary, s_warn = scrub_prompt_leak(result["parsed"].summary.strip(), language, _PROMPT_MARKERS)
    warnings.extend(s_warn)
    return scrubbed_verdicts, summary, warnings, tokens_used(result.get("raw"))


@dataclass
class ScreeningResult:
    candidates: list
    pool_size: int
    judged: int
    tokens: int


def screen(req: JobRequest, pool: list[PoolChunk], top_n: int = 30, judge_cv_ids: Optional[list] = None,
           language: str = "fr") -> ScreeningResult:
    """pool: every chunk of every applicant. judge_cv_ids: judge exactly these (the "screen more" button)."""
    vectors = {q.id: embeddings.embed_query(q.label) for q in req.requirements}
    ranked = rank_pool(pool, req.requirements, vectors)
    by_cv: dict[str, list] = {}
    for c in pool:
        by_cv.setdefault(c.cv_id, []).append(c)

    candidates = []
    for i, r in enumerate(ranked, 1):
        best = {qid: (None if e is None else {"item_id": e.item_id, "text": e.text, "quote": e.quote, "score": e.score})
                for qid, e in r.per_requirement.items()}
        cv_text = "\n".join(f"{c.text} {c.quote}" for c in by_cv[r.cv_id])
        sec_signals = detect_injection_signals(cv_text)
        sec_warnings = [format_warning(f"CV {r.cv_id}", sec_signals)] if sec_signals else []
        candidates.append(ScreenedCandidate(r.cv_id, i, r.score, best, warnings=sec_warnings))

    to_judge = [c for c in candidates if (c.cv_id in judge_cv_ids if judge_cv_ids is not None else c.rank <= top_n)]
    ranked_by_cv = {r.cv_id: r for r in ranked}
    tokens = 0

    def run(c: ScreenedCandidate):
        try:
            return c, judge_one(req, by_cv[c.cv_id], ranked_by_cv[c.cv_id], language), None
        except llm.LLMNotConfigured:
            raise
        except Exception as e:  # one failed candidate must not fail the whole screening
            return c, None, f"{type(e).__name__}: {e}"

    with ThreadPoolExecutor(PARALLEL) as ex:
        for c, out, err in ex.map(run, to_judge):
            if err:
                c.warnings.append(f"judge failed: {err[:200]}")
                continue
            verdicts, summary, warnings, t = out
            tokens += t
            c.judged, c.verdicts, c.summary = True, verdicts, summary
            c.warnings = list(dict.fromkeys([*c.warnings, *warnings]))
            c.suggestion = suggest(verdicts)
            c.reason = draft_reason(c.suggestion, verdicts, language)
    if not any(c.judged for c in to_judge) and to_judge:
        # every call failed: surface it as an LLM error instead of a silent half-result
        raise llm.LLMOutputError(to_judge[0].warnings[-1] if to_judge[0].warnings else "judge failed")
    return ScreeningResult(candidates, len(by_cv), sum(c.judged for c in to_judge), tokens)
