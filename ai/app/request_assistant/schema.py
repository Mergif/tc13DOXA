"""Shape of a hiring request + the completeness check (pure code, no AI).

Fixed skeleton, flexible lists: the keys never change, the content does.
"""
import re
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Level(str, Enum):
    MUST_HAVE = "MUST_HAVE"        # needed from day one
    TEACHABLE = "TEACHABLE"        # can be learned after hiring
    NICE_TO_HAVE = "NICE_TO_HAVE"  # a plus, not blocking


class Category(str, Enum):
    skill = "skill"
    tool = "tool"
    language = "language"
    experience = "experience"
    education = "education"
    certification = "certification"
    soft_skill = "soft_skill"
    other = "other"


class Position(BaseModel):
    city: str
    count: int = Field(ge=1)


class Responsibility(BaseModel):
    id: str            # r1, r2, ...
    text: str


class Requirement(BaseModel):
    id: str            # q1, q2, ... (reused later by the rubric and the posting)
    label: str
    category: Category = Category.other
    level: Level
    reason: str        # why it is needed / why it is teachable
    learn_time: Optional[str] = None   # only for TEACHABLE, e.g. "a few weeks"


class JobRequest(BaseModel):
    title: str = ""
    reason: str = ""                   # why we are hiring
    positions: list[Position] = Field(default_factory=list)
    deadline: str = ""
    responsibilities: list[Responsibility] = Field(default_factory=list)
    requirements: list[Requirement] = Field(default_factory=list)
    learnable_discussed: bool = False  # set true once "what can be learned after hiring?" was asked AND answered
    open_questions: list[str] = Field(default_factory=list)  # unresolved contradictions; must be empty to be ready


# Words that are not requirements. Extend this list freely (French + English).
# Matched as whole words/phrases, case-insensitive. "solid" is handled in _VAGUE_RE: vague unless "SOLID principles".
VAGUE_WORDS = [
    "versatile", "polyvalent", "dynamic", "dynamique", "good level", "bon niveau",
    "strong", "motivated", "motivé", "team player", "flexible", "etc", "autonomous",
    "passionate", "passionné", "good knowledge", "bonne connaissance",
    "comfortable", "à l'aise", "familiar", "familiarité", "notions", "some knowledge",
    "quelques connaissances", "basic knowledge", "des bases", "solide", "excellent", "proficient",
]

# Reasons that say nothing about WHY the job needs it.
# 1) Crediting the manager is never a reason, wherever it appears.
ATTRIBUTION_PHRASES = [
    "manager specified", "specified by the manager", "manager requested", "requested by the manager",
    "manager wants", "manager said", "manager asked", "asked by the manager", "as requested",
    "demandé par le manager", "exigé par le manager", "le manager veut", "selon le manager", "à la demande du manager",
]
# 2) Stock words only count as "no reason" in a very short reason ("Required.", "Très important").
STOCK_WORDS = [
    "required", "requirement", "needed", "necessary", "important", "must have", "mandatory", "essential",
    "nécessaire", "requis", "obligatoire", "indispensable", "essentiel",
]
SHORT_REASON_WORDS = 4

_VAGUE_PATTERNS = [re.escape(w) for w in VAGUE_WORDS] + [r"solid(?!\s+principles)"]
_VAGUE_RE = re.compile(r"(?<!\w)(" + "|".join(_VAGUE_PATTERNS) + r")(?!\w)", re.IGNORECASE)


def _norm(text: str) -> str:
    text = text.lower().replace("\u2019", "'")  # curly apostrophe -> straight
    return re.sub(r"\s+", " ", re.sub(r"[^\w' ]+", " ", text)).strip()


def _vague(text: str) -> bool:
    return bool(_VAGUE_RE.search(text.replace("\u2019", "'")))


def _generic_reason(reason: str, label: str) -> bool:
    """True if the reason is empty-ish, repeats the label, credits the manager, or is a stock word."""
    r = _norm(reason)
    if len(r) < 5 or r == _norm(label):
        return True
    if any(p in r for p in ATTRIBUTION_PHRASES):
        return True
    return len(r.split()) <= SHORT_REASON_WORDS and any(w in r for w in STOCK_WORDS)


def _words(text: str) -> set:
    return {w for w in re.findall(r"\w+", _norm(text).lower()) if len(w) >= 4}


def _reason_is_a_task(reason: str, responsibilities: list) -> bool:
    """The request's reason mostly repeats a responsibility: it says WHAT the person will do, not WHY hire now."""
    rw = _words(reason)
    if not rw:
        return False
    return any(len(rw & _words(r.text)) / len(rw) >= 0.6 for r in responsibilities)


def missing_fields(d: JobRequest) -> list[str]:
    """What still prevents this request from being sent to HR. Empty list = ready."""
    m: list[str] = []

    if not d.title.strip():
        m.append("title")
    elif _vague(d.title):
        m.append(f"title is vague ('{d.title}'): make it a concrete job title")
    if not d.reason.strip():
        m.append("reason for hiring")
    elif _reason_is_a_task(d.reason, d.responsibilities):
        m.append(f"the reason for hiring looks like a task ('{d.reason}'): ask WHY the job is needed now "
                 "(departure, growth, new contract...)")
    if not d.positions:
        m.append("number of positions and where")
    if not d.deadline.strip():
        m.append("deadline / desired start")
    if not d.responsibilities:
        m.append("at least one responsibility")

    if not any(r.level == Level.MUST_HAVE for r in d.requirements):
        m.append("at least one MUST_HAVE requirement")

    for r in d.requirements:
        if _generic_reason(r.reason, r.label):
            m.append(f"requirement {r.id} ('{r.label}') has no real reason (say why THIS job needs it)")
        if _vague(r.label):
            m.append(f"requirement {r.id} is vague ('{r.label}'): make it concrete")
        if r.level == Level.TEACHABLE and not (r.learn_time or "").strip():
            m.append(f"requirement {r.id} ('{r.label}') is TEACHABLE but has no learn_time")

    for q in d.open_questions:
        m.append(f"resolve open question: {q}")

    if not d.learnable_discussed:
        m.append("ask what can be learned after hiring (then set learnable_discussed=true)")

    return m
