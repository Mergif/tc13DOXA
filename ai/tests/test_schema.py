"""Rules of completeness (pure code, free)."""
from app.request_assistant.schema import JobRequest, Position, Requirement, Responsibility, missing_fields


def full_request() -> JobRequest:
    return JobRequest(
        title="Account Manager",
        reason="Two new contracts in the west",
        positions=[Position(city="Oran", count=2), Position(city="Tlemcen", count=1)],
        deadline="Before next quarter",
        responsibilities=[Responsibility(id="r1", text="Manage client accounts")],
        requirements=[
            Requirement(id="q1", label="Fluent French and English", category="language",
                        level="MUST_HAVE", reason="Clients speak both"),
            Requirement(id="q2", label="CRM tools", category="tool", level="TEACHABLE",
                        reason="Learned quickly", learn_time="a few weeks"),
        ],
        learnable_discussed=True,
    )


def test_empty_draft_is_missing_everything():
    m = missing_fields(JobRequest())
    assert "title" in m and "deadline / desired start" in m
    assert any("MUST_HAVE" in x for x in m)


def test_full_request_is_ready():
    assert missing_fields(full_request()) == []


def test_vague_label_is_flagged():
    d = full_request()
    d.requirements[0].label = "Dynamic and versatile profile"
    assert any("vague" in x for x in missing_fields(d))


def test_vague_title_is_flagged():
    d = full_request()
    d.title = "Versatile developer"
    assert any("title is vague" in x for x in missing_fields(d))


def test_teachable_needs_learn_time():
    d = full_request()
    d.requirements[1].learn_time = None
    assert any("learn_time" in x for x in missing_fields(d))


def test_must_ask_about_learnable_skills():
    d = full_request()
    d.learnable_discussed = False
    assert any("learned after hiring" in x for x in missing_fields(d))


def test_requirement_without_reason_is_flagged():
    d = full_request()
    d.requirements[0].reason = ""
    assert any("no real reason" in x for x in missing_fields(d))


def test_generic_reasons_are_flagged():
    for reason in ["Manager specified this requirement", "Required.", "Demandé par le manager", "Fluent French and English"]:
        d = full_request()
        d.requirements[0].reason = reason  # the last one just repeats the label
        assert any("no real reason" in x for x in missing_fields(d)), reason


def test_real_reasons_pass():
    d = full_request()
    d.requirements[0].reason = "Required for client calls in English"
    assert missing_fields(d) == []


def test_open_questions_block_ready():
    d = full_request()
    d.open_questions = ["3 years of experience vs best hire had 1 year"]
    assert any("resolve open question" in x for x in missing_fields(d))


def test_new_vague_words_are_flagged():
    for label in ["Comfortable with CRM tools", "Être à l’aise avec Excel", "Notions de SQL", "Solid CRM knowledge"]:
        d = full_request()
        d.requirements[0].label = label
        assert any("vague" in x for x in missing_fields(d)), label


def test_vague_words_match_whole_words_only():
    for label in ["SOLID principles", "Bases de données SQL", "Strongly typed languages (TypeScript)"]:
        d = full_request()
        d.requirements[0].label = label
        assert not any("vague" in x for x in missing_fields(d)), label


def test_reason_that_repeats_a_task_is_flagged():
    d = full_request()
    d.responsibilities = [Responsibility(id="r1", text="Maintenir l'application web interne et corriger les bugs")]
    d.reason = "Maintien de l'application web interne - correction de bugs"
    assert any("looks like a task" in m for m in missing_fields(d))
    d.reason = "Un collègue part à la fin du mois"
    assert not any("looks like a task" in m for m in missing_fields(d))
