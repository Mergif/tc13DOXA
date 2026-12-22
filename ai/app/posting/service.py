"""Step 3 + 4 of the process, as two small workflows (one LLM call each, + 1 retry if the output is invalid).

draft_posting():  approved request (+ terms, + optional previous draft & instruction) -> JobPosting
plan_channels():  posting + request (+ optional forced channels) -> ranked channels + captions + note for HR

Both are stateless: the backend stores every version and the recruiter's approve / edit / refuse decisions.
"""
import json
from dataclasses import dataclass, field
from typing import Literal, Optional

from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable
from pydantic import BaseModel, Field, field_validator

from app import llm
from app.lang import detect as detect_lang
from app.llm import tokens_used
from app.request_assistant.schema import JobRequest
from app.security import (
    detect_injection_signals,
    direct_refusal,
    format_warning,
    scrub_prompt_leak,
    strip_invisible,
    wrap_untrusted,
)

from .catalog import CHANNELS, CHANNELS_BY_ID
from .prompt import CHANNELS_SYSTEM, CHANNELS_USER, DRAFT_SYSTEM, DRAFT_USER
from .schema import JobPosting, Lang, RequirementLine, Terms, assemble_posting, missing_posting

MAX_CAPTIONED = 3
Fit = Literal["high", "medium", "low"]
_DRAFT_PROMPT_MARKERS = (
    "You write job postings for Doxa",
    "YOUR JOB IS THE WORDING, NOT THE CONTENT",
)
_CHANNELS_PROMPT_MARKERS = (
    "You advise Doxa's internal recruiter on where to publish",
    "You may only use the channels of this CATALOG",
)


class UnsafeInstruction(ValueError):
    """Direct prompt-injection attempt detected in a posting regeneration instruction."""


def structured_llm(schema, temperature: float) -> Runnable:
    """Tests replace this function with a fake (see tests/conftest.py)."""
    return llm.structured_llm(schema, temperature=temperature)


# =============================== draft (step 3) ===============================

class PostingDraftOutput(llm.LLMOutput):
    """The wording of the job posting. Code adds company text, locations, terms and groups requirements."""

    language: Lang = Field(description="The language you wrote in: fr or en.")
    title: str = Field(description="Concrete job title.")
    summary: str = Field(description="2 to 3 sentences: why the role exists and what the person will do.")
    responsibilities: list[str] = Field(description="3 to 6 short bullets.")
    requirement_lines: list[RequirementLine] = Field(
        description="Exactly one line per requirement id of the request: {id, text}. Leave learn_time empty."
    )
    how_to_apply: str = Field(description="Documents to send, via the Doxa recruitment platform. No email or URL.")

    @field_validator("language", mode="before")
    @classmethod
    def _clean_language(cls, v):
        """Models sometimes send '"fr"' or 'FR': normalize instead of failing the call."""
        return str(v).strip().strip("'\"").strip().lower()[:2] if v is not None else v


DRAFT_PROMPT = ChatPromptTemplate.from_messages([SystemMessage(content=DRAFT_SYSTEM), ("human", DRAFT_USER)])


@dataclass
class DraftResult:
    posting: JobPosting
    missing: list
    tokens: int
    dropped_ids: list = field(default_factory=list)   # lines the model invented (unknown id) -> removed
    restored_ids: list = field(default_factory=list)  # must-haves the model left out -> put back
    warnings: list = field(default_factory=list)      # security / guardrail warnings


def draft_posting(request: JobRequest, terms: Optional[Terms] = None,
                  previous: Optional[JobPosting] = None, instruction: str = "") -> DraftResult:
    clean_instruction = strip_invisible(instruction).strip()
    if clean_instruction:
        inst_signals = detect_injection_signals(clean_instruction)
        if inst_signals:
            lang = detect_lang(clean_instruction) or detect_lang(request.title) or "fr"
            raise UnsafeInstruction(direct_refusal("posting", lang))

    warnings: list[str] = []
    req_json = request.model_dump_json(indent=2, exclude={"open_questions"})
    req_signals = detect_injection_signals(req_json)
    if req_signals:
        warnings.append(format_warning("request", req_signals))

    prev_json = previous.model_dump_json(indent=2, exclude={"full_text", "company"}) if previous else "(none: first draft)"
    if previous:
        prev_signals = detect_injection_signals(prev_json)
        if prev_signals:
            warnings.append(format_warning("previous_draft", prev_signals))

    terms = terms or Terms()
    chain = llm.structured_chain(DRAFT_PROMPT, structured_llm(PostingDraftOutput, 0.4))
    result = chain.invoke({
        "request": wrap_untrusted("approved_request", req_json),
        "previous": wrap_untrusted("previous_draft", prev_json),
        "instruction": wrap_untrusted("recruiter_instruction", clean_instruction or "(none)"),
    })
    out: PostingDraftOutput = result["parsed"]
    summary, s_warn = scrub_prompt_leak(out.summary, out.language, _DRAFT_PROMPT_MARKERS)
    how_to_apply, h_warn = scrub_prompt_leak(out.how_to_apply, out.language, _DRAFT_PROMPT_MARKERS)
    warnings.extend(s_warn)
    warnings.extend(h_warn)
    posting, dropped, restored = assemble_posting(
        request, terms, out.language, out.title, summary, out.responsibilities, out.requirement_lines, how_to_apply,
    )
    return DraftResult(posting, missing_posting(posting, request), tokens_used(result.get("raw")), dropped, restored, warnings)


# =============================== channels (step 4) ===============================

class ChannelFit(llm.LLMOutput):
    channel_id: str
    fit: Fit
    reason: str = Field(description="One short sentence based on the request's facts.")


class Caption(llm.LLMOutput):
    """Code writes the requirement bullets from the posting's own lines: the model cannot invent a requirement."""

    channel_id: str
    hook: str = Field(description="Opening line(s) in the channel's style: the role, the city, why join. No skill or quality.")
    highlight_ids: list[str] = Field(description="Requirement ids (from REQUIREMENT_LINES) to show as bullets.")
    closing: str = Field(description="Short call to action. No skill or quality, no email or URL.")


class ChannelsOutput(llm.LLMOutput):
    """Where to publish the posting, and the text for each recommended place."""

    ranking: list[ChannelFit] = Field(description="Every catalog channel, with fit and reason.")
    recommended: list[str] = Field(description="2 or 3 channel ids (exactly FORCED_CHANNELS if given).")
    captions: list[Caption] = Field(description="One caption per recommended channel.")
    strategy_note: str = Field(description="1-2 sentences for the HR director.")


def _catalog_text() -> str:
    return "\n".join(
        f"- id={c.id} | {c.name} | type={c.type} | best for: {c.best_for} | caption style: {c.caption_style} | max {c.max_chars} chars"
        for c in CHANNELS
    )


CHANNELS_PROMPT = ChatPromptTemplate.from_messages([
    SystemMessage(content=CHANNELS_SYSTEM.replace("{catalog}", _catalog_text())),
    ("human", CHANNELS_USER),
])


class ChannelAdvice(BaseModel):
    channel_id: str
    name: str
    type: str
    fit: Fit
    reason: str
    recommended: bool
    caption: Optional[str] = None


@dataclass
class ChannelPlan:
    channels: list          # every catalog channel, recommended first, then by fit
    strategy_note: str
    warnings: list          # computed by code: caption too long / missing, unknown ids from the model
    tokens: int


# words that usually introduce a candidate quality: they belong in the bullets, not in the free text
QUALITY_CUES = [
    "sens du", "sens de la", "appétence", "maîtrise", "maitrise", "esprit d'", "capacité à", "aptitude", "compétence",
    "expérience", "vous êtes", "vous avez", "passionné", "skills", "ability to", "experience", "you are",
    "you have", "passion for", "proficien", "knowledge of",
]


def requirement_lines_text(posting: JobPosting) -> str:
    rows = [("required", posting.required), ("trainable", posting.trainable), ("bonus", posting.bonus)]
    return "\n".join(f"- id={line.id} | {section} | {line.text}" for section, lines in rows for line in lines)


def _caption_bullet(line: RequirementLine, section: str, lang: Lang) -> str:
    if section == "trainable":
        when = f" : {line.learn_time}" if lang == "fr" else f": {line.learn_time}"
        tag = (f"formation assurée{when}" if lang == "fr" else f"we train you{when}") if line.learn_time else (
            "formation assurée" if lang == "fr" else "we train you")
        return f"• {line.text} ({tag})"
    if section == "bonus":
        return f"• {line.text} ({'un plus' if lang == 'fr' else 'a plus'})"
    return f"• {line.text}"


def render_caption(c: Caption, posting: JobPosting) -> tuple:
    """hook + requirement bullets (taken from the posting, must-haves always included) + closing.

    Returns (text, warnings)."""
    warnings = []
    sections = {line.id: ("required", line) for line in posting.required}
    sections |= {line.id: ("trainable", line) for line in posting.trainable}
    sections |= {line.id: ("bonus", line) for line in posting.bonus}
    unknown = [i for i in c.highlight_ids if i not in sections]
    if unknown:
        warnings.append(f"caption for '{c.channel_id}' cited unknown requirement ids {unknown} (ignored)")
    chosen = set(c.highlight_ids) | {line.id for line in posting.required}  # must-haves are the filter: always shown
    bullets = [_caption_bullet(line, sec, posting.language) for i, (sec, line) in sections.items() if i in chosen]

    for part in (c.hook, c.closing):
        low = part.lower()
        if "[" in part:
            warnings.append(f"caption for '{c.channel_id}' contains a bracketed placeholder")
        cues = [w for w in QUALITY_CUES if w in low]
        if cues:
            warnings.append(f"caption for '{c.channel_id}' may describe the candidate outside the bullets ({', '.join(cues)}): check it")
    text = "\n\n".join(x for x in (c.hook.strip(), "\n".join(bullets), c.closing.strip()) if x)
    return text, warnings


def request_facts(request: JobRequest) -> str:
    return json.dumps({
        "title": request.title,
        "reason": request.reason,
        "deadline": request.deadline,
        "positions": [p.model_dump() for p in request.positions],
        "requirements": [{"label": q.label, "level": q.level.value, "learn_time": q.learn_time} for q in request.requirements],
    }, ensure_ascii=False, indent=2)


def plan_channels(posting: JobPosting, request: JobRequest, forced: Optional[list] = None) -> ChannelPlan:
    forced = [c for c in (forced or []) if c in CHANNELS_BY_ID]
    facts = request_facts(request)
    lines = requirement_lines_text(posting)
    warnings: list[str] = []
    for source, text in (("request_facts", facts), ("posting", posting.full_text)):
        signals = detect_injection_signals(text)
        if signals:
            warnings.append(format_warning(source, signals))

    chain = llm.structured_chain(CHANNELS_PROMPT, structured_llm(ChannelsOutput, 0.5))
    inputs = {
        "facts": wrap_untrusted("request_facts", facts),
        "posting": wrap_untrusted("posting", posting.full_text),
        "lines": wrap_untrusted("requirement_lines", lines),
    }
    result = chain.invoke({**inputs, "forced": ", ".join(forced) or "(none)"})
    out: ChannelsOutput = _scrub_captions(result["parsed"], posting, warnings)
    tokens = tokens_used(result.get("raw"))
    strategy_note, n_warn = scrub_prompt_leak(out.strategy_note.strip(), posting.language, _CHANNELS_PROMPT_MARKERS)
    warnings.extend(n_warn)

    # The model sometimes recommends a channel but forgets its caption: ask once more for those only.
    missing = _uncaptioned(out, forced)
    if missing:
        retry = chain.invoke({**inputs, "forced": ", ".join(missing)})
        tokens += tokens_used(retry.get("raw"))
        extra = [c for c in _scrub_captions(retry["parsed"], posting, warnings).captions if c.channel_id in missing]
        out = out.model_copy(update={"captions": out.captions + extra})

    channels, guard_warnings = _guard_channels(out, forced, posting)
    warnings.extend(guard_warnings)
    return ChannelPlan(channels, strategy_note, warnings, tokens)


_FIT_ORDER = {"high": 0, "medium": 1, "low": 2}


def _scrub_captions(out: ChannelsOutput, posting: JobPosting, warnings: list) -> ChannelsOutput:
    scrubbed = []
    for cap in out.captions:
        hook, h_warn = scrub_prompt_leak(cap.hook, posting.language, _CHANNELS_PROMPT_MARKERS)
        closing, c_warn = scrub_prompt_leak(cap.closing, posting.language, _CHANNELS_PROMPT_MARKERS)
        warnings.extend(h_warn + c_warn)
        scrubbed.append(cap.model_copy(update={"hook": hook, "closing": closing}))
    return out.model_copy(update={"captions": scrubbed})


def _recommended(out: ChannelsOutput, forced: list, fits: dict) -> list:
    if forced:
        return forced
    recommended = [c for c in dict.fromkeys(out.recommended) if c in CHANNELS_BY_ID][:MAX_CAPTIONED]
    if not recommended:  # model gave none: take the best fits
        ranked = sorted(fits.values(), key=lambda f: _FIT_ORDER[f.fit])
        recommended = [f.channel_id for f in ranked if f.fit != "low"][:2]
    return recommended


def _has_text(c: Caption) -> bool:
    return bool(c.hook.strip() or c.closing.strip())


def _uncaptioned(out: ChannelsOutput, forced: list) -> list:
    fits = {f.channel_id: f for f in out.ranking if f.channel_id in CHANNELS_BY_ID}
    done = {c.channel_id for c in out.captions if _has_text(c)}
    return [c for c in _recommended(out, forced, fits) if c not in done]


def fallback_caption(posting: JobPosting) -> Caption:
    """Used only when the model gave no caption twice: built from the posting's own approved text."""
    where = ", ".join(posting.locations)
    hook = f"{posting.title}{f' ({where})' if where else ''}\n{posting.summary.strip()}"
    closing = "Postulez sur notre page carrières." if posting.language == "fr" else "Apply on our careers page."
    return Caption(channel_id="", hook=hook, highlight_ids=[], closing=closing)


def _guard_channels(out: ChannelsOutput, forced: list, posting: JobPosting) -> tuple:
    """Code decides what is kept: only catalog ids, every catalog channel listed, at most 3 captioned,
    caption bullets built from the posting's requirement lines."""
    warnings: list[str] = []
    fits: dict[str, ChannelFit] = {}
    for f in out.ranking:
        if f.channel_id in CHANNELS_BY_ID:
            fits.setdefault(f.channel_id, f)
        else:
            warnings.append(f"model proposed an unknown channel '{f.channel_id}' (ignored)")

    recommended = _recommended(out, forced, fits)

    captions = {}
    for c in out.captions:
        if c.channel_id in recommended and c.channel_id not in captions and _has_text(c):
            text, caption_warnings = render_caption(c, posting)
            captions[c.channel_id] = text
            warnings.extend(caption_warnings)
    for channel_id in recommended:
        if channel_id not in captions:
            text, _ = render_caption(fallback_caption(posting).model_copy(update={"channel_id": channel_id}), posting)
            captions[channel_id] = text
            warnings.append(f"the AI wrote no caption for '{channel_id}': a plain one was built from the posting, review it")

    advice = []
    for ch in CHANNELS:
        f = fits.get(ch.id)
        caption = captions.get(ch.id)
        is_rec = ch.id in recommended
        if caption and len(caption) > ch.max_chars:
            warnings.append(f"caption for '{ch.id}' is too long ({len(caption)} > {ch.max_chars} chars)")
        advice.append(ChannelAdvice(
            channel_id=ch.id, name=ch.name, type=ch.type,
            fit=f.fit if f else "low", reason=f.reason.strip() if f else "(not assessed)",
            recommended=is_rec, caption=caption,
        ))
    advice.sort(key=lambda a: (not a.recommended, _FIT_ORDER[a.fit]))
    return advice, warnings
