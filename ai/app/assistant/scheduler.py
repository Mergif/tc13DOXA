"""Deterministic scheduling: the LLM never picks times or people, this code does.

Rules (Algeria):
  - working days Sunday..Thursday, slots 9:00 10:00 11:00 | 13:00 14:00 15:00 16:00, 45 min each
    (hourly slots of 45 min = 15 min break between two interviews of the same evaluator);
  - an evaluator does at most MAX_PER_DAY interviews a day;
  - a candidate has at most one interview per half-day;
  - no overlap with existing interviews or unavailability;
  - one evaluator covering every skill of the interview is preferred, else a pair covering them together;
  - the earliest valid slot wins.
"""
from datetime import date, datetime, time, timedelta
from itertools import combinations
from typing import Iterable, Optional

from app.cv.text import keywords, plain
from app.request_assistant.schema import Category, Requirement

from .models import Evaluator, Interview, InterviewType, PlannedInterview

WORKDAYS = {6, 0, 1, 2, 3}          # Python weekday(): Sunday=6, Monday=0 .. Thursday=3
SLOT_HOURS = (9, 10, 11, 13, 14, 15, 16)
DURATION = timedelta(minutes=45)
MAX_PER_DAY = 4
HORIZON_DAYS = 10                   # working days searched before giving up

SOFT = {Category.language, Category.soft_skill}


# ---------------- what to assess, and who can assess it ----------------

def interview_types(requirements: list[Requirement], language: str = "fr") -> list[InterviewType]:
    """Group requirements into interviews instead of one interview per skill:
    technical (skills, tools, experience...) and language/soft skills. Empty groups are dropped."""
    fr = language == "fr"
    tech = [q.id for q in requirements if q.category not in SOFT]
    soft = [q.id for q in requirements if q.category in SOFT]
    out = []
    if tech:
        out.append(InterviewType("technical", "Entretien technique" if fr else "Technical interview", tech))
    if soft:
        out.append(InterviewType("language_soft", "Langues et savoir-être" if fr else "Languages and soft skills", soft))
    return out


_SYNONYMS = {"anglais": "english", "francais": "french", "arabe": "arabic"}


def _norm_words(text: str) -> set[str]:
    return {_SYNONYMS.get(w, w) for w in keywords(text)}


def covers(evaluator: Evaluator, requirement: Requirement) -> bool:
    """The evaluator can assess the requirement if one of their skills is a word (or phrase) of its label."""
    label = _norm_words(requirement.label)
    for skill in evaluator.skills:
        words = _norm_words(skill)
        if words and words <= label:
            return True
    return False


def coverage(evaluators: Iterable[Evaluator], reqs: list[Requirement]) -> set[str]:
    return {q.id for q in reqs for e in evaluators if covers(e, q)}


def panels(evaluators: list[Evaluator], reqs: list[Requirement]) -> list[tuple[Evaluator, ...]]:
    """Possible juries in preference order: single evaluators covering everything, then pairs,
    then (if nobody can cover everything) the best partial singles."""
    need = {q.id for q in reqs}
    singles = [(e,) for e in evaluators if coverage([e], reqs) == need]
    pairs = [p for p in combinations(evaluators, 2)
             if coverage(p, reqs) == need and all(coverage([e], reqs) for e in p)
             and not any(coverage([e], reqs) == need for e in p)]
    if singles or pairs:
        return singles + pairs
    partial = sorted((e for e in evaluators if coverage([e], reqs)), key=lambda e: -len(coverage([e], reqs)))
    return [(e,) for e in partial]


# ---------------- calendar ----------------

def working_days(start: date, n: int = HORIZON_DAYS) -> list[date]:
    days, d = [], start
    while len(days) < n:
        if d.weekday() in WORKDAYS:
            days.append(d)
        d += timedelta(days=1)
    return days


def next_working_day(today: date) -> date:
    return working_days(today + timedelta(days=1), 1)[0]


def _overlaps(a0, a1, b0, b1) -> bool:
    return a0 < b1 and b0 < a1


def _half(dt: datetime) -> tuple:
    return dt.date(), dt.hour < 12


class Calendar:
    """Who is busy when: existing interviews + unavailability + what this plan already placed."""

    def __init__(self, evaluators: list[Evaluator], interviews: list[Interview]):
        self.unavailable = {e.id: list(e.unavailable) for e in evaluators}
        self.busy: dict[str, list[tuple[datetime, datetime]]] = {}
        self.cand_halves: dict[str, set] = {}
        for iv in interviews:
            if iv.status == "scheduled":
                self.book(iv.evaluator_ids, iv.cv_id, iv.start, iv.end)

    def book(self, evaluator_ids, cv_id, start, end):
        for e in evaluator_ids:
            self.busy.setdefault(e, []).append((start, end))
        self.cand_halves.setdefault(cv_id, set()).add(_half(start))

    def unbook(self, evaluator_ids, cv_id, start, end):
        for e in evaluator_ids:
            if (start, end) in self.busy.get(e, []):
                self.busy[e].remove((start, end))
        self.cand_halves.get(cv_id, set()).discard(_half(start))

    def why_not(self, evaluator_id: str, start: datetime, end: datetime) -> Optional[str]:
        """None if free, else the reason (shown to the recruiter)."""
        for u0, u1, reason in self.unavailable.get(evaluator_id, []):
            if _overlaps(start, end, u0, u1):
                return reason or "indisponible"
        busy = self.busy.get(evaluator_id, [])
        if any(_overlaps(start, end, b0, b1) for b0, b1 in busy):
            return "déjà occupé(e) sur ce créneau"
        if sum(1 for b0, _ in busy if b0.date() == start.date()) >= MAX_PER_DAY:
            return f"déjà {MAX_PER_DAY} entretiens ce jour-là"
        return None

    def candidate_free(self, cv_id: str, start: datetime) -> bool:
        return _half(start) not in self.cand_halves.get(cv_id, set())


# ---------------- planning ----------------

def place(cal: Calendar, cv_id: str, itype: InterviewType, reqs: list[Requirement],
          evaluators: list[Evaluator], start_day: date, job_id: str, names: dict) -> PlannedInterview:
    """Earliest slot where the candidate is free and some panel is free. Books it in `cal`."""
    options = panels(evaluators, reqs)
    need = {q.id for q in reqs}
    planned = PlannedInterview(job_id, cv_id, itype.id, itype.name, itype.requirement_ids, None, None, [])
    if not options:
        planned.note = "aucun évaluateur qualifié pour ces compétences"
        return planned
    for day in working_days(start_day):
        for hour in SLOT_HOURS:
            start = datetime.combine(day, time(hour))
            end = start + DURATION
            if not cal.candidate_free(cv_id, start):
                continue
            for i, panel in enumerate(options):
                if any(cal.why_not(e.id, start, end) for e in panel):
                    continue
                notes = []
                if i > 0:  # explain why the preferred jury was not taken (before booking changes the answer)
                    blocked = [f"{names.get(e.id, e.id)} : {why}" for e in options[0]
                               if (why := cal.why_not(e.id, start, end))]
                    notes.append(f"{'; '.join(blocked)} -> remplacé(e) par "
                                 f"{' + '.join(names.get(e.id, e.id) for e in panel)}")
                cal.book([e.id for e in panel], cv_id, start, end)
                planned.start, planned.end, planned.evaluator_ids = start, end, [e.id for e in panel]
                missing = need - coverage(panel, reqs)
                if missing:
                    notes.append(f"compétences non couvertes par le jury : {', '.join(sorted(missing))}")
                planned.note = " | ".join(notes)
                return planned
    planned.note = f"aucun créneau libre sur {HORIZON_DAYS} jours ouvrés"
    return planned


def plan_job(job_id: str, requirements: list[Requirement], cv_ids: list[str], evaluators: list[Evaluator],
             interviews: list[Interview], start_day: date, language: str = "fr",
             exclude: Iterable[str] = ()) -> list[PlannedInterview]:
    """Every (candidate x interview type) not already scheduled, placed candidate by candidate."""
    excluded = set(exclude)
    pool = [e for e in evaluators if e.id not in excluded]
    names = {e.id: e.name for e in evaluators}
    cal = Calendar(evaluators, interviews)
    done = {(iv.cv_id, iv.type_id) for iv in interviews if iv.job_id == job_id and iv.status == "scheduled"}
    by_id = {q.id: q for q in requirements}
    out = []
    for cv_id in cv_ids:
        for itype in interview_types(requirements, language):
            if (cv_id, itype.id) in done:
                continue
            reqs = [by_id[i] for i in itype.requirement_ids]
            out.append(place(cal, cv_id, itype, reqs, pool, start_day, job_id, names))
    return out


def replan(affected: list[Interview], requirements_of: dict, evaluators: list[Evaluator],
           interviews: list[Interview], start_day: date, withdrawn: str) -> list[PlannedInterview]:
    """Move interviews of a withdrawn evaluator: same candidate and type, new slot/jury without them."""
    pool = [e for e in evaluators if e.id != withdrawn]
    names = {e.id: e.name for e in evaluators}
    cal = Calendar(evaluators, interviews)
    out = []
    for iv in affected:
        cal.unbook(iv.evaluator_ids, iv.cv_id, iv.start, iv.end)
        reqs = [q for q in requirements_of[iv.job_id] if q.id in iv.requirement_ids]
        itype = InterviewType(iv.type_id, iv.type_name, iv.requirement_ids)
        # keep the same slot if a replacement is free then, otherwise the earliest later slot
        same = _same_slot(cal, iv, reqs, pool)
        if same:
            cal.book([e.id for e in same], iv.cv_id, iv.start, iv.end)
            p = PlannedInterview(iv.job_id, iv.cv_id, iv.type_id, iv.type_name, iv.requirement_ids,
                                 iv.start, iv.end, [e.id for e in same], "même créneau, nouveau jury")
        else:
            p = place(cal, iv.cv_id, itype, reqs, pool, max(start_day, iv.start.date()), iv.job_id, names)
        p.replaces = iv.id
        out.append(p)
    return out


def _same_slot(cal: Calendar, iv: Interview, reqs, pool):
    if not cal.candidate_free(iv.cv_id, iv.start):
        return None
    for panel in panels(pool, reqs):
        if coverage(panel, reqs) == {q.id for q in reqs} and not any(cal.why_not(e.id, iv.start, iv.end) for e in panel):
            return panel
    return None


def conflicts(plan: list[PlannedInterview], evaluators: list[Evaluator], interviews: list[Interview]) -> list[str]:
    """Re-check a proposal at confirm time: the calendar may have changed since it was computed."""
    replaced = {p.replaces for p in plan if p.replaces}
    cal = Calendar(evaluators, [iv for iv in interviews if iv.id not in replaced])
    problems = []
    for p in plan:
        if p.start is None:
            continue
        if not cal.candidate_free(p.cv_id, p.start):
            problems.append(f"{p.cv_id} already has an interview that half-day")
        for e in p.evaluator_ids:
            why = cal.why_not(e, p.start, p.end)
            if why:
                problems.append(f"{e} {p.start:%Y-%m-%d %H:%M}: {why}")
        cal.book(p.evaluator_ids, p.cv_id, p.start, p.end)
    return problems
