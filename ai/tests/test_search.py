"""Free CV search: grouping, the checks on the LLM's answer, and the endpoint (fake LLM, fake retrieval)."""
from fastapi.testclient import TestClient

from app.main import app
from app.search import router as search_router
from app.search import service
from app.search.service import SearchOutput, answer_question, group_by_cv

client = TestClient(app)


def hit(cv, item, score, text, quote=""):
    return {"cv_id": cv, "item_id": item, "section": "experiences", "kind": "job", "months": None,
            "text": text, "quote": quote, "similarity": score, "keywords": [], "score": score}


CHUNKS = [
    hit("CV-1", "e1", 0.95, "job: BI analyst at BNA (24 months). Power BI dashboards", "Tableaux de bord Power BI pour la BNA"),
    hit("CV-1", "s3", 0.90, "skill (tool): Power BI", "Power BI"),
    hit("CV-2", "t1", 0.93, "training (course, 2 jours): Power BI", "Power BI : formation de 2 jours"),
    hit("CV-3", "s1", 0.80, "skill (tool): Excel", "Excel"),
]


def output(**overrides) -> SearchOutput:
    data = {
        "candidates": [
            {"cv_id": "CV-1", "match": "yes", "evidence_ids": ["e1"], "why": "24 mois de Power BI dans une banque"},
            {"cv_id": "CV-2", "match": "Partial", "evidence_ids": ["t1"], "why": "seulement une formation de 2 jours"},
            {"cv_id": "CV-3", "match": "no", "evidence_ids": [], "why": "rien sur Power BI"},
        ],
        "answer": "Un seul candidat, CV-1, a utilisé Power BI dans une banque.",
    }
    data.update(overrides)
    return SearchOutput.model_validate(data)


def test_group_by_cv_orders_by_best_chunks():
    groups = group_by_cv(CHUNKS)
    assert [g[0] for g in groups] == ["CV-1", "CV-2", "CV-3"]
    assert [c["item_id"] for c in groups[0][2]] == ["e1", "s3"]


def test_answer_cites_our_quotes(fake_llm):
    fake = fake_llm([output()], target=service)
    r = answer_question("Power BI dans une banque", CHUNKS)
    assert [h.cv_id for h in r.hits] == ["CV-1", "CV-2", "CV-3"] and [h.match for h in r.hits] == ["yes", "partial", "no"]
    assert r.hits[0].evidence[0]["quote"] == "Tableaux de bord Power BI pour la BNA"
    assert "CV-2:\n  - t1 | training (course, 2 jours): Power BI" in fake.last_prompt.to_messages()[1].content
    assert r.answer.startswith("Un seul candidat") and r.warnings == []


def test_invented_candidates_and_evidence_are_rejected(fake_llm):
    fake_llm([output(candidates=[
        {"cv_id": "CV-9", "match": "yes", "evidence_ids": ["e1"]},     # not shown to the model
        {"cv_id": "CV-1", "match": "yes", "evidence_ids": ["e7"]},     # invented item
        {"cv_id": "CV-2", "match": "partial", "evidence_ids": ["t1"]},
    ])], target=service)
    r = answer_question("Power BI", CHUNKS)
    by_cv = {h.cv_id: h for h in r.hits}
    assert "CV-9" not in by_cv and by_cv["CV-1"].match == "no" and by_cv["CV-3"].why == "not assessed"
    assert len(r.warnings) == 3


def test_no_chunk_no_llm_call(fake_llm):
    fake = fake_llm([], target=service)
    r = answer_question("Power BI", [], language="en")
    assert fake.calls == 0 and r.answer == "No CV matches this search." and r.hits == []


def test_search_endpoint(fake_llm, monkeypatch):
    seen = {}

    def fake_search(s, question, k, cv_ids):
        seen["cv_ids"] = cv_ids
        return [c for c in CHUNKS if cv_ids is None or c["cv_id"] in cv_ids]

    monkeypatch.setattr(search_router, "search_chunks", fake_search)
    monkeypatch.setattr(search_router, "profiles_info", lambda s, ids: {"CV-1": {"name": "Amina", "city": "Oran"}})
    monkeypatch.setattr(search_router, "session", _no_session)
    fake_llm([output(candidates=[{"cv_id": "CV-1", "match": "yes", "evidence_ids": ["e1"], "why": "ok"}])], target=service)
    r = client.post("/v1/search", json={"question": "Power BI dans une banque", "cv_ids": ["CV-1"]})
    assert r.status_code == 200 and seen["cv_ids"] == ["CV-1"]  # the backend's access filter reaches the query
    body = r.json()
    assert body["hits"][0]["name"] == "Amina" and body["hits"][0]["evidence"][0]["item_id"] == "e1"
    assert client.post("/v1/search", json={"question": "x"}).status_code == 422


class _no_session:
    def __enter__(self):
        return None

    def __exit__(self, *a):
        return False


def test_candidates_sent_as_a_json_string_are_decoded():
    out = SearchOutput.model_validate({"candidates": '[{"cv_id": "CV-1", "match": "yes", "evidence_ids": ["e1"]}]'})
    assert out.candidates[0].cv_id == "CV-1"
    out = SearchOutput.model_validate({"candidates": '{"cv_id": "CV-1", "match": "yes"}, {"cv_id": "CV-2", "match": "no"}'})
    assert [c.cv_id for c in out.candidates] == ["CV-1", "CV-2"]  # objects sent without the list brackets
