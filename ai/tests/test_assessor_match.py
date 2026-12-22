"""Assessor suggestions (step 7): slot intersection for a panel, scoring, panels, reasons, the endpoint.
Pure code: a fake embedder, fake profiles, no database, no model download, no token."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import embeddings
from app.assessor_match import router as router_module
from app.assessor_match import ranking, slots
from app.assessor_match.config import Rules, Weights
from app.assessor_match.schema import SuggestRequest
from app.assessor_match.service import suggest
from app.main import app
from tests.test_store import WordHashEmbedder

ALG = timezone(timedelta(hours=1))
NOW = datetime(2027, 1, 3, 8, 0, tzinfo=ALG)          # Sunday 08:00 Algiers
MON = datetime(2027, 1, 4, tzinfo=ALG)                 # first day with 24 h notice -> Monday 9:00 is the first slot
RULES = Rules(timezone="Africa/Algiers")
W = Weights(sim_floor=0.80, sim_full=0.90)


def at(day: datetime, h: int, m: int = 0) -> datetime:
    return day.replace(hour=h, minute=m)


def first_slots(panel, cand=(), k=3, duration=45, **rules):
    r = Rules(**{**RULES.__dict__, **rules})
    return slots.panel_slots(panel, list(cand), timedelta(minutes=duration), NOW, r, k=k)


# ---------------------------------------------------------------- slots
def test_first_slot_respects_notice_and_working_hours():
    (start, end), = first_slots([slots.AssessorCalendar("a")], k=1)
    assert start == at(MON, 9) and end == at(MON, 9, 45)


def test_two_assessors_partially_overlapping_free_time():
    # a is busy 9:00-11:00, b is busy 11:00-12:00 -> first time both are free with a 15 min buffer: 13:00 (after lunch)
    a = slots.AssessorCalendar("a", busy=[(at(MON, 9), at(MON, 11))])
    b = slots.AssessorCalendar("b", busy=[(at(MON, 11), at(MON, 12))])
    (start, _), = first_slots([a, b], k=1)
    assert start == at(MON, 13)
    # alone, a would be free at 11:15 (buffer), b at 9:00
    assert first_slots([a], k=1)[0][0] == at(MON, 11, 15)
    assert first_slots([b], k=1)[0][0] == at(MON, 9)


def test_buffer_and_candidate_clash():
    a = slots.AssessorCalendar("a")
    cand = [(at(MON, 9), at(MON, 10))]
    assert first_slots([a], cand, k=1)[0][0] == at(MON, 10, 15)
    assert first_slots([a], cand, k=1, buffer_minutes=0)[0][0] == at(MON, 10)


def test_daily_cap_moves_to_next_day():
    busy = [(at(MON, h), at(MON, h, 45)) for h in (9, 10, 14, 15)]  # 4 interviews already on Monday
    a = slots.AssessorCalendar("a", busy=busy)
    assert first_slots([a], k=1)[0][0] == at(MON + timedelta(days=1), 9)
    assert slots.why_busy(a, at(MON, 16), at(MON, 16, 45), RULES) == "already 4 interviews that day"


def test_unavailability_blocks_the_whole_panel():
    a = slots.AssessorCalendar("a")
    b = slots.AssessorCalendar("b", unavailable=[(at(MON, 0), at(MON, 23, 59), "congé")])
    (start, _), = first_slots([a, b], k=1)
    assert start.astimezone(ALG).date() == (MON + timedelta(days=1)).date()
    assert slots.problems([a, b], [], at(MON, 9), at(MON, 9, 45), RULES) == ["b: unavailable: congé"]


def test_slots_are_on_different_days_and_skip_weekend():
    out = first_slots([slots.AssessorCalendar("a")], k=5)
    days = [s.astimezone(ALG).date() for s, _ in out]
    assert len(set(days)) == 5
    assert all(d.weekday() in {6, 0, 1, 2, 3} for d in days)       # no Friday / Saturday
    assert all(e.tzinfo == timezone.utc for _, e in out)


def test_lunch_and_end_of_day():
    a = slots.AssessorCalendar("a", busy=[(at(MON, 9), at(MON, 11, 30))])
    assert first_slots([a], k=1, duration=60)[0][0] == at(MON, 13)  # 11:45-12:45 would cross lunch
    late = slots.AssessorCalendar("a", busy=[(at(MON, 9), at(MON, 16, 30))])
    assert first_slots([late], k=1)[0][0].astimezone(ALG).date() != MON.date()


# ---------------------------------------------------------------- ranking
CRITERIA = [ranking.Criterion("Négociation commerciale", 50), ranking.Criterion("Excel", 30),
            ranking.Criterion("Anglais", 20)]


def no_sim(i, text):
    return 0.0


def test_keyword_match_with_synonyms_and_weighted_coverage():
    a = ranking.Assessor("a", "A", knowledge=["Excel", "English"])
    s = ranking.score_assessor(a, CRITERIA, no_sim, NOW, "", W)
    assert s.matches == [0.0, 1.0, 1.0] and s.coverage == pytest.approx(0.5)


def test_embedding_similarity_is_mapped_between_floor_and_full():
    sims = {(0, "Vente B2B"): 0.85}
    a = ranking.Assessor("a", "A", knowledge=["Vente B2B"])
    s = ranking.score_assessor(a, CRITERIA, lambda i, t: sims.get((i, t), 0.7), NOW, "", W)
    assert s.matches[0] == pytest.approx(0.5) and s.matches[1] == 0.0


def test_no_history_moves_history_weight_to_coverage():
    a = ranking.Assessor("a", "A", knowledge=["Négociation commerciale", "Excel", "Anglais"])
    s = ranking.score_assessor(a, CRITERIA, no_sim, NOW, "", W)
    assert s.score == pytest.approx(1.0 * (W.coverage + W.history) + 1.0 * W.load)


def test_history_recency_and_lateness():
    recent = [ranking.PastEvaluation(["Excel"], submitted_at=NOW - timedelta(days=10))] * 3
    old = [ranking.PastEvaluation(["Excel"], submitted_at=NOW - timedelta(days=720))] * 3
    late = [ranking.PastEvaluation(["Excel"], submitted_at=NOW - timedelta(days=10), late=True)] * 3
    crit = [ranking.Criterion("Excel", 100)]
    h = {k: ranking.score_assessor(ranking.Assessor(k, k, history=v), crit, no_sim, NOW, "", W).history
         for k, v in (("recent", recent), ("old", old), ("late", late))}
    assert h["recent"] > h["late"] > 0 and h["recent"] > h["old"]
    # a criterion scored before also counts as knowledge for coverage
    s = ranking.score_assessor(ranking.Assessor("r", "r", history=recent), crit, no_sim, NOW, "", W)
    assert s.coverage == 1.0 and s.similar_evaluations == 3


def test_same_department_counts_as_similar_experience():
    past = [ranking.PastEvaluation(["Comptabilité"], department="Finance", submitted_at=NOW)]
    s = ranking.score_assessor(ranking.Assessor("a", "A", history=past), CRITERIA, no_sim, NOW, "finance", W)
    assert s.similar_evaluations == 1 and s.history > 0


def test_load_lowers_the_score():
    k = ["Négociation commerciale", "Excel", "Anglais"]
    free = ranking.score_assessor(ranking.Assessor("a", "A", knowledge=k), CRITERIA, no_sim, NOW, "", W)
    busy = ranking.score_assessor(ranking.Assessor("b", "B", upcoming_load=10, knowledge=k), CRITERIA, no_sim, NOW, "", W)
    assert free.score - busy.score == pytest.approx(W.load)


def test_single_when_one_covers_80_percent_else_best_pair():
    full = ranking.Assessor("full", "Full", knowledge=["Négociation commerciale", "Excel"])   # 80 %
    nego = ranking.Assessor("nego", "Nego", knowledge=["Négociation commerciale"])          # 50 %
    tools = ranking.Assessor("tools", "Tools", knowledge=["Excel", "Anglais"])              # 50 %
    scores = ranking.rank([full, nego, tools], CRITERIA, no_sim, NOW, w=W)
    assert ranking.panels(scores, CRITERIA, W)[0].ids == ["full"]

    scores = ranking.rank([nego, tools], CRITERIA, no_sim, NOW, w=W)
    best = ranking.panels(scores, CRITERIA, W)[0]
    assert sorted(best.ids) == ["nego", "tools"] and best.coverage == pytest.approx(1.0)


def test_pair_members_must_each_add_coverage():
    nego = ranking.Assessor("nego", "Nego", knowledge=["Négociation commerciale"])
    nego2 = ranking.Assessor("nego2", "Nego2", knowledge=["Négociation commerciale"])
    scores = ranking.rank([nego, nego2], CRITERIA, no_sim, NOW, w=W)
    assert all(len(p.members) == 1 for p in ranking.panels(scores, CRITERIA, W))


def test_a_member_adding_almost_nothing_is_not_added():
    nego = ranking.Assessor("nego", "Nego", knowledge=["Négociation commerciale"])          # 50 %
    excel = ranking.Assessor("excel", "Excel", knowledge=["Excel"])                         # 30 %
    tiny = ranking.Assessor("tiny", "Tiny", knowledge=["Anglais technique"])
    crit = CRITERIA + [ranking.Criterion("Anglais technique", 3)]
    scores = ranking.rank([nego, excel, tiny], crit, no_sim, NOW, w=W)
    assert all("tiny" not in p.ids or len(p.members) == 1 for p in ranking.panels(scores, crit, W))


def test_panels_never_exceed_three():
    people = [ranking.Assessor(f"p{i}", f"P{i}", knowledge=[f"Skill{i}"]) for i in range(6)]
    crit = [ranking.Criterion(f"Skill{i}", 1) for i in range(6)]
    scores = ranking.rank(people, crit, no_sim, NOW, w=W)
    assert max(len(p.members) for p in ranking.panels(scores, crit, W)) == 3


# ---------------------------------------------------------------- service + endpoint
class FakeRow:
    def __init__(self, unavailable=()):
        self.unavailable = list(unavailable)


@pytest.fixture
def fake_embedder(monkeypatch):
    monkeypatch.setattr(embeddings, "get_embedder", lambda: WordHashEmbedder())


def profiles_for(**skills):
    emb = WordHashEmbedder()
    return {i: (FakeRow(), [(t, emb._vec(t)) for t in ks]) for i, ks in skills.items()}


def request(**extra):
    body = {
        "criteria": [{"name": "Négociation commerciale", "weight": 50}, {"name": "Excel", "weight": 30},
                     {"name": "Anglais", "weight": 20}],
        "assessors": [{"id": "a", "name": "Amine"}, {"id": "b", "name": "Lina"}, {"id": "c", "name": "Sara"}],
        "now": NOW.isoformat(), "language": "fr",
    }
    body.update(extra)
    return SuggestRequest.model_validate(body)


def test_suggest_returns_three_options_on_different_days(fake_embedder):
    profiles = profiles_for(a=["Négociation commerciale", "Excel", "Anglais"], b=["Excel"], c=["Comptabilité"])
    out = suggest(request(), profiles, W, RULES)
    assert len(out.options) == 3
    assert out.options[0].evaluator_ids == ["a"] and out.options[1].evaluator_ids == ["a"]
    assert len({o.starts_at.astimezone(ALG).date() for o in out.options}) == 3
    assert out.options[0].reason.startswith("Couvre Négociation commerciale (50 %)")
    assert "pas encore d'historique" in out.options[0].reason
    assert out.ranking[0].id == "a" and out.uncovered == []


def test_suggest_respects_unavailability_and_busy_for_both_members(fake_embedder):
    profiles = profiles_for(a=["Négociation commerciale"], b=["Excel", "Anglais"])
    profiles["b"] = (FakeRow([{"start": at(MON, 0).isoformat(), "end": at(MON, 23, 59).isoformat(), "reason": "x"}]),
                     profiles["b"][1])
    req = request(assessors=[{"id": "a", "name": "Amine", "busy": [{"start": at(MON + timedelta(days=1), 8).isoformat(),
                                                                     "end": at(MON + timedelta(days=1), 17).isoformat()}]},
                             {"id": "b", "name": "Lina"}], k=1)
    out = suggest(req, profiles, W, RULES)
    (opt,) = out.options
    assert sorted(opt.evaluator_ids) == ["a", "b"]
    assert opt.starts_at.astimezone(ALG).date() == (MON + timedelta(days=2)).date()  # Mon: b on leave, Tue: a busy


def test_fixed_panel_reschedule(fake_embedder):
    profiles = profiles_for(a=["Négociation commerciale", "Excel", "Anglais"], b=["Excel"])
    out = suggest(request(fixed_panel=["b"]), profiles, W, RULES)
    assert {tuple(o.evaluator_ids) for o in out.options} == {("b",)} and len(out.options) == 3


def test_warnings_for_missing_profiles(fake_embedder):
    out = suggest(request(), profiles_for(a=["Excel"]), W, RULES)
    assert any("without a profile" in w for w in out.warnings)


def test_request_validation():
    with pytest.raises(ValueError):
        request(fixed_panel=["zz"])
    with pytest.raises(ValueError):
        request(candidate_busy=[{"start": "2027-01-04T09:00:00", "end": "2027-01-04T10:00:00"}])  # no timezone


def test_suggest_endpoint(monkeypatch, fake_embedder):
    monkeypatch.delenv("AI_SERVICE_KEY", raising=False)
    monkeypatch.delenv("AI_REQUIRE_KEY", raising=False)

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(router_module, "session", lambda: FakeSession())
    monkeypatch.setattr(router_module.store, "load_profiles", lambda s, ids: profiles_for(a=["Excel"]))
    client = TestClient(app)
    r = client.post("/v1/assessors/suggest", json=request().model_dump(mode="json"))
    assert r.status_code == 200, r.text
    assert r.json()["options"][0]["evaluator_ids"] == ["a"]
