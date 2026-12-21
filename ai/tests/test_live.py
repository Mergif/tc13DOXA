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


@pytest.mark.skipif(not llm_configured(), reason="LLM_API_KEY not set")
def test_real_posting_draft_and_channels():
    from app.posting.service import draft_posting, plan_channels
    from scripts.samples import nassim_request, nassim_terms

    d = draft_posting(nassim_request(), nassim_terms())
    print(f"\n{d.posting.full_text}\n\nmissing: {d.missing}  dropped: {d.dropped_ids}  restored: {d.restored_ids}  tokens: {d.tokens}")
    assert d.posting.required and "[À compléter : salaire]" in d.posting.full_text

    plan = plan_channels(d.posting, nassim_request())
    print(f"\nstrategy: {plan.strategy_note}\nwarnings: {plan.warnings}  tokens: {plan.tokens}")
    assert any(c.recommended and c.caption for c in plan.channels)
