"""Pre-screening: stage-1 ranking (code), the judge's output checks, the suggestion rules, and the endpoint."""
import pytest
from fastapi.testclient import TestClient

from app import embeddings, llm
from app.main import app
from app.screening import router as screening_router
from app.screening import service
from app.screening.rank import PoolChunk, evidence_weight, rank_pool
from app.screening.service import JudgeOutput, check_verdicts, draft_reason, screen, suggest
from scripts.samples import nassim_request

client = TestClient(app)

# 3-dimensional "embeddings": axis 0 = languages, axis 1 = CRM, axis 2 = account management
VECTORS = {"q1": [1, 0, 0], "q2": [0, 1, 0], "q3": [0, 0, 1]}
LABEL_TO_ID = {q.label: q.id for q in nassim_request().requirements}


def chunk(cv, item, section, kind, vec, text, months=None):
    return PoolChunk(cv, item, section, kind, months, text, text[:30], vec)


def pool():
    return [
        # A: 3 years as account manager, fluent languages, uses a CRM in the job
        chunk("A", "e1", "experiences", "job", [0, 0.7, 0.7], "job: Account manager at Djezzy (36 months). CRM Salesforce", 36),
        chunk("A", "l1", "languages", "fluent", [1, 0, 0], "language: French (fluent)"),
        chunk("A", "l2", "languages", "fluent", [1, 0, 0], "language: English (fluent)"),
        # B: same topics but weak evidence: a 2-day CRM training, a school project, basic English
        chunk("B", "t1", "trainings", "course", [0, 1, 0], "training (course, 2 jours): CRM"),
        chunk("B", "p1", "projects", "academic", [0, 0, 1], "project (academic): gestion de comptes"),
        chunk("B", "l1", "languages", "basic", [1, 0, 0], "language: English (basic)"),
        # C: unrelated
        chunk("C", "s1", "skills", "technical", [0.1, 0.1, 0.1], "skill (technical): Python"),
        chunk("C", "s2", "skills", "technical", [0.05, 0.05, 0.05], "skill (technical): Java"),
    ]


@pytest.fixture(autouse=True)
def fake_query_vectors(monkeypatch):
    monkeypatch.setattr(embeddings, "embed_query", lambda label: VECTORS[LABEL_TO_ID[label]])


# ---------------- stage 1 ----------------

def test_evidence_weights_follow_the_strength_of_proof():
    job2y = evidence_weight("experiences", "job", 24)
    internship = evidence_weight("experiences", "internship", 3)
    training = evidence_weight("trainings", "course", None)
    skill = evidence_weight("skills", "tool", None)
    assert job2y == 1.0 and job2y > internship > training > skill
    assert evidence_weight("languages", "fluent", None) > evidence_weight("languages", "basic", None)


def test_strong_evidence_ranks_above_the_same_words_with_weak_evidence():
    req = nassim_request()
    ranked = rank_pool(pool(), req.requirements, VECTORS)
    assert [r.cv_id for r in ranked] == ["A", "B", "C"]
    a, b = ranked[0], ranked[1]
    assert a.per_requirement["q3"].item_id == "e1" and a.per_requirement["q3"].kind == "job"
    assert b.per_requirement["q2"].item_id == "t1"  # B's CRM evidence is the 2-day training, closer in topic...
    assert b.per_requirement["q2"].score < a.per_requirement["q2"].score  # ...but the job using a CRM weighs more
    assert a.top_items["q1"][:2] == ["l1", "l2"]


# ---------------- judge output checks ----------------

def judge(**overrides) -> JudgeOutput:
    data = {
        "verdicts": [
            {"requirement_id": "q1", "verdict": "met", "evidence_ids": ["l1", "l2"], "note": "fluent in both"},
            {"requirement_id": "q2", "verdict": "partial", "evidence_ids": ["e1"], "note": "Salesforce in the job"},
            {"requirement_id": "q3", "verdict": "met", "evidence_ids": ["e1"], "note": "36 months"},
        ],
        "summary": "Solide expérience en gestion de comptes.",
    }
    data.update(overrides)
    return JudgeOutput.model_validate(data)


def test_check_verdicts_uses_our_quotes_and_rejects_invented_evidence():
    chunks = [c for c in pool() if c.cv_id == "A"]
    out = judge(verdicts=[
        {"requirement_id": "q1", "verdict": "Met", "evidence_ids": ["l1", "zz9"]},       # one invented id
        {"requirement_id": "q3", "verdict": "met", "evidence_ids": ["nope"]},            # only invented ids
        {"requirement_id": "q9", "verdict": "met", "evidence_ids": ["e1"]},              # unknown requirement
    ])                                                                                    # q2 missing
    checked, warnings = check_verdicts(out, nassim_request(), chunks)
    by_id = {v.requirement_id: v for v in checked}
    assert [v.requirement_id for v in checked] == ["q1", "q2", "q3"]
    assert by_id["q1"].verdict == "met" and [e["item_id"] for e in by_id["q1"].evidence] == ["l1"]
    assert by_id["q1"].evidence[0]["quote"] == "language: French (fluent)"
    assert by_id["q2"].verdict == "unclear" and by_id["q3"].verdict == "unclear"
    assert len(warnings) == 5  # zz9, q2 missing, nope, q3 met-without-evidence, q9


def test_suggestion_rules():
    def v(level, verdict):
        return service.CheckedVerdict("q", "x", level, verdict, "", [])
    assert suggest([v("MUST_HAVE", "met"), v("TEACHABLE", "not_met")]) == "shortlist"   # teachable never blocks
    assert suggest([v("MUST_HAVE", "met"), v("MUST_HAVE", "not_met")]) == "not_a_fit"
    assert suggest([v("MUST_HAVE", "met"), v("MUST_HAVE", "partial")]) == "to_review"
    assert suggest([v("MUST_HAVE", "unclear")]) == "to_review"


def test_draft_reason_in_french():
    checked, _ = check_verdicts(judge(), nassim_request(), [c for c in pool() if c.cv_id == "A"])
    text = draft_reason("shortlist", checked, "fr")
    assert text.startswith("À présélectionner. Indispensables - Français et anglais courants: acquis (fluent in both).")
    assert "Formables - Outils CRM: partiel" in text and "Atouts - 3 ans" in text


# ---------------- full screening with a fake LLM ----------------

def test_screen_judges_only_the_top_n(fake_llm):
    fake = fake_llm([judge(), judge()], target=service)
    result = screen(nassim_request(), pool(), top_n=2)
    assert fake.calls == 2 and result.judged == 2 and result.pool_size == 3 and result.tokens == 200
    a, b, c = result.candidates
    assert a.cv_id == "A" and a.suggestion == "shortlist" and a.reason.startswith("À présélectionner")
    assert c.judged is False and c.suggestion is None and c.best_evidence  # still ranked, with stage-1 evidence
    prompt = fake.last_prompt.to_messages()[1].content
    assert "q2 | TEACHABLE | Outils CRM (taught after hiring in quelques semaines)" in prompt


def test_screen_more_judges_the_given_ids(fake_llm):
    fake = fake_llm([judge()], target=service)
    result = screen(nassim_request(), pool(), judge_cv_ids=["C"])
    assert fake.calls == 1 and [c.cv_id for c in result.candidates if c.judged] == ["C"]


def test_one_failed_judge_is_a_warning_all_failed_is_an_error(fake_llm):
    fake_llm(["bad", "bad", judge()], target=service)  # first candidate fails twice (retry), second works
    result = screen(nassim_request(), pool(), top_n=2)
    assert sum(c.judged for c in result.candidates) == 1
    assert any("judge failed" in w for c in result.candidates for w in c.warnings)
    fake_llm(["bad", "bad"], target=service)
    with pytest.raises(llm.LLMOutputError):
        screen(nassim_request(), pool(), top_n=1)


# ---------------- HTTP ----------------

def test_screening_endpoint(fake_llm, monkeypatch):
    monkeypatch.setattr(screening_router, "load_pool", lambda s, ids: [c for c in pool() if ids is None or c.cv_id in ids])
    monkeypatch.setattr(screening_router, "profiles_info",
                        lambda s, ids: {"A": {"name": "Amina", "city": "Oran"}, "B": {"name": "Bilal", "city": "Alger"}})
    monkeypatch.setattr(screening_router, "session", _no_session)
    fake_llm([judge()], target=service)
    r = client.post("/v1/screening/run", json={"request": nassim_request().model_dump(), "top_n": 1})
    assert r.status_code == 200
    body = r.json()
    first = body["candidates"][0]
    assert (first["cv_id"], first["name"], first["city_match"], first["suggestion"]) == ("A", "Amina", True, "shortlist")
    assert first["verdicts"][0]["evidence"][0]["item_id"] == "l1"
    assert body["candidates"][1]["city_match"] is False and body["judged"] == 1


def test_screening_endpoint_errors(monkeypatch):
    req = nassim_request().model_dump()
    r = client.post("/v1/screening/run", json={"request": {**req, "requirements": []}})
    assert r.status_code == 422
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr("app.db._engine", None)
    r = client.post("/v1/screening/run", json={"request": req})
    assert r.status_code == 503


class _no_session:
    def __enter__(self):
        return None

    def __exit__(self, *a):
        return False
