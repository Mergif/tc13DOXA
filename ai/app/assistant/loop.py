"""The agent loop, LangChain tool calling written out by hand so every step is ours to cap, check and log:

  model (with the role's tools bound) -> tool calls -> run_tool -> ToolMessages -> model ... -> final text

The model only proposes; the approval gate is the absence of any "create" tool + POST /confirm.
"""
import json
import re
from dataclasses import dataclass, field

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app import llm
from app.cv.text import plain
from app.lang import conversation_language
from app.llm import tokens_used
from app.security import detect_injection_signals, format_warning, scrub_prompt_leak, strip_invisible

from .prompt import FALLBACK, SYSTEM
from .models import SCHEDULERS
from .tools import ToolContext, openai_schema, run_tool, tools_for

MAX_STEPS = 8          # model calls per turn
MAX_HISTORY = 12       # earlier messages kept
TIMEOUT = 90
RESULT_CHARS = 6000    # a tool result longer than this is cut (keeps the context small)
_PROMPT_MARKERS = ("Doxa's interview scheduling assistant", "The CODE picks slots and evaluators")


def chat_model(tools: list):
    """Tests replace this with a scripted fake."""
    return llm.get_chat_model(temperature=0.1, timeout=TIMEOUT).bind_tools([openai_schema(t) for t in tools])


@dataclass
class TurnResult:
    reply: str
    actions: list = field(default_factory=list)       # PendingActions proposed in this turn
    trace: list = field(default_factory=list)         # [{tool, args, ok, result}] for the UI / debugging
    tokens: int = 0
    language: str = "fr"
    warnings: list = field(default_factory=list)


def _history(messages: list[dict]) -> list:
    out = []
    for m in messages[-MAX_HISTORY:]:
        text = strip_invisible(str(m.get("content", "")))[:2000]
        out.append(HumanMessage(text) if m.get("role") == "user" else AIMessage(text))
    return out


_CONFIRM_RE = re.compile(r"confirmez|confirmer|do you confirm|shall i (?:book|confirm)|to confirm|"
                         r"souhaitez-vous que je (?:valide|cree|enregistre)|je (?:valide|cree|enregistre)", re.IGNORECASE)
NUDGE = ("[system check] Your answer asks for confirmation, but you did not call propose_schedule or "
         "propose_reschedule in this turn, so no proposal exists. Earlier plans in the conversation are outdated. "
         "Call the right tool now, or answer without asking for confirmation.")
NO_PROPOSAL = {
    "fr": "Je n'ai pas pu calculer de proposition. Pouvez-vous reformuler (poste, évaluateur, date) ?",
    "en": "I could not compute a proposal. Could you rephrase (job, evaluator, date)?",
}


def claims_proposal(text: str) -> bool:
    return bool(_CONFIRM_RE.search(plain(text)))


def run_turn(messages: list[dict], ctx: ToolContext) -> TurnResult:
    """messages: the whole conversation [{role: user|assistant, content}], the last one from the user."""
    latest = strip_invisible(messages[-1]["content"]) if messages else ""
    ctx.language = conversation_language(latest, [m.get("content", "") for m in messages[:-1] if m.get("role") == "user"])
    result = TurnResult(reply="", language=ctx.language)

    signals = detect_injection_signals(latest)
    if signals:
        result.reply = ("Je peux uniquement vous aider à planifier des entretiens." if ctx.language == "fr"
                        else "I can only help you schedule interviews.")
        result.warnings.append(format_warning("message", signals))
        return result

    tools = tools_for(ctx.role)
    system = (SYSTEM.replace("{role}", ctx.role).replace("{today}", f"{ctx.today:%A %Y-%m-%d}")
              .replace("{language}", "French" if ctx.language == "fr" else "English"))
    convo = [SystemMessage(system), *_history(messages)]
    model = chat_model(tools)

    nudged = False
    for _ in range(MAX_STEPS):
        answer = model.invoke(convo)
        result.tokens += tokens_used(answer)
        convo.append(answer)
        calls = getattr(answer, "tool_calls", None) or []
        if not calls:
            text, leaks = scrub_prompt_leak(str(answer.content or "").strip(), ctx.language, _PROMPT_MARKERS)
            if claims_proposal(text) and not ctx.actions and ctx.role in SCHEDULERS:
                if not nudged:  # it wrote a plan from memory: make it compute one
                    nudged = True
                    convo.append(HumanMessage(NUDGE))
                    result.warnings.append("answer asked for confirmation without a proposal: retried")
                    continue
                text = NO_PROPOSAL[ctx.language]
                result.warnings.append("answer asked for confirmation without a proposal: replaced")
            result.reply = text or FALLBACK[ctx.language]
            result.warnings += leaks
            break
        for call in calls:
            out = run_tool(ctx, call["name"], call.get("args") or {})
            result.trace.append({"tool": call["name"], "args": call.get("args") or {}, "ok": "error" not in out,
                                 "result": out})
            content = json.dumps(out, ensure_ascii=False, default=str)
            convo.append(ToolMessage(content[:RESULT_CHARS], tool_call_id=call.get("id") or call["name"]))
    else:
        result.reply = FALLBACK[ctx.language]
        result.warnings.append(f"stopped after {MAX_STEPS} steps")

    result.actions = list(ctx.actions)
    return result
