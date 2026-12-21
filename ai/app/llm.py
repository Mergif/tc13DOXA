"""Shared LLM access through LangChain. Every AI feature (assistant, workflows, RAG judge...) goes through here.

The organizers' gateway is OpenAI-compatible, so we use LangChain's "openai" provider with a custom base_url.
Changing provider = changing .env (and maybe LLM_PROVIDER), never the feature code.
"""
import os
from typing import Optional

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage

load_dotenv()

MODEL = os.getenv("LLM_MODEL", "ai-grid/Qwen/Qwen4-35B-A3B")
PROVIDER = os.getenv("LLM_PROVIDER", "openai")  # "openai" = any OpenAI-compatible API


class LLMNotConfigured(RuntimeError):
    """No API key available."""


class LLMOutputError(RuntimeError):
    """The model kept returning output we could not use."""


_models: dict = {}  # one client per (temperature, timeout), created on first use


def llm_configured() -> bool:
    return bool(os.getenv("LLM_API_KEY"))


def get_chat_model(temperature: float = 0.3, timeout: int = 60) -> BaseChatModel:
    """The LangChain chat model for our gateway. Raises LLMNotConfigured if there is no key."""
    if (temperature, timeout) not in _models:
        key = os.getenv("LLM_API_KEY")
        if not key:
            raise LLMNotConfigured("LLM_API_KEY is not set (copy .env.example to .env and fill it in)")
        _models[(temperature, timeout)] = init_chat_model(
            MODEL,
            model_provider=PROVIDER,
            api_key=key,
            base_url=os.getenv("LLM_BASE_URL") or None,
            temperature=temperature,
            timeout=timeout,
            max_retries=2,  # network / 5xx retries, handled by the provider client
        )
    return _models[(temperature, timeout)]


def tokens_used(message: Optional[BaseMessage]) -> int:
    """Total tokens of one model answer (0 if the provider did not report usage)."""
    usage = getattr(message, "usage_metadata", None) or {}
    return int(usage.get("total_tokens", 0))


# ---------- structured output chains (shared by every feature) ----------

def structured_llm(schema, temperature: float = 0.3, timeout: int = 60):
    """Chat model forced to answer by calling a tool shaped like `schema` (a Pydantic class).
    Returns {raw, parsed, parsing_error}. Each feature's service wraps this so tests can replace it."""
    return get_chat_model(temperature, timeout).with_structured_output(schema, method="function_calling", include_raw=True)


def check_structured(result: dict) -> dict:
    """Raise LLMOutputError if the model did not produce a valid object (this triggers the retry)."""
    if result.get("parsing_error") is not None or result.get("parsed") is None:
        raise LLMOutputError(f"Invalid model output: {result.get('parsing_error') or 'no tool call'}")
    return result


def structured_chain(prompt, llm, attempts: int = 2):
    """prompt | llm (structured, include_raw) | check, the whole chain retried once on invalid output."""
    from langchain_core.runnables import RunnableLambda

    return (prompt | llm | RunnableLambda(check_structured)).with_retry(
        stop_after_attempt=attempts,
        retry_if_exception_type=(LLMOutputError,),
        wait_exponential_jitter=False,
    )
