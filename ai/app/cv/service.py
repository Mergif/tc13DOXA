"""CV ingestion, step 1: PDF -> structured profile (one LLM call per CV, done once, + 1 retry if invalid).

build_record():  PDF bytes -> CVRecord  (text, redaction, LLM profile, quote guard, durations)
Storage + embeddings come next (pgvector); for now the caller keeps the record.
"""
from datetime import date
from typing import Optional

from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable

from app import llm
from app.llm import tokens_used

from .prompt import MISSING_HINT, MISSING_PERIODS, MISSING_SECTIONS, PROFILE_SYSTEM, PROFILE_USER
from .schema import (LISTS, CVProfile, CVRecord, add_durations, date_ranges_in, dated_items, detect_language,
                     guard_profile)
from .text import pdf_to_text, redact, sections_in

MAX_CHARS = 16000  # longest CV is ~10k chars; beyond this, cut (keeps the call fast and cheap)
TIMEOUT = 180      # a long CV means a long answer
COVERAGE = 0.7     # dated items in the profile / periods in the CV, below this we ask again once

PROFILE_PROMPT = ChatPromptTemplate.from_messages([SystemMessage(content=PROFILE_SYSTEM), ("human", PROFILE_USER)])


class EmptyCV(ValueError):
    """The PDF has no extractable text (scanned image?)."""


def structured_llm(schema, temperature: float) -> Runnable:
    """Tests replace this function with a fake (see tests/conftest.py)."""
    return llm.structured_llm(schema, temperature=temperature, timeout=TIMEOUT)


def build_record(cv_id: str, pdf: bytes, as_of: Optional[date] = None) -> CVRecord:
    """as_of = the date the CV was received ("present" in the CV means that date). Default: today."""
    try:
        text = pdf_to_text(pdf)
    except Exception as e:  # pypdf raises many error types on damaged files
        raise EmptyCV(f"{cv_id}: unreadable PDF ({type(e).__name__})") from e
    return build_record_from_text(cv_id, text, as_of)


def coverage_gaps(profile: CVProfile, text: str) -> list:
    """What the profile visibly misses, compared to the CV: dated periods, and whole sections."""
    gaps = []
    expected = date_ranges_in(text)
    if expected >= 2 and dated_items(profile) < COVERAGE * expected:
        gaps.append(MISSING_PERIODS.format(expected=expected, found=dated_items(profile)))
    empty = sorted(s for s in sections_in(text) if not getattr(profile, s))
    if empty:
        gaps.append(MISSING_SECTIONS.format(sections=", ".join(empty)))
    return gaps


def _size(profile: CVProfile) -> tuple:
    return (dated_items(profile), sum(bool(getattr(profile, s)) for s in LISTS), sum(len(getattr(profile, s)) for s in LISTS))


def build_record_from_text(cv_id: str, text: str, as_of: Optional[date] = None) -> CVRecord:
    red = redact(text)
    if len(red.text) < 30:
        raise EmptyCV(f"{cv_id}: no extractable text (scanned PDF?)")
    chain = llm.structured_chain(PROFILE_PROMPT, structured_llm(CVProfile, 0.0))

    def attempt(hint=""):
        result = chain.invoke({"cv": red.text[:MAX_CHARS], "hint": hint})
        profile, dropped = guard_profile(result["parsed"], red.text)
        return profile, dropped, tokens_used(result.get("raw"))

    profile, dropped, tokens = attempt()
    gaps = coverage_gaps(profile, red.text)
    if gaps:  # the model skipped entries: one more try, telling it what it missed
        second = attempt(MISSING_HINT.format(details=" ".join(gaps)))
        tokens += second[2]
        if _size(second[0]) > _size(profile):
            profile, dropped = second[0], second[1]

    as_of = as_of or date.today()
    profile, months = add_durations(profile, as_of)
    profile = profile.model_copy(update={"domains": list(dict.fromkeys(d.strip().lower() for d in profile.domains if d.strip()))})
    return CVRecord(
        cv_id=cv_id, as_of=as_of.isoformat(), language=detect_language(red.text), name=red.name, city=red.city,
        profile=profile, experience_months=months, dropped=dropped, removed=red.removed, tokens=tokens,
    )
