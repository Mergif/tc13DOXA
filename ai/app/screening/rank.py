"""Stage 1 of pre-screening: rank every applicant, free (local embeddings + code, no LLM).

For each requirement (q1, q2...) and each CV: the best chunk of that CV, scored as
    relevance (how close the chunk is to the requirement, compared to all chunks of the pool)
    x evidence weight (a 22-month job proves more than a 2-day training or a skill listed)
    + a bonus if the requirement's keywords are in the chunk.
Candidate score = weighted average over requirements: must-have x3, teachable x1, nice-to-have x0.5.
It only RANKS: nobody is rejected here. Stage 2 (the LLM judge) reads the top of the list.
"""
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from app.cv.text import has_word, keywords, plain
from app.request_assistant.schema import Level

# ---- evidence weights: the one table to tune ----
EXPERIENCE = {"job": 1.0, "freelance": 0.9, "internship": 0.7, "academic": 0.5, "club": 0.4, "volunteer": 0.4, "other": 0.5}
PROJECT = {"professional": 0.7, "hackathon": 0.55, "academic": 0.5, "personal": 0.5, "club": 0.4}
TRAINING = {"certification": 0.35, "bootcamp": 0.35, "course": 0.3, "online": 0.3, "workshop": 0.25}
LANGUAGE = {"native": 1.0, "fluent": 1.0, "professional": 0.85, "intermediate": 0.6, "basic": 0.3, "unknown": 0.5}
SECTION = {"education": 0.45, "skills": 0.25, "headline": 0.3}

LEVEL_WEIGHT = {Level.MUST_HAVE: 3.0, Level.TEACHABLE: 1.0, Level.NICE_TO_HAVE: 0.5}
KEYWORD_BONUS = 0.15


def evidence_weight(section: str, kind: str, months: Optional[int]) -> float:
    if section == "experiences":
        w = EXPERIENCE.get(kind, 0.5)
        # longer is stronger: 0.7 for one month, 1.0 from two years; unknown duration 0.85
        return w * (0.85 if not months else 0.7 + 0.3 * min(months, 24) / 24)
    if section == "projects":
        return PROJECT.get(kind, 0.5)
    if section == "trainings":
        return TRAINING.get(kind, 0.3)
    if section == "languages":
        return LANGUAGE.get(kind, 0.5)
    return SECTION.get(section, 0.3)


@dataclass
class PoolChunk:
    cv_id: str
    item_id: str
    section: str
    kind: str
    months: Optional[int]
    text: str
    quote: str
    embedding: list


@dataclass
class Evidence:
    item_id: str
    section: str
    kind: str
    text: str
    quote: str
    score: float


@dataclass
class Ranked:
    cv_id: str
    score: float
    per_requirement: dict = field(default_factory=dict)  # requirement id -> Evidence (best chunk) or None
    top_items: dict = field(default_factory=dict)        # requirement id -> [item ids], best first (for stage 2)


def rank_pool(chunks: list[PoolChunk], requirements: list, query_vectors: dict, top_items: int = 4) -> list[Ranked]:
    """requirements: the request's Requirement objects; query_vectors: requirement id -> embedding of its label."""
    if not chunks:
        return []
    matrix = np.asarray([c.embedding for c in chunks], dtype=np.float32)
    cv_ids = sorted({c.cv_id for c in chunks})
    weights = np.asarray([evidence_weight(c.section, c.kind, c.months) for c in chunks], dtype=np.float32)
    plains = [plain(f"{c.text} {c.quote}") for c in chunks]

    by_cv: dict[str, list] = {}
    for i, c in enumerate(chunks):
        by_cv.setdefault(c.cv_id, []).append(i)
    ranked = {cv: Ranked(cv, 0.0) for cv in cv_ids}
    totals = {cv: 0.0 for cv in cv_ids}
    weight_sum = sum(LEVEL_WEIGHT[q.level] for q in requirements) or 1.0

    for q in requirements:
        sims = matrix @ np.asarray(query_vectors[q.id], dtype=np.float32)
        # this embedding model scores everything 0.75-0.9: compare to the pool instead of using raw values
        floor, top = float(np.median(sims)), float(sims.max())
        relevance = np.clip((sims - floor) / max(top - floor, 1e-6), 0.0, 1.0)
        words = keywords(q.label)
        bonus = np.asarray([KEYWORD_BONUS * sum(has_word(w, p) for w in words) / len(words) if words else 0.0
                            for p in plains], dtype=np.float32)
        scores = relevance * weights + bonus * (relevance > 0)

        for cv, idx in by_cv.items():
            order = sorted(idx, key=lambda i: -scores[i])
            best = order[0]
            s = float(scores[best])
            c = chunks[best]
            ranked[cv].per_requirement[q.id] = Evidence(c.item_id, c.section, c.kind, c.text, c.quote, round(s, 3)) if s > 0 else None
            ranked[cv].top_items[q.id] = [chunks[i].item_id for i in order[:top_items] if scores[i] > 0]
            totals[cv] += LEVEL_WEIGHT[q.level] * min(s, 1.0)

    for cv in cv_ids:
        ranked[cv].score = round(totals[cv] / weight_sum, 4)
    return sorted(ranked.values(), key=lambda r: -r.score)
