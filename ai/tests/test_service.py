"""The turn logic with a fake LLM: chain output, retry, giving up, and the dropped-items guard."""
import pytest

from app.llm import LLMOutputError
from app.request_assistant.schema import JobRequest, Requirement, Responsibility
from app.request_assistant.service import TurnOutput, guard_draft, turn
from tests.conftest import good_answer


def test_turn_returns_model_output(fake_llm):
    fake = fake_llm([good_answer()])
    r = turn(JobRequest(), [], "I need account managers")
    assert r.draft.title == "Account Manager"
    assert r.quick_replies == ["Yes", "No"]
    assert r.history[-1].who == "assistant" and len(r.history) == 2
    assert r.tokens == 100
    assert fake.calls == 1


def test_prompt_contains_draft_missing_and_message(fake_llm):
    fake = fake_llm([good_answer()])
    turn(JobRequest(title="Sales rep"), [], "hello there")
    system, human = fake.last_prompt.to_messages()
    assert "Request Assistant" in system.content and '"title": "Account Manager"' in system.content  # example kept, braces intact
    assert '"title": "Sales rep"' in human.content
    assert "deadline / desired start" in human.content
    assert "hello there" in human.content


def test_turn_retries_once_after_invalid_output(fake_llm):
    fake = fake_llm(["level 'REQUIRED' is not a valid enum", good_answer()])
    r = turn(JobRequest(), [], "hello")
    assert fake.calls == 2
    assert r.draft.title == "Account Manager"


def test_turn_gives_up_after_two_failures(fake_llm):
    fake = fake_llm(["bad", "bad", "bad"])
    with pytest.raises(LLMOutputError):
        turn(JobRequest(), [], "hello")
    assert fake.calls == 2


def test_quick_replies_capped_at_four(fake_llm):
    answer = good_answer()
    answer.quick_replies = ["a", "b", "c", "d", "e"]
    fake_llm([answer])
    assert turn(JobRequest(), [], "hello").quick_replies == ["a", "b", "c", "d"]


# ---- guard against silently dropped content (pure code) ----

def _old() -> JobRequest:
    return JobRequest(
        title="Account Manager", reason="New contracts", deadline="Next quarter", learnable_discussed=True,
        responsibilities=[Responsibility(id="r1", text="Manage accounts"), Responsibility(id="r2", text="Prospect")],
        requirements=[
            Requirement(id="q1", label="French", level="MUST_HAVE", reason="Clients"),
            Requirement(id="q2", label="CRM", level="TEACHABLE", reason="Learnable", learn_time="weeks"),
        ],
    )


def test_guard_restores_silently_dropped_items_in_order():
    old = _old()
    new = old.model_copy(deep=True)
    new.requirements = [new.requirements[1]]          # model forgot q1
    new.responsibilities = []                          # and all responsibilities
    fixed, restored = guard_draft(old, new, removed_ids=[])
    assert [q.id for q in fixed.requirements] == ["q1", "q2"]
    assert [r.id for r in fixed.responsibilities] == ["r1", "r2"]
    assert set(restored) == {"q1", "r1", "r2"}


def test_guard_allows_explicit_removal():
    old = _old()
    new = old.model_copy(deep=True)
    new.requirements = [new.requirements[0]]
    fixed, restored = guard_draft(old, new, removed_ids=["q2"])
    assert [q.id for q in fixed.requirements] == ["q1"] and restored == []


def test_guard_keeps_edits_and_new_items():
    old = _old()
    new = old.model_copy(deep=True)
    new.requirements[0].label = "Fluent French"
    new.requirements.append(Requirement(id="q3", label="Driving licence", level="NICE_TO_HAVE", reason="Travel"))
    fixed, _ = guard_draft(old, new, removed_ids=[])
    assert [q.id for q in fixed.requirements] == ["q1", "q2", "q3"]
    assert fixed.requirements[0].label == "Fluent French"


def test_guard_keeps_filled_fields_and_learnable_flag():
    old = _old()
    new = JobRequest()  # model returned an empty draft
    fixed, _ = guard_draft(old, new, removed_ids=[])
    assert fixed.title == "Account Manager" and fixed.deadline == "Next quarter"
    assert fixed.learnable_discussed is True


def test_turn_applies_guard(fake_llm):
    old = _old()
    fake_llm([TurnOutput(draft=JobRequest(title="Account Manager"), message="ok")])
    r = turn(old, [], "fine")
    assert len(r.draft.requirements) == 2 and set(r.restored_ids) == {"q1", "q2", "r1", "r2"}


def test_message_and_quick_replies_are_stripped(fake_llm):
    answer = good_answer()
    answer.message = "\n  Hello there  \n"
    answer.quick_replies = [" Yes ", "", "No"]
    fake_llm([answer])
    r = turn(JobRequest(), [], "hi")
    assert r.message == "Hello there" and r.quick_replies == ["Yes", "No"]
    assert r.history[-1].text == "Hello there"


def test_question_while_nothing_is_missing_is_kept_open(fake_llm):
    from tests.test_schema import full_request
    from app.request_assistant.service import guard_open_question
    ready = full_request()
    asked = guard_open_question(ready, "Got it. But your best rep had 1 year. Which one is true?")
    assert asked.open_questions == ["But your best rep had 1 year. Which one is true?"]
    assert guard_open_question(ready, "The request is ready. Review it and press Submit.") == ready
    not_ready = full_request()
    not_ready.deadline = ""  # something is missing anyway: nothing to add
    assert guard_open_question(not_ready, "When do you need them?").open_questions == []


def test_reply_language_follows_the_manager(fake_llm):
    from app.request_assistant.service import HistoryItem
    fake = fake_llm([good_answer(), good_answer()])
    turn(JobRequest(), [], "We need a versatile developer")
    assert "REPLY_LANGUAGE: English" in fake.last_prompt.to_messages()[1].content
    history = [HistoryItem(who="manager", text="Nous avons besoin d'un développeur"), HistoryItem(who="assistant", text="ok")]
    turn(JobRequest(), history, "Alger")  # too short to tell: keeps the last clear language
    assert "REPLY_LANGUAGE: French" in fake.last_prompt.to_messages()[1].content
