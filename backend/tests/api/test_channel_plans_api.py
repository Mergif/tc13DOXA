"""Recruiter decision on versions, channel catalog and channel plans, through HTTP, with a fake AI."""


import pytest

from app.integrations.ai_client import AIServiceError
from app.models.enums import JobPostingStatus
from app.models.user import UserRole
from tests.api.conftest import JOB_REQUEST_JSON, TERMS, new_posting
from tests.integrations.test_ai_client import CHANNELS_OK, DRAFT_OK

API = "/api/v1/postings"


def with_version(client, headers, request_id, ai=None, ready=True):
    if ai is not None and not ready:
        ai.draft = {**DRAFT_OK, "missing": ["no location"], "ready": False}
    posting = new_posting(client, headers, request_id)
    version = client.post(f"{API}/{posting['id']}/draft", json={"terms": TERMS}, headers=headers).json()
    return posting, version


def approved(client, headers, request_id):
    posting, version = with_version(client, headers, request_id)
    r = client.post(f"{API}/{posting['id']}/versions/{version['id']}/approve", json={}, headers=headers)
    assert r.status_code == 200, r.text
    return posting, r.json()


def new_plan(client, headers, posting, version, **body):
    r = client.post(f"{API}/{posting['id']}/versions/{version['id']}/channel-plans", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


# --------------------------------------------------------------------------- #
# Recruiter decision on a version
# --------------------------------------------------------------------------- #
def test_approve_ready_version(client, recruiter, request_ready):
    posting, version = with_version(client, recruiter, request_ready.id)
    r = client.post(f"{API}/{posting['id']}/versions/{version['id']}/approve", json={"comment": " OK "}, headers=recruiter)
    assert r.status_code == 200
    assert (r.json()["decision"], r.json()["decision_comment"]) == ("approved", "OK") and r.json()["decided_by"]


def test_not_ready_version_cannot_be_approved(client, recruiter, request_ready, ai):
    posting, version = with_version(client, recruiter, request_ready.id, ai, ready=False)
    r = client.post(f"{API}/{posting['id']}/versions/{version['id']}/approve", json={}, headers=recruiter)
    assert r.status_code == 409 and "no location" in r.json()["detail"]


def test_not_ready_version_can_be_refused(client, recruiter, request_ready, ai):
    posting, version = with_version(client, recruiter, request_ready.id, ai, ready=False)
    r = client.post(f"{API}/{posting['id']}/versions/{version['id']}/refuse", json={"comment": "Trop long"},
                    headers=recruiter)
    assert r.status_code == 200 and r.json()["decision"] == "refused"


def test_decision_is_final(client, recruiter, request_ready):
    posting, version = approved(client, recruiter, request_ready.id)
    r = client.post(f"{API}/{posting['id']}/versions/{version['id']}/refuse", json={}, headers=recruiter)
    assert r.status_code == 409 and "already approved" in r.json()["detail"]


def test_only_current_version_can_be_decided(client, recruiter, request_ready):
    posting, v1 = with_version(client, recruiter, request_ready.id)
    client.post(f"{API}/{posting['id']}/regenerate", json={"instruction": "Plus court"}, headers=recruiter)
    r = client.post(f"{API}/{posting['id']}/versions/{v1['id']}/approve", json={}, headers=recruiter)
    assert r.status_code == 409 and "not the current version" in r.json()["detail"]


@pytest.mark.parametrize("role", [UserRole.HR_DIRECTOR, UserRole.MANAGER])
def test_only_recruiter_decides_versions(client, as_, recruiter, request_ready, role):
    posting, version = with_version(client, recruiter, request_ready.id)
    headers, _ = as_(role)
    assert client.post(f"{API}/{posting['id']}/versions/{version['id']}/approve", json={}, headers=headers).status_code == 403


# --------------------------------------------------------------------------- #
# Catalog
# --------------------------------------------------------------------------- #
def test_catalog_for_staff_only(client, recruiter, as_, ai):
    r = client.get(f"{API}/channel-catalog", headers=recruiter)
    assert r.status_code == 200 and r.json()[0]["id"] == "linkedin"
    hrd, _ = as_(UserRole.HR_DIRECTOR)
    assert client.get(f"{API}/channel-catalog", headers=hrd).status_code == 200
    candidate, _ = as_(UserRole.CANDIDATE)
    assert client.get(f"{API}/channel-catalog", headers=candidate).status_code == 403


def test_catalog_when_ai_down(client, recruiter, ai):
    ai.error = AIServiceError(503, "The AI service is unreachable at http://localhost:8001")
    assert client.get(f"{API}/channel-catalog", headers=recruiter).status_code == 503


# --------------------------------------------------------------------------- #
# Generating plans
# --------------------------------------------------------------------------- #
def test_plan_is_saved_with_ai_captions(client, recruiter, request_ready, ai):
    posting, version = approved(client, recruiter, request_ready.id)
    plan = new_plan(client, recruiter, posting, version)
    assert (plan["decision"], plan["tokens"], plan["strategy_note"]) == ("pending", 1500, "LinkedIn d'abord")
    linkedin, ouedkniss = plan["channels"]
    assert linkedin == {
        "channel_id": "linkedin", "name": "LinkedIn", "type": "professional_network", "fit": "high",
        "reason": "Profils data actifs", "recommended": True, "ai_caption": "On recrute ! ...", "selected": True,
        "final_caption": "On recrute ! ...", "published_at": None, "external_url": None,
    }
    assert (ouedkniss["selected"], ouedkniss["ai_caption"], ouedkniss["final_caption"]) == (False, None, None)
    name, sent = ai.calls[-1]
    assert name == "channels" and sent["posting"].title == version["content"]["title"] and sent["channels"] == []


def test_forced_channels_are_sent_and_selected(client, recruiter, request_ready, ai):
    posting, version = approved(client, recruiter, request_ready.id)
    plan = new_plan(client, recruiter, posting, version, channels=["ouedkniss", " ouedkniss ", ""])
    assert ai.calls[-1][1]["channels"] == ["ouedkniss"]
    assert [c["selected"] for c in plan["channels"]] == [True, True]


def test_asking_again_keeps_previous_plans(client, recruiter, request_ready, ai):
    posting, version = approved(client, recruiter, request_ready.id)  # the approval made an automatic plan
    automatic = client.get(f"{API}/{posting['id']}/versions/{version['id']}/channel-plans", headers=recruiter).json()
    first = new_plan(client, recruiter, posting, version)
    ai.channels = {**CHANNELS_OK, "strategy_note": "Autre approche"}
    second = new_plan(client, recruiter, posting, version)
    plans = client.get(f"{API}/{posting['id']}/versions/{version['id']}/channel-plans", headers=recruiter).json()
    assert len(automatic) == 1
    assert {p["id"] for p in plans} == {automatic[0]["id"], first["id"], second["id"]}
    again = client.get(f"{API}/{posting['id']}/channel-plans/{first['id']}", headers=recruiter).json()
    assert again["strategy_note"] == "LinkedIn d'abord"


def test_plan_needs_approved_version(client, recruiter, request_ready, ai):
    posting, version = with_version(client, recruiter, request_ready.id)
    r = client.post(f"{API}/{posting['id']}/versions/{version['id']}/channel-plans", json={}, headers=recruiter)
    assert r.status_code == 409 and "Approve version 1" in r.json()["detail"]
    assert [c[0] for c in ai.calls] == ["draft"]


def test_plan_needs_current_version(client, recruiter, request_ready, ai):
    posting, v1 = approved(client, recruiter, request_ready.id)
    client.post(f"{API}/{posting['id']}/regenerate", json={"instruction": "x"}, headers=recruiter)
    r = client.post(f"{API}/{posting['id']}/versions/{v1['id']}/channel-plans", json={}, headers=recruiter)
    assert r.status_code == 409


def test_ai_failure_saves_no_plan(client, recruiter, request_ready, ai):
    posting, version = with_version(client, recruiter, request_ready.id)
    ai.error = AIServiceError(502, "The AI provider failed: quota exceeded")
    # the approval itself succeeds; its automatic plan fails quietly (notification, no plan)
    r = client.post(f"{API}/{posting['id']}/versions/{version['id']}/approve", json={}, headers=recruiter)
    assert r.status_code == 200
    r = client.post(f"{API}/{posting['id']}/versions/{version['id']}/channel-plans", json={}, headers=recruiter)
    assert r.status_code == 502 and "quota" in r.json()["detail"]
    ai.error = None
    assert client.get(f"{API}/{posting['id']}/versions/{version['id']}/channel-plans", headers=recruiter).json() == []


def test_ai_answer_discarded_if_version_changed_meanwhile(client, recruiter, request_ready, ai, session):
    from uuid import UUID

    from app.models import JobPosting
    from tests.conftest import now

    posting, version = approved(client, recruiter, request_ready.id)

    def cancel():
        p = session.get(JobPosting, UUID(posting["id"]))
        p.status, p.closed_at = JobPostingStatus.CANCELLED, now()
        session.flush()

    ai.during_call = cancel
    r = client.post(f"{API}/{posting['id']}/versions/{version['id']}/channel-plans", json={}, headers=recruiter)
    assert r.status_code == 409 and "discarded" in r.json()["detail"]


def test_only_recruiter_generates_plans(client, as_, recruiter, request_ready, ai):
    posting, version = approved(client, recruiter, request_ready.id)
    hrd, _ = as_(UserRole.HR_DIRECTOR)
    r = client.post(f"{API}/{posting['id']}/versions/{version['id']}/channel-plans", json={}, headers=hrd)
    assert r.status_code == 403


# --------------------------------------------------------------------------- #
# Editing a plan
# --------------------------------------------------------------------------- #
def test_recruiter_selects_and_edits_caption_ai_caption_kept(client, recruiter, request_ready):
    posting, version = approved(client, recruiter, request_ready.id)
    plan = new_plan(client, recruiter, posting, version)
    r = client.patch(f"{API}/{posting['id']}/channel-plans/{plan['id']}", headers=recruiter, json={"channels": [
        {"channel_id": "linkedin", "final_caption": "  Rejoignez notre équipe Finance !  "},
        {"channel_id": "ouedkniss", "selected": True, "final_caption": "Analyste data - Alger"},
    ]})
    assert r.status_code == 200, r.text
    linkedin, ouedkniss = r.json()["channels"]
    assert (linkedin["ai_caption"], linkedin["final_caption"], linkedin["selected"]) == (
        "On recrute ! ...", "Rejoignez notre équipe Finance !", True)
    assert (ouedkniss["selected"], ouedkniss["ai_caption"], ouedkniss["final_caption"]) == (True, None, "Analyste data - Alger")


def test_partial_change_keeps_other_fields(client, recruiter, request_ready):
    posting, version = approved(client, recruiter, request_ready.id)
    plan = new_plan(client, recruiter, posting, version)
    r = client.patch(f"{API}/{posting['id']}/channel-plans/{plan['id']}", headers=recruiter,
                     json={"channels": [{"channel_id": "linkedin", "selected": False}]})
    linkedin = r.json()["channels"][0]
    assert (linkedin["selected"], linkedin["final_caption"]) == (False, "On recrute ! ...")
    r = client.patch(f"{API}/{posting['id']}/channel-plans/{plan['id']}", headers=recruiter,
                     json={"channels": [{"channel_id": "linkedin", "final_caption": ""}]})
    assert r.json()["channels"][0]["final_caption"] is None


@pytest.mark.parametrize("changes, message", [
    ([{"channel_id": "tiktok", "selected": True}], "Unknown channel"),
    ([{"channel_id": "linkedin", "selected": True}, {"channel_id": "linkedin", "selected": False}], "twice"),
])
def test_invalid_changes_refused(client, recruiter, request_ready, changes, message):
    posting, version = approved(client, recruiter, request_ready.id)
    plan = new_plan(client, recruiter, posting, version)
    r = client.patch(f"{API}/{posting['id']}/channel-plans/{plan['id']}", headers=recruiter, json={"channels": changes})
    assert r.status_code == 422 and message in r.json()["detail"]


def test_ai_fields_cannot_be_sent(client, recruiter, request_ready):
    posting, version = approved(client, recruiter, request_ready.id)
    plan = new_plan(client, recruiter, posting, version)
    r = client.patch(f"{API}/{posting['id']}/channel-plans/{plan['id']}", headers=recruiter,
                     json={"channels": [{"channel_id": "linkedin", "ai_caption": "hacked"}]})
    assert r.status_code == 422


def test_plan_of_older_version_cannot_be_edited(client, recruiter, request_ready, ai):
    posting, version = approved(client, recruiter, request_ready.id)
    plan = new_plan(client, recruiter, posting, version)
    client.post(f"{API}/{posting['id']}/versions", json={"content": version["content"]}, headers=recruiter)
    r = client.patch(f"{API}/{posting['id']}/channel-plans/{plan['id']}", headers=recruiter,
                     json={"channels": [{"channel_id": "linkedin", "selected": False}]})
    assert r.status_code == 409 and "older version" in r.json()["detail"]


def test_plan_of_another_posting_is_404(client, recruiter, request_ready, make):
    posting, version = approved(client, recruiter, request_ready.id)
    other, other_version = approved(client, recruiter, make.approved_request(job_request=JOB_REQUEST_JSON).id)
    other_plan = new_plan(client, recruiter, other, other_version)
    assert client.get(f"{API}/{posting['id']}/channel-plans/{other_plan['id']}", headers=recruiter).status_code == 404
    r = client.patch(f"{API}/{posting['id']}/channel-plans/{other_plan['id']}", headers=recruiter,
                     json={"channels": [{"channel_id": "linkedin", "selected": False}]})
    assert r.status_code == 404


def test_manager_reads_but_cannot_edit_plans(client, as_, recruiter, make):
    manager_headers, manager = as_(UserRole.MANAGER)
    posting, version = approved(client, recruiter, make.approved_request(manager=manager, job_request=JOB_REQUEST_JSON).id)
    plan = new_plan(client, recruiter, posting, version)
    assert client.get(f"{API}/{posting['id']}/channel-plans/{plan['id']}", headers=manager_headers).status_code == 200
    r = client.patch(f"{API}/{posting['id']}/channel-plans/{plan['id']}", headers=manager_headers,
                     json={"channels": [{"channel_id": "linkedin", "selected": False}]})
    assert r.status_code == 403
