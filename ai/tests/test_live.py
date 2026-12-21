"""One real call to the LLM gateway. Skipped by default (costs tokens).   Run with:  pytest -m live"""
import pytest

from app.llm import llm_configured
from app.request_assistant.schema import JobRequest
from app.request_assistant.service import turn

pytestmark = pytest.mark.live


@pytest.mark.skipif(not llm_configured(), reason="LLM_API_KEY not set")
def test_real_turn():
    r = turn(JobRequest(), [], "I need three account managers for the west, we just won two new contracts.")
    print(f"\nBot > {r.message}\n      {r.quick_replies}\n      missing: {r.missing}\n      tokens: {r.tokens}")
    assert r.message.strip()
    assert r.tokens > 0
    assert isinstance(r.draft, JobRequest)
