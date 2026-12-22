"""Who is best placed to assess this rubric? Pure code: embeddings come in as a similarity function.

For each assessor:
  match(criterion)  0..1  best match between the criterion and what the assessor knows: their declared skills,
                          languages, description, and the criteria they already scored in past evaluations.
                          An exact keyword match (with FR/EN synonyms) counts 1.0; otherwise the embedding
                          similarity is mapped linearly from sim_floor (0) to sim_full (1).
  coverage          = sum(weight * match) / sum(weight)                 (rubric weights)
  history           = experience on similar evaluations, recency-weighted (half-life), saturating to 1,
                      reduced for late submissions. Agreement with the final decision is NOT used (it would
                      reward conformity).
  load              = upcoming interviews this week / load_full_week, capped at 1
  score             = coverage*w_c + history*w_h + (1-load)*w_l   (no history: w_h moves to coverage)

Panels: one assessor when one covers >= single_coverage of the weight; otherwise the pairs (then triples)
that raise the weighted coverage, ranked by the same formula on the panel (best match per criterion).
"""
import math
from dataclasses import dataclass, field
from datetime import datetime
from itertools import combinations
from typing import Callable, Optional

from app.assistant.scheduler import norm_words

from .config import Weights

COVERED = 0.5          # a criterion counts as "covered" by someone from this match on (explanations, uncovered list)
MAX_PANELS = 8


@dataclass
class Criterion:
    name: str
    weight: float
    description: str = ""

    @property
    def text(self) -> str:
        return f"{self.name}. {self.description}".strip(". ") if self.description else self.name


@dataclass
class PastEvaluation:
    criteria: list[str]
    department: str = ""
    submitted_at: Optional[datetime] = None
    late: bool = False


@dataclass
class Assessor:
    id: str
    name: str
    department: str = ""
    upcoming_load: int = 0                                      # interviews in the next 7 days
    knowledge: list[str] = field(default_factory=list)         # declared skills, languages, description
    history: list[PastEvaluation] = field(default_factory=list)


@dataclass
class AssessorScore:
    id: str
    name: str
    matches: list[float]                 # one per criterion, same order
    coverage: float
    history: float
    load: float
    score: float
    has_history: bool
    similar_evaluations: int
    upcoming: int = 0                    # interviews in the next 7 days


@dataclass
class Panel:
    members: list[AssessorScore]
    matches: list[float]
    coverage: float
    score: float

    @property
    def ids(self) -> list[str]:
        return [m.id for m in self.members]


Similarity = Callable[[int, str], float]   # (criterion index, text) -> cosine similarity


def keyword_match(criterion: Criterion, text: str) -> bool:
    """All words of a short skill appear in the criterion name/description ("Excel" in "Maîtrise d'Excel")."""
    words = norm_words(text)
    return bool(words) and len(words) <= 4 and words <= norm_words(criterion.text)


def match(criteria: list[Criterion], i: int, text: str, sim: Similarity, w: Weights) -> float:
    if keyword_match(criteria[i], text):
        return 1.0
    span = max(w.sim_full - w.sim_floor, 1e-6)
    return min(1.0, max(0.0, (sim(i, text) - w.sim_floor) / span))


def weighted(criteria: list[Criterion], matches: list[float]) -> float:
    total = sum(c.weight for c in criteria) or 1.0
    return sum(c.weight * m for c, m in zip(criteria, matches)) / total


def _decay(when: Optional[datetime], now: datetime, half_life_days: float) -> float:
    if when is None:
        return 0.5
    age = max((now - when).total_seconds() / 86400, 0.0)
    return 0.5 ** (age / max(half_life_days, 1.0))


def score_assessor(a: Assessor, criteria: list[Criterion], sim: Similarity, now: datetime, job_department: str,
                   w: Weights) -> AssessorScore:
    past_criteria = list(dict.fromkeys(c for e in a.history for c in e.criteria))
    texts = list(dict.fromkeys([*a.knowledge, *past_criteria]))
    cache: dict[tuple[int, str], float] = {}

    def m(i: int, text: str) -> float:
        if (i, text) not in cache:
            cache[(i, text)] = match(criteria, i, text, sim, w)
        return cache[(i, text)]

    matches = [max((m(i, t) for t in texts), default=0.0) for i in range(len(criteria))]
    coverage = weighted(criteria, matches)

    experience, similar = 0.0, 0
    dept = job_department.strip().lower()
    for e in a.history:
        relevance = weighted(criteria, [max((m(i, c) for c in e.criteria), default=0.0) for i in range(len(criteria))])
        if dept and e.department.strip().lower() == dept:
            relevance = max(relevance, 0.5)
        if relevance >= COVERED:
            similar += 1
        experience += relevance * _decay(e.submitted_at, now, w.history_half_life_days)
    history = 1 - math.exp(-experience / max(w.history_saturation, 1e-6))
    if a.history:
        history *= 1 - w.late_penalty * sum(e.late for e in a.history) / len(a.history)
    load = min(a.upcoming_load / max(w.load_full_week, 1), 1.0)
    has_history = bool(a.history)
    return AssessorScore(a.id, a.name, matches, coverage, history, load,
                         _combine(coverage, history, load, has_history, w), has_history, similar, a.upcoming_load)


def _combine(coverage: float, history: float, load: float, has_history: bool, w: Weights) -> float:
    if has_history:
        return coverage * w.coverage + history * w.history + (1 - load) * w.load
    return coverage * (w.coverage + w.history) + (1 - load) * w.load


def rank(assessors: list[Assessor], criteria: list[Criterion], sim: Similarity, now: datetime,
         job_department: str = "", w: Optional[Weights] = None) -> list[AssessorScore]:
    w = w or Weights()
    scores = [score_assessor(a, criteria, sim, now, job_department, w) for a in assessors]
    return sorted(scores, key=lambda s: (-s.score, s.name, s.id))


def panel_of(members: tuple[AssessorScore, ...], criteria: list[Criterion], w: Weights) -> Panel:
    matches = [max(s.matches[i] for s in members) for i in range(len(criteria))]
    coverage = weighted(criteria, matches)
    n = len(members)
    history = sum(s.history for s in members) / n
    load = sum(s.load for s in members) / n
    return Panel(list(members), matches, coverage,
                 _combine(coverage, history, load, any(s.has_history for s in members), w))


def panels(scores: list[AssessorScore], criteria: list[Criterion], w: Optional[Weights] = None,
           limit: int = MAX_PANELS) -> list[Panel]:
    """Candidate panels in preference order (best first)."""
    w = w or Weights()
    if not scores:
        return []
    singles = [panel_of((s,), criteria, w) for s in scores]
    singles.sort(key=lambda p: (-p.score, p.ids))
    good = [p for p in singles if p.coverage >= w.single_coverage]
    if good:
        return (good + [p for p in singles if p.coverage < w.single_coverage])[:limit]

    best_single = max(p.coverage for p in singles)
    pool = scores[:10]
    larger: list[Panel] = []
    for size in range(2, max(w.max_panel, 1) + 1):
        for combo in combinations(pool if size == 2 else pool[:8], size):
            p = panel_of(combo, criteria, w)
            # every member must add at least `min_gain` of the weight the others do not cover
            if all(panel_of(tuple(x for x in combo if x is not s), criteria, w).coverage <= p.coverage - w.min_gain
                   for s in combo) and p.coverage > best_single + 1e-9:
                larger.append(p)
        if any(p.coverage >= w.single_coverage for p in larger):
            break
    larger.sort(key=lambda p: (-p.score, len(p.members), p.ids))
    return (larger + singles)[:limit]
