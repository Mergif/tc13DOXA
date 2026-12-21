"""The decision case of one candidate: blind votes, the disagreement map and the rules of the game (pure code).

  voting --both agree--> agreed
     |--disagree--> disagreement --each side may revote once--> agreed
                         |--both pick the same option--> conditional_hire | runner_up (no hire) | targeted_test
  targeted_test --new evaluations, each side votes again--> agreed | no_agreement (= no hire, runner-up suggested)

Both must approve a hire: without agreement, the candidate is not hired.
"""
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Optional

from app.request_assistant.schema import Requirement

Side = Literal["hr", "manager"]
Decision = Literal["hire", "no_hire"]
Option = Literal["targeted_test", "conditional_hire", "runner_up"]
SIDES: tuple = ("hr", "manager")
PASS = 3                      # rating 1-4: 3 = meets the requirement


@dataclass
class Vote:
    user_id: str
    decision: Decision
    ratings: dict[str, int]   # requirement id -> 1..4
    argument: str
    at: datetime


@dataclass
class DecisionCase:
    job_id: str
    cv_id: str
    status: str = "voting"     # voting, disagreement, targeted_test, agreed, conditional_hire, runner_up, no_agreement
    votes: dict = field(default_factory=dict)            # side -> Vote (latest)
    revoted: set = field(default_factory=set)            # sides that used their revote in this round
    choices: dict = field(default_factory=dict)          # side -> Option
    outcome: Optional[str] = None                        # hire / hire_conditional / no_hire
    history: list = field(default_factory=list)          # audit trail: every vote and choice
    version: int = 0                                     # bumps on every change (invalidates cached AI output)
    cache: dict = field(default_factory=dict)
    meta: dict = field(default_factory=dict)             # pending scheduling action id...

    def log(self, side: str, what: str, detail: dict) -> None:
        self.history.append({"at": datetime.now().isoformat(timespec="seconds"), "side": side, "what": what, **detail})
        self.version += 1
        self.cache.clear()


class CaseError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def contested(case: DecisionCase, reqs: list[Requirement]) -> list[dict]:
    """Per requirement: both ratings and whether they disagree (opposite sides of the pass line, or 2+ apart)."""
    hr, mg = case.votes.get("hr"), case.votes.get("manager")
    out = []
    for q in reqs:
        a = hr.ratings.get(q.id) if hr else None
        b = mg.ratings.get(q.id) if mg else None
        if a is None or b is None:
            state = "not_rated"
        elif (a >= PASS) != (b >= PASS) or abs(a - b) >= 2:
            state = "contested"
        else:
            state = "agreed"
        out.append({"requirement_id": q.id, "label": q.label, "level": q.level.value, "hr": a, "manager": b,
                    "state": state})
    return out


def focus_requirements(case: DecisionCase, reqs: list[Requirement]) -> list[str]:
    """The criteria to work on: the contested ones; if the ratings agree but the decisions do not, the ones
    with the largest gap (the disagreement is in how much each criterion weighs)."""
    rows = contested(case, reqs)
    ids = [r["requirement_id"] for r in rows if r["state"] == "contested"]
    if ids:
        return ids
    gaps = [(abs(r["hr"] - r["manager"]), r["requirement_id"]) for r in rows if r["state"] != "not_rated"]
    top = max((g for g, _ in gaps), default=0)
    return [rid for g, rid in gaps if g == top and g > 0] or [r["requirement_id"] for r in rows]


class CaseStore:
    def __init__(self):
        self._cases: dict[tuple, DecisionCase] = {}
        self.lock = threading.RLock()

    def get(self, job_id: str, cv_id: str) -> DecisionCase:
        with self.lock:
            return self._cases.setdefault((job_id, cv_id), DecisionCase(job_id, cv_id))

    def vote(self, case: DecisionCase, side: str, vote: Vote) -> DecisionCase:
        with self.lock:
            if case.status in ("voting",):
                if side in case.votes:
                    raise CaseError(409, "already voted: wait for the other side")
            elif case.status in ("disagreement", "targeted_test"):
                if side in case.revoted:
                    raise CaseError(409, "you already changed your vote in this round")
                case.revoted.add(side)
            else:
                raise CaseError(409, f"the case is closed ({case.status})")
            case.votes[side] = vote
            case.log(side, "vote", {"decision": vote.decision, "ratings": vote.ratings, "argument": vote.argument})
            self._settle(case)
            return case

    def _settle(self, case: DecisionCase) -> None:
        if not all(s in case.votes for s in SIDES):
            return
        decisions = {case.votes[s].decision for s in SIDES}
        if len(decisions) == 1:
            case.status, case.outcome = "agreed", decisions.pop()
        elif case.status == "voting":
            case.status = "disagreement"
        elif case.status == "targeted_test" and case.revoted == set(SIDES):
            case.status, case.outcome = "no_agreement", "no_hire"   # both must approve a hire

    def choose(self, case: DecisionCase, side: str, option: str, available: list[str]) -> DecisionCase:
        with self.lock:
            if case.status != "disagreement":
                raise CaseError(409, f"options are for a disagreement (case is {case.status})")
            if option not in available:
                raise CaseError(422, f"option not available here: {option}")
            case.choices[side] = option
            case.log(side, "choose", {"option": option})
            if all(case.choices.get(s) == option for s in SIDES):
                case.choices = {}
                if option == "conditional_hire":
                    case.status, case.outcome = "conditional_hire", "hire_conditional"
                elif option == "runner_up":
                    case.status, case.outcome = "runner_up", "no_hire"
                else:                       # a new vote after the targeted interview, once per side
                    case.status, case.revoted = "targeted_test", set()
            return case


_store = CaseStore()


def get_cases() -> CaseStore:
    return _store


def reset_cases() -> None:
    global _store
    _store = CaseStore()
