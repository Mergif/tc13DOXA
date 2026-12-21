"""Data the agent works on. The backend owns it; MockBackend keeps it in memory until the real API exists."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Optional

from app.request_assistant.schema import JobRequest

Role = Literal["hr", "evaluator_internal", "manager"]
SCHEDULERS = ("hr", "evaluator_internal")   # roles allowed to propose / confirm a schedule


@dataclass
class Evaluator:
    id: str
    name: str
    skills: list[str]                                   # matched against requirement labels (whole words)
    unavailable: list[tuple[datetime, datetime, str]] = field(default_factory=list)  # (start, end, reason)


@dataclass
class Job:
    id: str
    request: JobRequest                                 # the approved request: its requirements are what we assess
    shortlist: list[str]                                # cv ids, in the recruiter's order


@dataclass
class InterviewType:
    id: str                                             # "technical", "language_soft"
    name: str
    requirement_ids: list[str]


@dataclass
class Interview:
    id: str
    job_id: str
    cv_id: str
    type_id: str
    type_name: str
    start: datetime
    end: datetime
    evaluator_ids: list[str]
    requirement_ids: list[str]
    status: Literal["scheduled", "cancelled"] = "scheduled"


@dataclass
class PlannedInterview:
    """One line of a proposed schedule (not created yet)."""
    job_id: str
    cv_id: str
    type_id: str
    type_name: str
    requirement_ids: list[str]
    start: Optional[datetime]                           # None = no slot found in the horizon
    end: Optional[datetime]
    evaluator_ids: list[str]
    note: str = ""                                      # why not the preferred evaluator, uncovered skills...
    replaces: Optional[str] = None                      # interview id, for a reschedule


@dataclass
class Evaluation:
    """What an evaluator records after an interview (step 8): one score per requirement assessed.
    Format proposed by the AI team for the backend: {id, job_id, cv_id, interview_id, evaluator_id,
    requirement_id, score 1-4, comment}."""
    id: str
    job_id: str
    cv_id: str
    evaluator_id: str
    requirement_id: str
    score: int                                          # 1 insufficient, 2 below, 3 meets, 4 exceeds
    comment: str = ""
    interview_id: Optional[str] = None
