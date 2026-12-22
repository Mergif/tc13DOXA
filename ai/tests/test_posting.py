"""Posting draft (step 3) and channels (step 4): code rules, guards, and both chains with a fake LLM."""
from fastapi.testclient import TestClient

from app.main import app
from app.posting import service
from app.posting.catalog import CHANNELS, COMPANY_BLURB
from app.posting.schema import RequirementLine, Terms, assemble_posting, missing_posting
from app.posting.service import Caption, ChannelFit, ChannelsOutput, PostingDraftOutput, draft_posting, plan_channels
from scripts.samples import nassim_request, nassim_terms

client = TestClient(app)


def draft_output(**overrides) -> PostingDraftOutput:
    data = {
        "language": "fr",
        "title": "Chargé de clientèle",
        "summary": "Doxa a remporté deux contrats dans l'ouest. Vous gérerez ces nouveaux comptes.",
        "responsibilities": ["Gérer les comptes clients", "Développer le chiffre d'affaires"],
        "requirement_lines": [
            {"id": "q1", "text": "Français et anglais courants, à l'écrit comme à l'oral"},
            {"id": "q2", "text": "Nos outils CRM"},
            {"id": "q3", "text": "Une expérience en gestion de comptes"},
        ],
        "how_to_apply": "Envoyez votre CV via la plateforme de recrutement Doxa.",
    }
    data.update(overrides)
    return PostingDraftOutput.model_validate(data)


def build(out: PostingDraftOutput, terms=None):
    return assemble_posting(nassim_request(), terms or nassim_terms(), out.language, out.title, out.summary,
                            out.responsibilities, out.requirement_lines, out.how_to_apply)


# ---------------- assembling (pure code) ----------------

def test_requirements_are_grouped_by_request_level_with_learn_time():
    posting, _, _ = build(draft_output())
    assert [l.id for l in posting.required] == ["q1"]
    assert [l.id for l in posting.trainable] == ["q2"] and posting.trainable[0].learn_time == "quelques semaines"
    assert [l.id for l in posting.bonus] == ["q3"]


def test_code_adds_company_locations_and_terms():
    posting, _, _ = build(draft_output())
    assert posting.company == COMPANY_BLURB["fr"]
    assert posting.locations == ["Oran (2 postes)", "Tlemcen (1 poste)"]
    text = posting.full_text
    assert "Nous vous formerons" in text and "Nos outils CRM (formation : quelques semaines)" in text
    assert "Type de contrat : CDI" in text
    assert "[À compléter : salaire]" in text                                   # never invented
    assert "Date de prise de poste : Avant le début du prochain trimestre" in text  # falls back to the deadline


def test_english_posting_uses_english_labels():
    posting, _, _ = build(draft_output(language="en"), terms=Terms())
    assert posting.company == COMPANY_BLURB["en"]
    assert "We will train you" in posting.full_text and "[To complete: salary]" in posting.full_text
    assert posting.locations[0] == "Oran (2 positions)"


def test_guard_drops_invented_requirements_and_restores_must_haves():
    lines = [{"id": "q2", "text": "Nos outils CRM"}, {"id": "q9", "text": "Permis de conduire"}]  # q1 forgotten, q9 invented
    posting, dropped, restored = build(draft_output(requirement_lines=lines))
    assert dropped == ["q9"] and restored == ["q1"]
    assert posting.required[0].text == "Français et anglais courants"  # request label used
    assert "Permis" not in posting.full_text


def test_missing_lists_placeholders_and_vague_wording():
    posting, _, _ = build(draft_output())
    m = missing_posting(posting, nassim_request())
    assert m == ["terms: salary_range is missing (placeholder in the text)"]

    full_terms = Terms(contract_type="CDI", salary_range="90 000 DA", work_mode="Sur site")
    posting, _, _ = build(draft_output(), terms=full_terms)
    assert missing_posting(posting, nassim_request()) == []

    lines = [{"id": "q1", "text": "Excellent niveau en langues"}, {"id": "q2", "text": "CRM"}]
    posting, _, _ = build(draft_output(requirement_lines=lines, how_to_apply=""), terms=full_terms)
    m = missing_posting(posting, nassim_request())
    assert any("worded vaguely" in x for x in m) and "no 'how to apply'" in m


# ---------------- draft chain ----------------

def test_draft_posting_with_fake_llm(fake_llm):
    fake = fake_llm([draft_output()], target=service)
    r = draft_posting(nassim_request(), nassim_terms())
    assert r.posting.title == "Chargé de clientèle" and r.tokens == 100 and fake.calls == 1
    assert r.missing == ["terms: salary_range is missing (placeholder in the text)"]
    human = fake.last_prompt.to_messages()[1].content
    assert '"id": "q2"' in human and "(none: first draft)" in human


def test_regenerate_sends_previous_draft_and_instruction(fake_llm):
    first, _, _ = build(draft_output())
    fake = fake_llm([draft_output(summary="Plus court.")], target=service)
    r = draft_posting(nassim_request(), nassim_terms(), previous=first, instruction="plus court")
    human = fake.last_prompt.to_messages()[1].content
    assert "plus court" in human and "Gérer les comptes clients" in human
    assert r.posting.summary == "Plus court."


def test_draft_retries_once_then_works(fake_llm):
    fake = fake_llm(["bad", draft_output()], target=service)
    assert draft_posting(nassim_request()).posting.title and fake.calls == 2


# ---------------- channels chain ----------------

def cap(channel_id, hook="Rejoignez Doxa à Oran !", ids=(), closing="Postulez via la plateforme Doxa."):
    return {"channel_id": channel_id, "hook": hook, "highlight_ids": list(ids), "closing": closing}


def channels_output(**overrides) -> ChannelsOutput:
    data = {
        "ranking": [{"channel_id": c.id, "fit": "medium", "reason": "ok"} for c in CHANNELS],
        "recommended": ["emploitic", "linkedin"],
        "captions": [cap("emploitic", hook="Offre"), cap("linkedin", hook="Post")],
        "strategy_note": "Job board + LinkedIn.",
    }
    data.update(overrides)
    return ChannelsOutput.model_validate(data)


def test_plan_channels_lists_every_channel_recommended_first(fake_llm):
    posting, _, _ = build(draft_output())
    fake_llm([channels_output()], target=service)
    plan = plan_channels(posting, nassim_request())
    assert [c.channel_id for c in plan.channels][:2] == ["emploitic", "linkedin"]
    assert len(plan.channels) == len(CHANNELS) and plan.warnings == []
    assert plan.channels[0].caption.startswith("Offre") and plan.channels[-1].caption is None


def test_unknown_channels_are_ignored_and_missing_ones_added(fake_llm):
    posting, _, _ = build(draft_output())
    out = channels_output(
        ranking=[{"channel_id": "tiktok", "fit": "high", "reason": "x"}, {"channel_id": "linkedin", "fit": "high", "reason": "y"}],
        recommended=["tiktok", "linkedin"],
        captions=[cap("tiktok"), cap("linkedin")],
    )
    fake_llm([out], target=service)
    plan = plan_channels(posting, nassim_request())
    ids = [c.channel_id for c in plan.channels]
    assert "tiktok" not in ids and len(ids) == len(CHANNELS)
    assert [c.channel_id for c in plan.channels if c.recommended] == ["linkedin"]
    assert any("unknown channel 'tiktok'" in w for w in plan.warnings)
    assert next(c for c in plan.channels if c.channel_id == "internal").reason == "(not assessed)"


def test_forced_channels_and_caption_checks(fake_llm):
    posting, _, _ = build(draft_output())
    out = channels_output(recommended=["linkedin"], captions=[cap("ouedkniss", hook="x" * 600)])
    fake = fake_llm([out, out], target=service)  # the retry for 'internal' brings no caption either
    plan = plan_channels(posting, nassim_request(), forced=["ouedkniss", "internal", "nope"])
    assert [c.channel_id for c in plan.channels if c.recommended] == ["internal", "ouedkniss"]  # catalog order, "nope" ignored
    assert any("too long" in w for w in plan.warnings)
    assert any("no caption for 'internal'" in w for w in plan.warnings)
    internal = next(c for c in plan.channels if c.channel_id == "internal")
    assert internal.caption and posting.title in internal.caption  # plain fallback from the posting
    assert "internal" in fake.last_prompt.to_messages()[1].content  # the retry asked for it


def test_missing_caption_is_asked_again(fake_llm):
    posting, _, _ = build(draft_output())
    first = channels_output(recommended=["linkedin", "ouedkniss"], captions=[cap("linkedin")])
    retry = channels_output(recommended=["ouedkniss"], captions=[cap("ouedkniss", hook="Rejoignez-nous à Alger")])
    fake_llm([first, retry], target=service)
    plan = plan_channels(posting, nassim_request())
    ouedkniss = next(c for c in plan.channels if c.channel_id == "ouedkniss")
    assert ouedkniss.caption.startswith("Rejoignez-nous à Alger")
    assert not any("no caption" in w for w in plan.warnings)


def test_caption_bullets_come_from_the_posting(fake_llm):
    posting, _, _ = build(draft_output())
    out = channels_output(captions=[
        cap("emploitic", ids=["q2", "q99"]),  # q1 (must-have) not cited, q99 invented
        cap("linkedin", hook="Vous avez le sens du relationnel ? [À compléter : salaire]", ids=["q3"]),
    ])
    fake = fake_llm([out], target=service)
    plan = plan_channels(posting, nassim_request())
    assert "id=q2 | trainable | Nos outils CRM" in fake.last_prompt.to_messages()[1].content
    emploitic = next(c for c in plan.channels if c.channel_id == "emploitic").caption
    assert "• Français et anglais courants" in emploitic                       # must-have always added
    assert "• Nos outils CRM (formation assurée : quelques semaines)" in emploitic
    assert "gestion de comptes" not in emploitic                              # bonus not chosen
    assert emploitic.endswith("Postulez via la plateforme Doxa.")
    linkedin = next(c for c in plan.channels if c.channel_id == "linkedin").caption
    assert "(un plus)" in linkedin
    assert any("unknown requirement ids ['q99']" in w for w in plan.warnings)
    assert any("placeholder" in w for w in plan.warnings)
    assert any("outside the bullets" in w and "sens du" in w for w in plan.warnings)


def test_recommended_capped_at_three(fake_llm):
    posting, _, _ = build(draft_output())
    every = channels_output(recommended=[c.id for c in CHANNELS])
    fake_llm([every, every], target=service)  # no caption given: one retry, then the plain fallback
    plan = plan_channels(posting, nassim_request())
    assert sum(c.recommended for c in plan.channels) == 3
    assert all(c.caption for c in plan.channels if c.recommended)


# ---------------- HTTP ----------------

def test_draft_and_channels_endpoints(fake_llm):
    fake_llm([draft_output()], target=service)
    r = client.post("/v1/posting/draft", json={"request": nassim_request().model_dump(), "terms": nassim_terms().model_dump()})
    assert r.status_code == 200 and r.json()["ready"] is False
    posting = r.json()["posting"]

    fake_llm([channels_output()], target=service)
    r = client.post("/v1/posting/channels", json={"posting": posting, "request": nassim_request().model_dump()})
    assert r.status_code == 200 and r.json()["channels"][0]["recommended"] is True


def test_catalog_and_completeness_cost_nothing():
    assert len(client.get("/v1/posting/channels/catalog").json()) == len(CHANNELS)
    posting, _, _ = build(draft_output())
    r = client.post("/v1/posting/completeness", json={"posting": posting.model_dump(), "request": nassim_request().model_dump()})
    assert r.status_code == 200 and r.json()["ready"] is False


def test_draft_endpoint_502_on_garbage(fake_llm):
    fake_llm(["x", "x"], target=service)
    r = client.post("/v1/posting/draft", json={"request": nassim_request().model_dump()})
    assert r.status_code == 502


def test_language_is_normalized():
    for raw in ['"fr"', "FR", " fr ", "French"]:
        assert draft_output(language=raw).language == "fr"
