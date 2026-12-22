"""Turn a SuggestRequest + the stored profiles into ranked "panel + slot" options. No LLM, no tokens."""
from datetime import datetime, timedelta, timezone

from app import embeddings
from app.calendar_rules import local_zone

from . import explain, ranking, slots
from .config import DURATIONS, Rules, Weights
from .schema import CriterionCoverage, OptionOut, RankOut, SuggestRequest, SuggestResponse
from .store import parse_unavailable

Profiles = dict  # id -> (AssessorProfileRow, [(text, vector)]), from store.load_profiles


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))  # vectors are normalised: dot = cosine


def suggest(req: SuggestRequest, profiles: Profiles, weights: Weights | None = None,
            rules: Rules | None = None) -> SuggestResponse:
    weights, rules = weights or Weights(), rules or Rules()
    now = req.now or datetime.now(timezone.utc)
    warnings: list[str] = []
    criteria = [ranking.Criterion(c.name, c.weight, c.description) for c in req.criteria]

    # ---- embeddings: criteria as queries, profile pieces stored, past criteria embedded now (few, local)
    crit_vecs = [embeddings.embed_query(c.text) for c in criteria]
    vectors: dict[str, list[float]] = {}
    for _, pieces in profiles.values():
        vectors.update({t: v for t, v in pieces})
    past = sorted({c for a in req.assessors for e in a.history for c in e.criteria} - set(vectors))
    vectors.update(zip(past, embeddings.embed_passages(past)))

    def sim(i: int, text: str) -> float:
        v = vectors.get(text)
        return _dot(crit_vecs[i], v) if v is not None else 0.0

    # ---- ranking
    assessors = []
    for a in req.assessors:
        knowledge = [t for t, _ in profiles[a.id][1]] if a.id in profiles else []
        history = [ranking.PastEvaluation(e.criteria, e.department, e.submitted_at, e.late) for e in a.history]
        assessors.append(ranking.Assessor(a.id, a.name, a.department, a.upcoming_load, knowledge, history))
    no_profile = [a.name or a.id for a in req.assessors if a.id not in profiles]
    if no_profile:
        warnings.append(f"{len(no_profile)} assessor(s) without a profile, ranked on history only: "
                        + ", ".join(no_profile[:5]) + ("..." if len(no_profile) > 5 else ""))
    scores = ranking.rank(assessors, criteria, sim, now, req.job_department, weights)
    by_id = {s.id: s for s in scores}

    if req.fixed_panel:
        candidates = [ranking.panel_of(tuple(by_id[i] for i in req.fixed_panel), criteria, weights)]
    else:
        candidates = ranking.panels(scores, criteria, weights)

    # ---- slots: every panel member free (busy + buffer + daily cap + unavailability) and the candidate free
    calendars = {}
    for a in req.assessors:
        unavailable = parse_unavailable(profiles[a.id][0].unavailable) if a.id in profiles else []
        calendars[a.id] = slots.AssessorCalendar(a.id, [(b.start, b.end) for b in a.busy], unavailable)
    candidate_busy = [(b.start, b.end) for b in req.candidate_busy]
    duration = timedelta(minutes=req.duration_minutes or DURATIONS[req.interview_type])
    tz = local_zone(rules.timezone)

    options: list[OptionOut] = []
    used_days: set = set()
    for n, panel in enumerate(candidates):
        if len(options) >= req.k:
            break
        # the best panel may take two days; the others one each, so the evaluator also sees other juries
        per_panel = req.k if req.fixed_panel else (2 if n == 0 else 1)
        found = slots.panel_slots([calendars[i] for i in panel.ids], candidate_busy, duration, now, rules,
                                  k=min(per_panel, req.k - len(options)), skip_days=used_days)
        for start, end in found:
            used_days.add(start.astimezone(tz).date())
            options.append(_option(len(options) + 1, panel, criteria, start, end, req.language))
    if candidates and not options:
        warnings.append(f"no common free slot in the next {rules.horizon_days} working days for the suggested panels")
    if not candidates:
        warnings.append("no assessor to suggest")

    best = candidates[0] if candidates else None
    return SuggestResponse(
        options=options,
        ranking=[RankOut(id=s.id, name=s.name, score=round(s.score, 3), coverage=round(s.coverage, 3),
                         history=round(s.history, 3), load=round(s.load, 3), has_profile=s.id in profiles,
                         similar_evaluations=s.similar_evaluations) for s in scores[:10]],
        uncovered=[c.name for c in explain.uncovered(best, criteria)] if best else [c.name for c in criteria],
        warnings=warnings,
    )


def _option(rank: int, panel: ranking.Panel, criteria: list[ranking.Criterion], start: datetime, end: datetime,
            language: str) -> OptionOut:
    total = sum(c.weight for c in criteria) or 1.0
    return OptionOut(
        rank=rank, evaluator_ids=panel.ids, evaluator_names=[m.name for m in panel.members],
        starts_at=start, ends_at=end, score=round(panel.score, 3), coverage=round(panel.coverage, 3),
        criteria=[CriterionCoverage(criterion=c.name, weight=round(100 * c.weight / total, 1), match=round(m, 2),
                                    covered_by=[s.id for s in panel.members if s.matches[i] >= ranking.COVERED])
                  for i, (c, m) in enumerate(zip(criteria, panel.matches))],
        reason=explain.reason(panel, criteria, language),
    )
