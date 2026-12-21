"""Shape of a hiring request + the completeness check (pure code, no AI).

Fixed skeleton, flexible lists: the keys never change, the content does.
"""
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


# Words that are not requirements. Extend this list freely (French + English).
VAGUE_WORDS = [
    "versatile", "polyvalent", "dynamic", "dynamique", "good level", "bon niveau",
    "strong", "motivated", "motivé", "team player", "flexible", "etc", "autonomous",
    "passionate", "passionné", "good knowledge", "bonne connaissance",
]


def _vague(text: str) -> bool:
    t = text.lower()
    return any(w in t for w in VAGUE_WORDS)


def missing_fields(d: JobRequest) -> list[str]:
    """What still prevents this request from being sent to HR. Empty list = ready."""
    m: list[str] = []

    if not d.title.strip():
        m.append("title")
    elif _vague(d.title):
        m.append(f"title is vague ('{d.title}'): make it a concrete job title")
    if not d.reason.strip():
        m.append("reason for hiring")
    if not d.positions:
        m.append("number of positions and where")
    if not d.deadline.strip():
        m.append("deadline / desired start")
    if not d.responsibilities:
        m.append("at least one responsibility")

    if not any(r.level == Level.MUST_HAVE for r in d.requirements):
        m.append("at least one MUST_HAVE requirement")

    for r in d.requirements:
        if len(r.reason.strip()) < 5:
            m.append(f"requirement {r.id} ('{r.label}') has no real reason")
        if _vague(r.label):
            m.append(f"requirement {r.id} is vague ('{r.label}'): make it concrete")
        if r.level == Level.TEACHABLE and not (r.learn_time or "").strip():
            m.append(f"requirement {r.id} ('{r.label}') is TEACHABLE but has no learn_time")

    if not d.learnable_discussed:
        m.append("ask what can be learned after hiring (then set learnable_discussed=true)")

    return m
