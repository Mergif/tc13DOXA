"""AI client against a fake AI service (httpx.MockTransport): no network, no tokens, no database."""

import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.integrations.ai_client import AIClient, AIServiceError
from app.integrations.ai_schemas import JobRequest, PostingContent, Terms
from app.middleware.error_handling import ai_service_exception_handler

JOB_REQUEST = JobRequest.model_validate({
    "title": "Analyste de données",
    "reason": "Croissance de l'activité reporting",
    "positions": [{"city": "Alger", "count": 1}],
    "deadline": "2027-02-01",
    "responsibilities": [{"id": "r1", "text": "Construire les tableaux de bord mensuels"}],
    "requirements": [
        {"id": "q1", "label": "SQL", "category": "skill", "level": "MUST_HAVE", "reason": "Requêtes quotidiennes sur l'entrepôt"},
        {"id": "q2", "label": "Power BI", "category": "tool", "level": "TEACHABLE", "reason": "Outil interne",
         "learn_time": "quelques semaines"},
    ],
})
TERMS = Terms(contract_type="CDI", salary_range="80 000 - 100 000 DA", work_mode="hybride", start_date="")

POSTING = {
    "language": "fr", "title": "Analyste de données (H/F)", "company": "Doxa...", "summary": "Rejoignez...",
    "responsibilities": ["Construire les tableaux de bord mensuels"],
    "required": [{"id": "q1", "text": "Maîtrise de SQL", "learn_time": None}],
    "trainable": [{"id": "q2", "text": "Power BI", "learn_time": "quelques semaines"}],
    "bonus": [], "locations": ["Alger (1 poste)"], "terms": TERMS.model_dump(),
    "how_to_apply": "Postulez sur Doxa", "full_text": "Analyste de données (H/F)\n...",
}
DRAFT_OK = {"posting": POSTING, "missing": [], "ready": True, "dropped_ids": [], "restored_ids": [], "tokens": 2100}
CHANNELS_OK = {
    "channels": [
        {"channel_id": "linkedin", "name": "LinkedIn", "type": "professional_network", "fit": "high",
         "reason": "Profils data actifs", "recommended": True, "caption": "On recrute ! ..."},
        {"channel_id": "ouedkniss", "name": "Ouedkniss", "type": "job_board", "fit": "low",
         "reason": "Peu de profils data", "recommended": False, "caption": None},
    ],
    "strategy_note": "LinkedIn d'abord", "warnings": [], "tokens": 1500,
}


class FakeAI:
    """Records requests and answers with a fixed status/body (or raises a transport error)."""

    def __init__(self, status=200, body=None, error: Exception | None = None):
        self.status, self.body, self.error = status, body, error
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.error:
            raise self.error
        if isinstance(self.body, (dict, list)):
            return httpx.Response(self.status, json=self.body)
        return httpx.Response(self.status, text=self.body or "")

    def client(self, key: str | None = "secret") -> AIClient:
        return AIClient("http://ai.test", key, timeout=90, transport=httpx.MockTransport(self))

    @property
    def sent(self) -> dict:
        return json.loads(self.requests[-1].content)


def raises(status: int, call, match: str | None = None) -> AIServiceError:
    with pytest.raises(AIServiceError) as error:
        call()
    assert error.value.status_code == status, error.value.detail
    if match:
        assert match in error.value.detail
    return error.value


# --------------------------------------------------------------------------- #
# Successful calls
# --------------------------------------------------------------------------- #
def test_draft_sends_request_terms_and_key():
    fake = FakeAI(body=DRAFT_OK)
    result = fake.client().draft_posting(JOB_REQUEST, TERMS)
    request = fake.requests[0]
    assert (request.method, request.url.path) == ("POST", "/v1/posting/draft")
    assert request.headers["X-AI-Key"] == "secret"
    assert fake.sent["request"]["requirements"][0]["level"] == "MUST_HAVE"
    assert fake.sent["terms"]["salary_range"] == "80 000 - 100 000 DA"
    assert fake.sent["previous_draft"] is None and fake.sent["instruction"] == ""
    assert result.ready and result.tokens == 2100 and result.posting.title == "Analyste de données (H/F)"


def test_regenerate_sends_previous_draft_and_instruction():
    fake = FakeAI(body=DRAFT_OK)
    fake.client().draft_posting(JOB_REQUEST, TERMS, PostingContent.model_validate(POSTING), "Plus court")
    assert fake.sent["instruction"] == "Plus court"
    assert fake.sent["previous_draft"]["title"] == "Analyste de données (H/F)"


def test_no_key_header_when_key_not_configured():
    fake = FakeAI(body=DRAFT_OK)
    fake.client(key=None).draft_posting(JOB_REQUEST, TERMS)
    assert "X-AI-Key" not in fake.requests[0].headers


def test_not_ready_draft_is_accepted_with_missing_list():
    fake = FakeAI(body={**DRAFT_OK, "missing": ["terms: start_date is missing"], "ready": False})
    result = fake.client().draft_posting(JOB_REQUEST, TERMS)
    assert not result.ready and result.missing == ["terms: start_date is missing"]


def test_unknown_posting_fields_are_kept():
    fake = FakeAI(body={**DRAFT_OK, "posting": {**POSTING, "benefits": ["Transport"]}, "new_top_level": 1})
    result = fake.client().draft_posting(JOB_REQUEST, TERMS)
    assert result.posting.model_dump()["benefits"] == ["Transport"]


def test_completeness():
    fake = FakeAI(body={"missing": ["no 'how to apply'"], "ready": False})
    result = fake.client().check_completeness(PostingContent.model_validate(POSTING), JOB_REQUEST)
    assert fake.requests[0].url.path == "/v1/posting/completeness"
    assert result.missing == ["no 'how to apply'"]


def test_channels_with_forced_ids():
    fake = FakeAI(body=CHANNELS_OK)
    result = fake.client().plan_channels(PostingContent.model_validate(POSTING), JOB_REQUEST, ["linkedin"])
    assert fake.sent["channels"] == ["linkedin"]
    assert [c.channel_id for c in result.channels] == ["linkedin", "ouedkniss"]
    assert result.channels[1].caption is None


def test_catalog():
    fake = FakeAI(body=[{"id": "linkedin", "name": "LinkedIn", "type": "professional_network",
                         "best_for": "...", "caption_style": "...", "max_chars": 1300}])
    catalog = fake.client().channel_catalog()
    assert (fake.requests[0].method, fake.requests[0].url.path) == ("GET", "/v1/posting/channels/catalog")
    assert catalog[0].id == "linkedin"


# --------------------------------------------------------------------------- #
# AI service errors
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("upstream, ours, match", [
    (401, 502, "AI_SERVICE_KEY"),
    (422, 502, "refused the request"),
    (502, 502, "AI provider failed"),
    (503, 503, "not available"),
    (500, 502, "HTTP 500"),
])
def test_upstream_errors_are_mapped(upstream, ours, match):
    fake = FakeAI(status=upstream, body={"detail": "upstream says no"})
    error = raises(ours, lambda: fake.client().draft_posting(JOB_REQUEST, TERMS), match)
    assert error.upstream_status == upstream


def test_upstream_detail_is_passed_on():
    fake = FakeAI(status=503, body={"detail": "LLM_API_KEY is not set"})
    raises(503, lambda: fake.client().draft_posting(JOB_REQUEST, TERMS), "LLM_API_KEY is not set")


def test_timeout_is_504():
    fake = FakeAI(error=httpx.ReadTimeout("slow"))
    raises(504, lambda: fake.client().draft_posting(JOB_REQUEST, TERMS), "within 90 seconds")


def test_connection_failure_is_503():
    fake = FakeAI(error=httpx.ConnectError("refused"))
    raises(503, lambda: fake.client().draft_posting(JOB_REQUEST, TERMS), "unreachable")


def test_missing_url_is_503():
    raises(503, lambda: AIClient("", None).channel_catalog(), "not configured")


# --------------------------------------------------------------------------- #
# Invalid answers are rejected before anything is saved
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("body", [
    "not json",
    {"posting": POSTING},                                       # missing fields
    {**DRAFT_OK, "ready": True, "missing": ["no location"]},    # ready contradicts missing
    {**DRAFT_OK, "posting": {**POSTING, "title": "  "}},        # empty title
    {**DRAFT_OK, "posting": {**POSTING, "language": "de"}},     # unknown language
    {**DRAFT_OK, "tokens": -1},
])
def test_invalid_draft_response_is_502(body):
    fake = FakeAI(body=body)
    raises(502, lambda: fake.client().draft_posting(JOB_REQUEST, TERMS), "invalid response")


@pytest.mark.parametrize("body", [
    {**CHANNELS_OK, "channels": []},
    {**CHANNELS_OK, "channels": [CHANNELS_OK["channels"][0]] * 2},                       # duplicate id
    {**CHANNELS_OK, "channels": [{**CHANNELS_OK["channels"][0], "fit": "excellent"}]},  # unknown fit
])
def test_invalid_channels_response_is_502(body):
    fake = FakeAI(body=body)
    raises(502, lambda: fake.client().plan_channels(PostingContent.model_validate(POSTING), JOB_REQUEST), "invalid")


# --------------------------------------------------------------------------- #
# Our own validation of the stored request
# --------------------------------------------------------------------------- #
def test_job_request_rejects_duplicate_requirement_ids():
    data = JOB_REQUEST.model_dump()
    data["requirements"].append({**data["requirements"][0]})
    with pytest.raises(ValueError):
        JobRequest.model_validate(data)


def test_job_request_rejects_unknown_fields():
    with pytest.raises(ValueError):
        JobRequest.model_validate({**JOB_REQUEST.model_dump(), "salary": "100k"})


# --------------------------------------------------------------------------- #
# What our API answers
# --------------------------------------------------------------------------- #
def test_api_returns_mapped_status_and_detail():
    app = FastAPI()
    app.add_exception_handler(AIServiceError, ai_service_exception_handler)

    @app.get("/boom")
    def boom():
        raise AIServiceError(504, "The AI service did not answer within 120 seconds")

    response = TestClient(app).get("/boom")
    assert response.status_code == 504
    assert response.json() == {"detail": "The AI service did not answer within 120 seconds", "ai_service_status": None}


# --------------------------------------------------------------------------- #
# Request assistant, CVs, screening, search
# --------------------------------------------------------------------------- #
TURN_OK = {"draft": {"title": "Data analyst"}, "message": "Combien de postes ?", "quick_replies": ["1", "2"],
           "missing": ["number of positions and where"], "ready": False,
           "history": [{"who": "manager", "text": "Un data analyst"}, {"who": "assistant", "text": "Combien de postes ?"}],
           "tokens": 900, "warnings": []}


def test_assistant_turn_sends_draft_history_and_message():
    fake = FakeAI(body=TURN_OK)
    result = fake.client().assistant_turn({}, [], "Un data analyst")
    assert fake.requests[0].url.path == "/v1/request-assistant/turn"
    assert fake.sent == {"draft": {}, "history": [], "message": "Un data analyst"}
    assert result.draft["title"] == "Data analyst" and not result.ready and len(result.history) == 2


def test_assistant_turn_with_inconsistent_ready_is_rejected():
    fake = FakeAI(body={**TURN_OK, "ready": True})
    raises(502, lambda: fake.client().assistant_turn({}, [], "x"), "invalid response")


def test_profile_cv_is_multipart_with_cv_id_and_date():
    fake = FakeAI(body={"cv_id": "doc-1", "language": "fr", "indexed_chunks": 12, "tokens": 3000,
                        "profile": {"headline": "ignored by the backend"}})
    result = fake.client().profile_cv("doc-1", b"%PDF-1.4 data", "2026-12-01")
    request = fake.requests[0]
    assert request.url.path == "/v1/cvs/profile" and request.headers["X-AI-Key"] == "secret"
    assert request.headers["content-type"].startswith("multipart/form-data")
    body = request.content
    assert b'name="cv_id"' in body and b"doc-1" in body and b"2026-12-01" in body and b"%PDF-1.4 data" in body
    assert result.indexed_chunks == 12


def test_unindex_cv_accepts_empty_204():
    fake = FakeAI(status=204)
    assert fake.client().unindex_cv("doc-1") is None
    assert (fake.requests[0].method, fake.requests[0].url.path) == ("DELETE", "/v1/cvs/doc-1")


def test_screen_and_search_send_only_given_cv_ids():
    fake = FakeAI(body={"candidates": [{"cv_id": "a", "rank": 1, "score": 0.8, "judged": True,
                                        "suggestion": "shortlist", "reason": "SQL ok", "verdicts": []}],
                        "pool_size": 1, "judged": 1, "tokens": 500})
    result = fake.client().screen(JOB_REQUEST, ["a"], top_n=1, language="fr")
    assert fake.sent["cv_ids"] == ["a"] and fake.sent["top_n"] == 1
    assert result.candidates[0].suggestion == "shortlist"
    fake = FakeAI(body={"answer": "A", "hits": [{"cv_id": "a", "match": "yes", "why": "w", "evidence": [],
                                                 "score": 0.7}], "tokens": 10, "warnings": []})
    fake.client().search("Power BI en banque", ["a", "b"])
    assert fake.requests[0].url.path == "/v1/search" and fake.sent["cv_ids"] == ["a", "b"]
