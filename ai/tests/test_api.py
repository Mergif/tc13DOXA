"""The HTTP layer, exactly as the backend will use it (fake LLM, no cost)."""
from fastapi.testclient import TestClient

from app import llm
from app.main import app
from tests.conftest import good_answer

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_turn_endpoint(fake_llm):
    fake_llm([good_answer()])
    r = client.post("/v1/request-assistant/turn", json={"message": "I need account managers"})
    assert r.status_code == 200
    body = r.json()
    assert body["draft"]["title"] == "Account Manager"
    assert body["ready"] is False and "deadline / desired start" in body["missing"]
    assert [h["who"] for h in body["history"]] == ["manager", "assistant"]


def test_turn_rejects_empty_message():
    assert client.post("/v1/request-assistant/turn", json={"message": ""}).status_code == 422


def test_turn_returns_502_on_garbage(fake_llm):
    fake_llm(["x", "x", "x"])
    r = client.post("/v1/request-assistant/turn", json={"message": "hi"})
    assert r.status_code == 502


def test_turn_returns_503_without_api_key(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setattr(llm, "_models", {})
    r = client.post("/v1/request-assistant/turn", json={"message": "hi"})
    assert r.status_code == 503


def test_completeness_endpoint_costs_nothing():
    r = client.post("/v1/request-assistant/completeness", json={})
    assert r.status_code == 200 and r.json()["ready"] is False


def test_shared_secret(monkeypatch):
    monkeypatch.setenv("AI_SERVICE_KEY", "s3cret")
    assert client.post("/v1/request-assistant/completeness", json={}).status_code == 401
    ok = client.post("/v1/request-assistant/completeness", json={}, headers={"X-AI-Key": "s3cret"})
    assert ok.status_code == 200


def test_turn_returns_502_on_provider_error(monkeypatch):
    from langchain_core.exceptions import LangChainException
    from langchain_core.runnables import RunnableLambda

    from app.request_assistant import service

    def boom(_):
        raise LangChainException("model refused")

    monkeypatch.setattr(service, "structured_llm", lambda: RunnableLambda(boom))
    assert client.post("/v1/request-assistant/turn", json={"message": "hi"}).status_code == 502
