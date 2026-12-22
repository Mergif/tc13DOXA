import os

# Set before the app loads ai/.env (which never overrides them): the tests must not depend on a local service key.
os.environ["AI_SERVICE_KEY"] = ""
os.environ["AI_REQUIRE_KEY"] = "false"

import pytest
from pydantic import BaseModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.request_assistant import service
from app.request_assistant.service import TurnOutput


class FakeStructuredLLM:
    """Stands in for `chat_model.with_structured_output(<Schema>, include_raw=True)`. Costs nothing.

    Each scripted answer is either a Pydantic object (valid tool call) or a string (an error message,
    as if the model's tool arguments failed validation). Answers are consumed one per call.
    """

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = 0
        self.last_prompt = None

    def _invoke(self, prompt_value):
        self.calls += 1
        self.last_prompt = prompt_value
        answer = self.answers.pop(0)
        raw = AIMessage(content="", usage_metadata={"input_tokens": 80, "output_tokens": 20, "total_tokens": 100})
        if isinstance(answer, BaseModel):
            return {"raw": raw, "parsed": answer, "parsing_error": None}
        return {"raw": raw, "parsed": None, "parsing_error": ValueError(answer)}

    def runnable(self):
        return RunnableLambda(self._invoke)


@pytest.fixture
def fake_llm(monkeypatch):
    """fake_llm(answers)                    -> replaces the request assistant's model
       fake_llm(answers, target=module)     -> replaces `module.structured_llm` (e.g. app.posting.service)"""
    def install(answers, target=service):
        fake = FakeStructuredLLM(answers)
        monkeypatch.setattr(target, "structured_llm", lambda *args, **kwargs: fake.runnable())
        return fake
    return install


def good_answer(title="Account Manager", **draft) -> TurnOutput:
    return TurnOutput.model_validate({
        "draft": {"title": title, **draft},
        "message": "How many people, and where? I'd guess 2 in Oran and 1 in Tlemcen?",
        "quick_replies": ["Yes", "No"],
    })
