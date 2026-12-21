"""An LLM plays the manager so you can test without typing.
Run from the ai/ folder:
    python -m scripts.simulate nassim     # sales manager from the annex
    python -m scripts.simulate dev        # manager who only says "versatile developer"
"""
import sys

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.llm import get_chat_model
from app.request_assistant.schema import JobRequest, Level, _vague, missing_fields
from app.request_assistant.service import turn

PERSONAS = {
    "nassim": {
        "opening": "I need three account managers for the west, we just won two new contracts.",
        "facts": """You are Nassim, sales department manager at Doxa, role-playing in a test.
Facts you know: 3 account managers needed, 2 in Oran and 1 in Tlemcen, ideally before the start of next quarter,
because of two new contracts in the west. You want: 3 years of experience, fluent French and English, good working
knowledge of CRM tools. If asked honestly, you admit someone who never used your CRM can learn it in a few weeks,
and that your best sales rep had only 1 year of experience when you hired him. Main responsibility: manage client
accounts of the new western contracts and grow them.
Behaviour: busy, a bit impatient, short answers (1-2 sentences). Only give information when asked. You don't know
words like "must-have" or "teachable"; answer in plain language. Never write the final request yourself.""",
    },
    "dev": {
        "opening": "We need a versatile developer.",
        "facts": """You are a tech team lead at Doxa, role-playing in a test. You need 1 developer in Algiers, starting in
about two months, because a colleague is leaving. The real work: maintain a React + Node.js internal web app, fix bugs,
and add small features; sometimes touch the PostgreSQL database. You really need React and JavaScript from day one.
Node.js and PostgreSQL basics can be learned in about a month. Docker is a plus. You'd like '2 years of experience'
but admit a motivated junior with good projects would be fine.
Behaviour: vague at first, short answers (1-2 sentences), you only give details when asked precisely.
Never write the final request yourself.""",
    },
}

MAX_TURNS = 14


def manager_reply(facts: str, history: list) -> str:
    # Flip roles: from the simulated manager's point of view, the bot is the "human" and the manager is the "ai".
    msgs = [SystemMessage(content=facts)]
    for h in history:
        msgs.append(HumanMessage(content=h.text) if h.who == "assistant" else AIMessage(content=h.text))
    return str(get_chat_model(temperature=0.7).invoke(msgs).content).strip()


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else "nassim"
    persona = PERSONAS[name]

    draft, history, total_tokens = JobRequest(), [], 0
    manager_msg = persona["opening"]
    turns_used = 0

    for turns_used in range(1, MAX_TURNS + 1):
        print(f"Manager > {manager_msg}")
        r = turn(draft, history, manager_msg)
        draft, history, total_tokens = r.draft, r.history, total_tokens + r.tokens
        print(f"Bot     > {r.message}   {r.quick_replies}")
        print(f"          missing: {r.missing}")
        if r.restored_ids:
            print(f"          guard restored dropped items: {r.restored_ids}")
        print()
        if not r.missing:
            break
        manager_msg = manager_reply(persona["facts"], history)

    print("=" * 60)
    print(draft.model_dump_json(indent=2))
    print("=" * 60)

    checks = {
        "converged (nothing missing)": not missing_fields(draft),
        f"finished in <= 10 turns (used {turns_used})": turns_used <= 10,
        "has a MUST_HAVE": any(q.level == Level.MUST_HAVE for q in draft.requirements),
        "has a TEACHABLE with learn_time": any(q.level == Level.TEACHABLE and q.learn_time for q in draft.requirements),
        "no vague labels": not any(_vague(q.label) for q in draft.requirements) and not _vague(draft.title),
        "ids are unique": len({q.id for q in draft.requirements}) == len(draft.requirements),
    }
    for label, ok in checks.items():
        print(("PASS  " if ok else "FAIL  ") + label)
    print(f"\nTotal tokens used: {total_tokens}")
    print("Now READ the transcript: did it challenge contradictions? one question at a time? sensible levels?")


if __name__ == "__main__":
    main()
