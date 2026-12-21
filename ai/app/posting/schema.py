"""Shape of a job posting + everything decided by code (no AI): grouping, terms, full text, guard, completeness.

Split of work:
  - the LLM writes the WORDING (title, summary, missions, one line per requirement id, how to apply);
  - code decides the CONTENT: which requirements exist and in which group (from the approved request),
    locations, terms of employment, the company paragraph, the final text, and what is still missing.
"""
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.request_assistant.schema import JobRequest, Level, _vague

from .catalog import COMPANY_BLURB

Lang = Literal["fr", "en"]


class Terms(BaseModel):
    """Terms of employment, given by the recruiter. Never invented by the AI: empty = placeholder."""
    contract_type: str = ""   # e.g. CDI, CDD 12 mois
    salary_range: str = ""    # e.g. 80 000 - 100 000 DA brut
    work_mode: str = ""       # on-site / hybrid / remote
    start_date: str = ""      # falls back to the request's deadline


TERM_LABELS = {
    "fr": {"contract_type": "type de contrat", "salary_range": "salaire", "work_mode": "mode de travail", "start_date": "date de prise de poste"},
    "en": {"contract_type": "contract type", "salary_range": "salary", "work_mode": "work mode", "start_date": "start date"},
}
PLACEHOLDER = {"fr": "[À compléter : {}]", "en": "[To complete: {}]"}


class RequirementLine(BaseModel):
    id: str                          # q1, q2... from the approved request
    text: str                        # wording written for candidates
    learn_time: Optional[str] = None # filled by code for "we'll train you" lines


class JobPosting(BaseModel):
    language: Lang = "fr"
    title: str = ""
    company: str = ""
    summary: str = ""
    responsibilities: list[str] = Field(default_factory=list)
    required: list[RequirementLine] = Field(default_factory=list)   # MUST_HAVE
    trainable: list[RequirementLine] = Field(default_factory=list)  # TEACHABLE ("we'll train you")
    bonus: list[RequirementLine] = Field(default_factory=list)      # NICE_TO_HAVE
    locations: list[str] = Field(default_factory=list)
    terms: Terms = Field(default_factory=Terms)                     # as given (empty fields stay empty)
    how_to_apply: str = ""
    full_text: str = ""                                             # rendered by code from the fields above


# ---------------- building the posting (pure code) ----------------

def render_locations(request: JobRequest, lang: Lang) -> list[str]:
    word = ("poste", "postes") if lang == "fr" else ("position", "positions")
    return [f"{p.city} ({p.count} {word[0] if p.count == 1 else word[1]})" for p in request.positions]


def effective_terms(terms: Terms, request: JobRequest) -> Terms:
    """The terms shown in the text: the start date falls back to the request's deadline."""
    t = terms.model_copy()
    if not t.start_date.strip() and request.deadline.strip():
        t.start_date = request.deadline
    return t


def missing_terms(terms: Terms) -> list[str]:
    return [name for name, value in terms.model_dump().items() if not str(value).strip()]


def guard_requirement_lines(request: JobRequest, lines: list[RequirementLine]) -> tuple:
    """Keep only lines whose id exists in the request; put back any MUST_HAVE the model left out.
    Returns (lines_in_request_order, dropped_ids, restored_ids)."""
    by_id = {q.id: q for q in request.requirements}
    written: dict[str, RequirementLine] = {}
    dropped: list[str] = []
    for line in lines:
        if line.id in by_id and line.id not in written and line.text.strip():
            written[line.id] = line
        else:
            dropped.append(line.id)

    result, restored = [], []
    for q in request.requirements:  # request order
        if q.id in written:
            result.append(written[q.id])
        elif q.level == Level.MUST_HAVE:
            result.append(RequirementLine(id=q.id, text=q.label))
            restored.append(q.id)
    return result, dropped, restored


def group_lines(request: JobRequest, lines: list[RequirementLine]) -> dict:
    """Group by the level decided in the approved request (never by the model)."""
    by_id = {q.id: q for q in request.requirements}
    groups = {"required": [], "trainable": [], "bonus": []}
    for line in lines:
        q = by_id[line.id]
        if q.level == Level.MUST_HAVE:
            groups["required"].append(line)
        elif q.level == Level.TEACHABLE:
            groups["trainable"].append(line.model_copy(update={"learn_time": q.learn_time}))
        else:
            groups["bonus"].append(line)
    return groups


def render_full_text(p: JobPosting, shown_terms: Terms) -> str:
    fr = p.language == "fr"
    labels = TERM_LABELS[p.language]
    ph = PLACEHOLDER[p.language]

    def bullets(items):
        return "\n".join(f"- {x}" for x in items)

    def req_bullets(lines, with_time=False):
        out = []
        for line in lines:
            if with_time and line.learn_time:
                out.append(f"- {line.text} (formation : {line.learn_time})" if fr else f"- {line.text} (training: {line.learn_time})")
            else:
                out.append(f"- {line.text}")
        return "\n".join(out)

    terms_lines = []
    for name, label in labels.items():
        value = getattr(shown_terms, name).strip() or ph.format(label)
        terms_lines.append(f"- {label.capitalize()} : {value}" if fr else f"- {label.capitalize()}: {value}")

    h = (lambda f, e: f if fr else e)
    parts = [p.title, p.company, p.summary]
    if p.responsibilities:
        parts.append(h("Vos missions", "Your responsibilities") + "\n" + bullets(p.responsibilities))
    if p.required:
        parts.append(h("Profil recherché", "What you need") + "\n" + req_bullets(p.required))
    if p.trainable:
        parts.append(h("Nous vous formerons", "We will train you") + "\n" + req_bullets(p.trainable, with_time=True))
    if p.bonus:
        parts.append(h("Un plus", "Nice to have") + "\n" + req_bullets(p.bonus))
    if p.locations:
        parts.append(h("Lieu(x)", "Location(s)") + "\n" + bullets(p.locations))
    parts.append(h("Conditions", "Terms") + "\n" + "\n".join(terms_lines))
    if p.how_to_apply:
        parts.append(h("Pour postuler", "How to apply") + "\n" + p.how_to_apply)
    return "\n\n".join(x.strip() for x in parts if x and x.strip())


def assemble_posting(request: JobRequest, terms: Terms, lang: Lang, title: str, summary: str,
                     responsibilities: list[str], lines: list[RequirementLine], how_to_apply: str) -> tuple:
    """Build the final posting from the model's wording + the request + the terms.
    Returns (posting, dropped_ids, restored_ids)."""
    kept, dropped, restored = guard_requirement_lines(request, lines)
    groups = group_lines(request, kept)
    posting = JobPosting(
        language=lang,
        title=title.strip() or request.title,
        company=COMPANY_BLURB[lang],
        summary=summary.strip(),
        responsibilities=[r.strip() for r in responsibilities if r.strip()],
        required=groups["required"], trainable=groups["trainable"], bonus=groups["bonus"],
        locations=render_locations(request, lang),
        terms=terms,
        how_to_apply=how_to_apply.strip(),
    )
    posting.full_text = render_full_text(posting, effective_terms(terms, request))
    return posting, dropped, restored


# ---------------- completeness (pure code) ----------------

def missing_posting(p: JobPosting, request: JobRequest) -> list[str]:
    """What still prevents sending this posting to HR. Empty list = ready."""
    m: list[str] = []
    for name in missing_terms(effective_terms(p.terms, request)):
        m.append(f"terms: {name} is missing (placeholder in the text)")
    present = {line.id for line in p.required}
    for q in request.requirements:
        if q.level == Level.MUST_HAVE and q.id not in present:
            m.append(f"must-have requirement {q.id} ('{q.label}') is not in the posting")
    if not p.locations:
        m.append("no location")
    if not p.how_to_apply.strip():
        m.append("no 'how to apply'")
    if not p.responsibilities:
        m.append("no responsibilities")
    if _vague(p.title):
        m.append(f"title is vague ('{p.title}')")
    for line in [*p.required, *p.trainable, *p.bonus]:
        if _vague(line.text):
            m.append(f"requirement {line.id} is worded vaguely ('{line.text}')")
    return m
