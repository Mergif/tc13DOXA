"""One turn of the request assistant = one LangChain chain call (one LLM call, + 1 retry if the output is invalid).

Chain:  prompt template  ->  chat model forced to call the TurnOutput tool  ->  check  (whole chain retried once)
State lives in the draft (sent by the caller each turn), not in a long chat: the service is stateless.
"""
import json
from dataclasses import dataclass
from typing import Literal, Optional

from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel, Field

from app.llm import LLMOutputError, get_chat_model, tokens_used

from .prompt import SYSTEM_PROMPT, USER_TEMPLATE
from .schema import JobRequest, missing_fields

HISTORY_TURNS_KEPT = 6  # only the last few messages are sent: keeps cost flat
MAX_ATTEMPTS = 2        # 1 call + 1 retry when the model's output does not fit the schema


class HistoryItem(BaseModel):
    who: Literal["manager", "assistant"]
    text: str


class TurnOutput(BaseModel):
    """Your answer for this turn: the updated draft and what you say to the manager."""

    draft: JobRequest = Field(description="The complete updated draft, with every existing item.")
    message: str = Field(description="What you say to the manager (max 60 words, one question).")
    quick_replies: list[str] = Field(default_factory=list, description="2 to 4 short tappable answers.")
    removed_ids: list[str] = Field(
        default_factory=list,
        description="Ids of responsibilities/requirements the manager asked to delete this turn. Usually empty.",
    )


@dataclass
class TurnResult:
    draft: JobRequest
    message: str
    quick_replies: list
    missing: list
    history: list
    tokens: int
    restored_ids: list  # items the model dropped silently and the guard put back (for logs/debug)


PROMPT = ChatPromptTemplate.from_messages([
    SystemMessage(content=SYSTEM_PROMPT),  # a message object, not a template: its { } are kept as-is
    ("human", USER_TEMPLATE),
])


def structured_llm() -> Runnable:
    """Chat model forced to answer with the TurnOutput tool. Returns {raw, parsed, parsing_error}.
    Tests replace this function with a fake (see tests/conftest.py)."""
    return get_chat_model().with_structured_output(TurnOutput, method="function_calling", include_raw=True)


def _check(result: dict) -> dict:
    """Raise if the model did not produce a valid TurnOutput, so with_retry calls it again."""
    if result.get("parsing_error") is not None or result.get("parsed") is None:
        raise LLMOutputError(f"Invalid model output: {result.get('parsing_error') or 'no tool call'}")
    return result


def build_chain() -> Runnable:
    chain = PROMPT | structured_llm() | RunnableLambda(_check)
    return chain.with_retry(
        stop_after_attempt=MAX_ATTEMPTS,
        retry_if_exception_type=(LLMOutputError,),
        wait_exponential_jitter=False,
    )


def build_inputs(draft: JobRequest, history: list, manager_msg: str) -> dict:
    recent = history[-HISTORY_TURNS_KEPT:]
    return {
        "draft": draft.model_dump_json(indent=2),
        "missing": json.dumps(missing_fields(draft), ensure_ascii=False),
        "recent": "\n".join(f"{h.who}: {h.text}" for h in recent) or "(first message)",
        "message": manager_msg,
    }


def guard_draft(old: JobRequest, new: JobRequest, removed_ids: list) -> tuple:
    """Code guard against the model silently losing content.

    - A responsibility/requirement of the old draft that is missing from the new one is put back,
      unless its id is in removed_ids (deletions must be explicit). Original order is kept.
    - A text field that was filled cannot become empty, and learnable_discussed cannot go back to false.
    Returns (guarded_draft, restored_ids).
    """
    removed = set(removed_ids)
    restored: list[str] = []
    fixed = new.model_copy(deep=True)

    for field in ("responsibilities", "requirements"):
        old_items, new_items = getattr(old, field), getattr(fixed, field)
        new_by_id = {item.id: item for item in new_items}
        merged = []
        for item in old_items:
            if item.id in new_by_id:
                merged.append(new_by_id.pop(item.id))   # kept (maybe edited by the model)
            elif item.id not in removed:
                merged.append(item)                      # silently dropped -> restore
                restored.append(item.id)
        merged.extend(new_by_id.values())                # brand new items, in the model's order
        setattr(fixed, field, merged)

    for field in ("title", "reason", "deadline"):
        if getattr(old, field).strip() and not getattr(fixed, field).strip():
            setattr(fixed, field, getattr(old, field))
    if old.positions and not fixed.positions:
        fixed.positions = old.positions
    fixed.learnable_discussed = old.learnable_discussed or fixed.learnable_discussed

    return fixed, restored


def turn(draft: JobRequest, history: list, manager_msg: str) -> TurnResult:
    result = build_chain().invoke(build_inputs(draft, history, manager_msg))
    out: TurnOutput = result["parsed"]

    new_draft, restored = guard_draft(draft, out.draft, out.removed_ids)
    new_history = [
        *history,
        HistoryItem(who="manager", text=manager_msg),
        HistoryItem(who="assistant", text=out.message.strip()),
    ]
    return TurnResult(
        draft=new_draft,
        message=out.message.strip(),
        quick_replies=[str(x).strip() for x in out.quick_replies if str(x).strip()][:4],
        missing=missing_fields(new_draft),
        history=new_history,
        tokens=tokens_used(result.get("raw")),
        restored_ids=restored,
    )
