"""Final decision with a disagreement: blind votes, disagreement map, evidence board, options. Fakes only."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.assistant.backend import reset_backend, seed
from app.assistant.pending import reset_store
from app.decision import board as board_mod
from app.decision import fairness
from app.decision import options as options_mod
from app.decision.case import DecisionCase, Vote, contested, focus_requirements, reset_cases
from app.main import app
from scripts.samples import dev_request

JOB, CV = "JOB-DEV-01", "CV-0322"
HR = {"X-User-Id": "drh", "X-User-Role": "hr"}
MG = {"X-User-Id": "nassim", "X-User-Role": "manager"}
HR_VOTE = {"job_id": JOB, "cv_id": CV, "decision": "no_hire", "ratings": {"q1": 4, "q2": 3, "q3": 2, "q4": 1},
           "argument": "Son anglais oral est trop faible et il ne connaît pas Docker. Et puis je le sens pas."}
MG_VOTE = {"job_id": JOB, "cv_id": CV, "decision": "hire", "ratings": {"q1": 4, "q2": 3, "q3": 3, "q4": 3},
           "argument": "Le meilleur en React/Node de tous, Docker s'apprend en deux semaines."}


@pytest.fixture
def backend():
    b = seed(date(2026, 12, 21), use_db=False)
    b.items = {CV: [{"item_id": "e1", "text": "Développeur React/Node chez X", "quote": "React / Node.js"},
                    {"item_id": "l1", "text": "Anglais : intermédiaire", "quote": "Anglais B1"}]}
    reset_backend(b)
    reset_store()
    reset_cases()
    yield b
    reset_backend(None)
    reset_store()
    reset_cases()


@pytest.fixture
def client(backend):
    return TestClient(app)


def disagree(client):
    assert client.post("/v1/decision/vote", headers=HR, json=HR_VOTE).status_code == 200
    r = client.post("/v1/decision/vote", headers=MG, json=MG_VOTE)
    assert r.status_code == 200
    return r.json()


# ---------------- pure code ----------------

def _case(hr, mg, dh="no_hire", dm="hire"):
    c = DecisionCase(JOB, CV)
    c.votes = {"hr": Vote("a", dh, hr, "", None), "manager": Vote("b", dm, mg, "", None)}
    return c


def test_disagreement_map_and_focus():
    reqs = dev_request().requirements
    c = _case({"q1": 4, "q2": 3, "q3": 2, "q4": 1}, {"q1": 4, "q2": 3, "q3": 3, "q4": 3})
    assert [r["state"] for r in contested(c, reqs)] == ["agreed", "agreed", "contested", "contested"]
    assert focus_requirements(c, reqs) == ["q3", "q4"]
    same = _case({"q1": 4, "q2": 3, "q3": 3, "q4": 3}, {"q1": 4, "q2": 4, "q3": 3, "q4": 3})
    assert focus_requirements(same, reqs) == ["q2"]                    # ratings agree: the largest gap


def test_fairness_flags_without_false_alarms():
    kinds = {f["topic"] for f in fairness.flags("Elle est enceinte et trop jeune. Je le sens pas.")}
    assert kinds == {"family", "age", "impression"}
    assert fairness.flags("Un gros projet React, belle expérience, anglais B2, profil senior") == []


# ---------------- votes ----------------

def test_votes_are_blind_until_both_voted(client):
    r = client.post("/v1/decision/vote", headers=HR, json=HR_VOTE).json()
    assert r["voted"] == ["hr"] and r["votes"] == {} and r["status"] == "voting"
    assert client.post("/v1/decision/vote", headers=HR, json=HR_VOTE).status_code == 409
    r = client.post("/v1/decision/vote", headers=MG, json=MG_VOTE).json()
    assert r["status"] == "disagreement" and set(r["votes"]) == {"hr", "manager"}
    assert set(r["available_options"]) == {"targeted_test", "conditional_hire", "runner_up"}


def test_vote_validation_and_roles(client):
    bad = {**HR_VOTE, "ratings": {"q1": 4}}
    assert client.post("/v1/decision/vote", headers=HR, json=bad).status_code == 422
    ev = {"X-User-Id": "e", "X-User-Role": "evaluator_internal"}
    assert client.post("/v1/decision/vote", headers=ev, json=HR_VOTE).status_code == 403
    assert client.post("/v1/decision/vote", headers=HR, json={**HR_VOTE, "cv_id": "CV-0001"}).status_code == 404


def test_agreement_and_single_revote(client):
    disagree(client)
    assert client.post("/v1/decision/vote", headers=MG, json={**MG_VOTE, "decision": "hire"}).json()["status"] == "disagreement"
    assert client.post("/v1/decision/vote", headers=MG, json=MG_VOTE).status_code == 409   # one revote only
    r = client.post("/v1/decision/vote", headers=HR, json={**HR_VOTE, "decision": "hire"}).json()
    assert r["status"] == "agreed" and r["outcome"] == "hire" and len(r["history"]) == 4
    assert client.post("/v1/decision/vote", headers=HR, json=HR_VOTE).status_code == 409   # closed


# ---------------- evidence board ----------------

def _board_answer():
    return board_mod.BoardOutput.model_validate({
        "criteria": [{"requirement_id": "q3", "summary": "Pas d'expérience Docker, compréhension rapide.",
                      "evidence_ids": ["EVAL-0322-q3"]},
                     {"requirement_id": "q4", "summary": "Écrit correct, oral hésitant.",
                      "evidence_ids": ["EVAL-0322-q4", "l1", "x99"]},
                     {"requirement_id": "q1", "summary": "not contested", "evidence_ids": []}],
        "claims": [{"side": "hr", "claim": "Anglais oral trop faible", "requirement_id": "q4", "support": "supported",
                    "evidence_ids": ["EVAL-0322-q4"]},
                   {"side": "hr", "claim": "Je ne le sens pas", "requirement_id": "none", "support": "no_evidence"},
                   {"side": "manager", "claim": "Le meilleur en React", "requirement_id": "q1",
                    "support": "supported", "evidence_ids": ["made-up"]}],
    })


def test_board_guards_and_flags(client, fake_llm):
    disagree(client)
    fake = fake_llm([_board_answer()], target=board_mod)
    r = client.post("/v1/decision/board", headers=HR, json={"job_id": JOB, "cv_id": CV})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["focus"] == ["q3", "q4"] and [c["requirement_id"] for c in b["criteria"]] == ["q3", "q4"]
    assert b["criteria"][1]["evidence_ids"] == ["EVAL-0322-q4", "l1"]                     # x99 dropped
    off = [c for c in b["claims"] if c["off_criteria"]]
    assert len(off) == 1 and off[0]["claim"] == "Je ne le sens pas"
    react = next(c for c in b["claims"] if c["side"] == "manager")
    assert react["support"] == "no_evidence" and react["evidence_ids"] == []              # invented id: not supported
    assert {f["topic"] for f in b["flags"]["hr"]} == {"impression"} and b["flags"]["manager"] == []
    q4 = b["evidence"]["q4"]
    assert q4[0]["id"] == "REQ-q4" and "NICE_TO_HAVE" in q4[0]["text"]                    # the approved request
    assert q4[1]["source"] == "evaluation" and q4[1]["score"] == 2 and "Lina Rahmani" in q4[1]["text"]
    assert "deux semaines" in b["evidence"]["q3"][0]["text"]
    client.post("/v1/decision/board", headers=MG, json={"job_id": JOB, "cv_id": CV})       # cached: no 2nd call
    assert fake.calls == 1


def test_board_needs_both_votes(client):
    client.post("/v1/decision/vote", headers=HR, json=HR_VOTE)
    assert client.post("/v1/decision/board", headers=HR, json={"job_id": JOB, "cv_id": CV}).status_code == 409


# ---------------- options ----------------

def _options_answer():
    return options_mod.OptionsOutput.model_validate({
        "questions": [{"requirement_id": "q4", "question": "Expliquez votre dernier projet en anglais", "look_for": "x"},
                      {"requirement_id": "q3", "question": "Écrivez un Dockerfile pour une API Node", "look_for": "y"},
                      {"requirement_id": "q1", "question": "hors sujet", "look_for": "z"}],
        "onboarding": [{"requirement_id": "q3", "action": "Formation Docker de 2 jours", "check": "déploie seul"},
                       {"requirement_id": "q4", "action": "Cours d'anglais oral", "check": "présente une démo"}],
    })


def test_options_comparison_and_guards(client, fake_llm):
    disagree(client)
    fake_llm([_options_answer()], target=options_mod)
    o = client.post("/v1/decision/options", headers=HR, json={"job_id": JOB, "cv_id": CV}).json()
    assert o["available"] == ["targeted_test", "conditional_hire", "runner_up"]
    assert [q["requirement_id"] for q in o["questions"]] == ["q4", "q3"]                  # q1 not contested
    assert len(o["onboarding"]) == 2
    assert [c["cv_id"] for c in o["comparison"]][0] == "CV-0143"                           # better on q3+q4
    assert next(c for c in o["comparison"] if c["current"])["contested_avg"] == 2


def test_no_conditional_hire_when_a_must_have_is_contested(client):
    client.post("/v1/decision/vote", headers=HR, json={**HR_VOTE, "ratings": {"q1": 2, "q2": 3, "q3": 3, "q4": 3}})
    r = client.post("/v1/decision/vote", headers=MG, json=MG_VOTE).json()
    assert "conditional_hire" not in r["available_options"]


# ---------------- resolution ----------------

def test_both_must_pick_the_same_option(client):
    disagree(client)
    r = client.post("/v1/decision/choose", headers=HR, json={"job_id": JOB, "cv_id": CV, "option": "runner_up"}).json()
    assert r["status"] == "disagreement" and r["choices"] == {"hr": "runner_up"}
    r = client.post("/v1/decision/choose", headers=MG, json={"job_id": JOB, "cv_id": CV, "option": "conditional_hire"}).json()
    assert r["status"] == "disagreement"
    client.post("/v1/decision/choose", headers=HR, json={"job_id": JOB, "cv_id": CV, "option": "conditional_hire"})
    r = client.get("/v1/decision/case", headers=HR, params={"job_id": JOB, "cv_id": CV}).json()
    assert r["status"] == "conditional_hire" and r["outcome"] == "hire_conditional"


def test_targeted_test_flow_ends_without_hire_if_still_no_agreement(client, backend, monkeypatch):
    from app.assistant import questions
    monkeypatch.setattr(questions, "generate", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("skip")))
    disagree(client)
    body = {"job_id": JOB, "cv_id": CV, "option": "targeted_test", "today": "2026-12-21"}
    client.post("/v1/decision/choose", headers=HR, json=body)
    r = client.post("/v1/decision/choose", headers=MG, json=body).json()
    assert r["status"] == "targeted_test" and r["pending_action"]["plan"][0]["interview"] == "Entretien ciblé"

    # HR confirms the targeted interview with the scheduling agent's endpoint
    c = client.post(f"/v1/assistant/confirm/{r['pending_action_id']}", headers=HR)
    assert c.status_code == 200 and c.json()["interviews"][0]["requirement_ids"] == ["q3", "q4"]

    ev = {"X-User-Id": "EV-4", "X-User-Role": "evaluator_internal"}
    added = client.post("/v1/decision/evaluations", headers=ev,
                        json={"job_id": JOB, "cv_id": CV, "scores": [{"requirement_id": "q4", "score": 2, "comment": "toujours hésitant"}]})
    assert added.status_code == 200 and len(backend.list_evaluations(JOB, CV)) == 5

    client.post("/v1/decision/vote", headers=HR, json=HR_VOTE)
    r = client.post("/v1/decision/vote", headers=MG, json=MG_VOTE).json()
    assert r["status"] == "no_agreement" and r["outcome"] == "no_hire"
