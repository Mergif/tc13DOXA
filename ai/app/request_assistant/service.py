"""One turn of the request assistant = one LangChain chain call (one LLM call, + 1 retry if the output is invalid).

Chain:  prompt template  ->  chat model forced to call the TurnOutput tool  ->  check  (whole chain retried once)
State lives in the draft (sent by the caller each turn), not in a long chat: the service is stateless.
"""
import json
import re
from dataclasses import dataclass
from typing import Literal, Optional

from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable
from pydantic import BaseModel, Field

from app import llm
from app.lang import conversation_language
from app.llm import tokens_used
from app.security import (
    detect_injection_signals,
    direct_refusal,
    format_warning,
    has_direct_injection,
    scrub_prompt_leak,
    strip_invisible,
    wrap_untrusted,
)

from .prompt import SYSTEM_PROMPT, USER_TEMPLATE
from .schema import JobRequest, missing_fields

HISTORY_TURNS_KEPT = 6  # only the last few messages are sent: keeps cost flat
MAX_ATTEMPTS = 2        # 1 call + 1 retry when the model's output does not fit the schema
_PROMPT_MARKERS = (
    "You are the Request Assistant at Doxa",
    "THE CODE CHECKS COMPLETENESS, NOT YOU",
    "INTERVIEW STYLE",
)


class HistoryItem(BaseModel):
    who: Literal["manager", "assistant"]
    text: str = Field(max_length=2000)


class TurnOutput(llm.LLMOutput):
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
    warnings: list = None  # security / guardrail warnings (never breaks callers that ignore it)

    def __post_init__(self):
        if self.warnings is None:
            self.warnings = []


PROMPT = ChatPromptTemplate.from_messages([
    SystemMessage(content=SYSTEM_PROMPT),  # a message object, not a template: its { } are kept as-is
    ("human", USER_TEMPLATE),
])


def structured_llm() -> Runnable:
    """Chat model forced to answer with the TurnOutput tool. Returns {raw, parsed, parsing_error}.
    Tests replace this function with a fake (see tests/conftest.py)."""
    return llm.structured_llm(TurnOutput, temperature=0.3)


def build_chain() -> Runnable:
    """prompt | model forced to call TurnOutput | check, retried once (see app/llm.py structured_chain)."""
    return llm.structured_chain(PROMPT, structured_llm(), attempts=MAX_ATTEMPTS)


LANGUAGE_NAMES = {"fr": "French", "en": "English"}


def build_inputs(draft: JobRequest, history: list, manager_msg: str) -> dict:
    recent = history[-HISTORY_TURNS_KEPT:]
    lang = conversation_language(manager_msg, [h.text for h in history if h.who == "manager"])
    recent_text = "\n".join(f"{h.who}: {h.text}" for h in recent) or "(first message)"
    return {
        "language": LANGUAGE_NAMES[lang],
        "draft": wrap_untrusted("draft", draft.model_dump_json(indent=2)),
        "missing": json.dumps(missing_fields(draft), ensure_ascii=False),
        "recent": wrap_untrusted("recent_turns", recent_text),
        "message": wrap_untrusted("manager_message", manager_msg),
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


_SENTENCE = re.compile(r"[^.!?\n]+[.!?]*")


def guard_open_question(draft: JobRequest, message: str) -> JobRequest:
    """The bot still asks something while code sees nothing missing (e.g. it raised a contradiction but did not
    record it): record the question, so the request cannot be "ready" before the manager answers."""
    if missing_fields(draft) or "?" not in message:
        return draft
    sentences = [x.strip() for x in _SENTENCE.findall(message) if x.strip()]
    last_q = max((i for i, x in enumerate(sentences) if x.endswith("?")), default=None)
    if last_q is None:
        return draft
    question = " ".join(sentences[max(0, last_q - 1): last_q + 1])  # the question + the sentence giving its context
    return draft.model_copy(update={"open_questions": [*draft.open_questions, question]})


def turn(draft: JobRequest, history: list, manager_msg: str) -> TurnResult:
    lang = conversation_language(manager_msg, [h.text for h in history if h.who == "manager"])
    clean_msg = strip_invisible(manager_msg)
    signals = detect_injection_signals(clean_msg)
    if signals:
        return TurnResult(
            draft=draft,
            message=direct_refusal("chat", lang),
            quick_replies=[],
            missing=missing_fields(draft),
            history=list(history),
            tokens=0,
            restored_ids=[],
            warnings=[format_warning("message", signals)],
        )

    warnings: list[str] = []
    draft_signals = detect_injection_signals(draft.model_dump_json())
    if draft_signals:
        warnings.append(format_warning("draft", draft_signals))

    result = build_chain().invoke(build_inputs(draft, history, clean_msg))
    out: TurnOutput = result["parsed"]

    message, leak_warnings = scrub_prompt_leak(out.message.strip(), lang, _PROMPT_MARKERS)
    warnings.extend(leak_warnings)

    new_draft, restored = guard_draft(draft, out.draft, out.removed_ids)
    new_draft = guard_open_question(new_draft, message)
    new_history = [
        *history,
        HistoryItem(who="manager", text=clean_msg),
        HistoryItem(who="assistant", text=message),
    ]
    return TurnResult(
        draft=new_draft,
        message=message,
        quick_replies=[str(x).strip() for x in out.quick_replies if str(x).strip()][:4],
        missing=missing_fields(new_draft),
        history=new_history,
        tokens=tokens_used(result.get("raw")),
        restored_ids=restored,
        warnings=warnings,
    )
