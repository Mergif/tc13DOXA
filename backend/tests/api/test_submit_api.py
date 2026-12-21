"""Recruiter decision on channel plans and submission to the HR Director, through HTTP, with a fake AI."""

import uuid

import pytest
from sqlmodel import select

from app.models import Notification
from app.models.enums import JobPostingStatus, NotificationType
from app.models.user import UserRole
from tests.api.conftest import JOB_REQUEST_JSON
from tests.api.test_channel_plans_api import API, approved, new_plan


def plan_url(posting, plan, action=""):
    return f"{API}/{posting['id']}/channel-plans/{plan['id']}" + (f"/{action}" if action else "")


def ready_to_submit(client, headers, request_id):
    """Posting with an approved current version and an approved plan."""
    posting, version = approved(client, headers, request_id)
    plan = new_plan(client, headers, posting, version)
    r = client.post(plan_url(posting, plan, "approve"), json={}, headers=headers)
    assert r.status_code == 200, r.text
    return posting, version, r.json()


# --------------------------------------------------------------------------- #
# Recruiter decision on a plan
# --------------------------------------------------------------------------- #
def test_approve_plan_freezes_selection(client, recruiter, request_ready):
    posting, version = approved(client, recruiter, request_ready.id)
    plan = new_plan(client, recruiter, posting, version)
    r = client.post(plan_url(posting, plan, "approve"), json={"comment": "LinkedIn seulement"}, headers=recruiter)
    assert r.status_code == 200 and r.json()["decision"] == "approved" and r.json()["decided_by"]
    r = client.patch(plan_url(posting, plan), json={"channels": [{"channel_id": "linkedin", "selected": False}]},
                     headers=recruiter)
    assert r.status_code == 409 and "already approved" in r.json()["detail"]


def test_approve_needs_a_selected_channel(client, recruiter, request_ready):
    posting, version = approved(client, recruiter, request_ready.id)
    plan = new_plan(client, recruiter, posting, version)
    client.patch(plan_url(posting, plan), json={"channels": [{"channel_id": "linkedin", "selected": False}]},
                 headers=recruiter)
    r = client.post(plan_url(posting, plan, "approve"), json={}, headers=recruiter)
    assert r.status_code == 409 and "at least one" in r.json()["detail"]


def test_approve_needs_captions_for_selected_channels(client, recruiter, request_ready):
    posting, version = approved(client, recruiter, request_ready.id)
    plan = new_plan(client, recruiter, posting, version)
    client.patch(plan_url(posting, plan), json={"channels": [{"channel_id": "ouedkniss", "selected": True}]},
                 headers=recruiter)  # selected, but the AI wrote no caption for it
    r = client.post(plan_url(posting, plan, "approve"), json={}, headers=recruiter)
    assert r.status_code == 409 and "ouedkniss" in r.json()["detail"]


def test_refuse_plan_then_ask_for_another(client, recruiter, request_ready):
    posting, version = approved(client, recruiter, request_ready.id)
    plan = new_plan(client, recruiter, posting, version)
    r = client.post(plan_url(posting, plan, "refuse"), json={"comment": "Pas assez local"}, headers=recruiter)
    assert r.status_code == 200 and r.json()["decision"] == "refused"
    assert client.post(plan_url(posting, plan, "approve"), json={}, headers=recruiter).status_code == 409
    new_plan(client, recruiter, posting, version)  # another plan is still possible


def test_only_recruiter_decides_plans(client, as_, recruiter, request_ready):
    posting, version = approved(client, recruiter, request_ready.id)
    plan = new_plan(client, recruiter, posting, version)
    hrd, _ = as_(UserRole.HR_DIRECTOR)
    assert client.post(plan_url(posting, plan, "approve"), json={}, headers=hrd).status_code == 403


# --------------------------------------------------------------------------- #
# Submission
# --------------------------------------------------------------------------- #
def test_submit_sends_version_and_plan_to_hr(client, recruiter, request_ready, make, session):
    hrd = make.user(UserRole.HR_DIRECTOR)
    inactive_hrd = make.user(UserRole.HR_DIRECTOR, is_active=False)
    posting, version, plan = ready_to_submit(client, recruiter, request_ready.id)
    r = client.post(f"{API}/{posting['id']}/submit", json={}, headers=recruiter)
    assert r.status_code == 200, r.text
    detail = r.json()
    assert detail["status"] == "pending_hr" and detail["submitted_at"]
    assert detail["channel_plan_id"] == plan["id"] and detail["channel_plan"]["channels"][0]["selected"]
    assert detail["current_version"]["id"] == version["id"]

    notes = session.exec(select(Notification).where(
        Notification.recruitment_request_id == request_ready.id,
        Notification.notification_type != NotificationType.AI_TASK_COMPLETED)).all()  # automatic channel plan
    recipients = {n.recipient_id for n in notes}
    assert hrd.id in recipients and inactive_hrd.id not in recipients
    assert all(n.notification_type == NotificationType.POSTING_SUBMITTED for n in notes)
    assert "LinkedIn" in notes[0].message


def test_submit_uses_the_chosen_plan(client, recruiter, request_ready):
    posting, version, first = ready_to_submit(client, recruiter, request_ready.id)
    second = new_plan(client, recruiter, posting, version)
    client.post(plan_url(posting, second, "approve"), json={}, headers=recruiter)
    r = client.post(f"{API}/{posting['id']}/submit", json={"channel_plan_id": first["id"]}, headers=recruiter)
    assert r.json()["channel_plan_id"] == first["id"]


def test_submit_defaults_to_last_approved_plan(client, recruiter, request_ready):
    posting, version, first = ready_to_submit(client, recruiter, request_ready.id)
    second = new_plan(client, recruiter, posting, version)
    client.post(plan_url(posting, second, "approve"), json={}, headers=recruiter)
    assert client.post(f"{API}/{posting['id']}/submit", json={}, headers=recruiter).json()["channel_plan_id"] == second["id"]


def test_submit_without_approved_plan_refused(client, recruiter, request_ready):
    posting, version = approved(client, recruiter, request_ready.id)
    pending = new_plan(client, recruiter, posting, version)
    r = client.post(f"{API}/{posting['id']}/submit", json={}, headers=recruiter)
    assert r.status_code == 409 and "Approve a channel plan" in r.json()["detail"]
    r = client.post(f"{API}/{posting['id']}/submit", json={"channel_plan_id": pending["id"]}, headers=recruiter)
    assert r.status_code == 409 and "pending" in r.json()["detail"]


def test_submit_without_approved_version_refused(client, recruiter, request_ready):
    from tests.api.test_channel_plans_api import with_version

    posting, _ = with_version(client, recruiter, request_ready.id)
    r = client.post(f"{API}/{posting['id']}/submit", json={}, headers=recruiter)
    assert r.status_code == 409 and "Approve version 1" in r.json()["detail"]


def test_plan_of_older_version_cannot_be_submitted(client, recruiter, request_ready):
    posting, version, plan = ready_to_submit(client, recruiter, request_ready.id)
    client.post(f"{API}/{posting['id']}/regenerate", json={"instruction": "x"}, headers=recruiter)  # v2 pending
    r = client.post(f"{API}/{posting['id']}/submit", json={"channel_plan_id": plan["id"]}, headers=recruiter)
    assert r.status_code == 409


def test_unknown_plan_is_404(client, recruiter, request_ready):
    posting, _, _ = ready_to_submit(client, recruiter, request_ready.id)
    r = client.post(f"{API}/{posting['id']}/submit", json={"channel_plan_id": str(uuid.uuid4())}, headers=recruiter)
    assert r.status_code == 404


def test_everything_frozen_while_with_hr(client, recruiter, request_ready, ai):
    posting, version, plan = ready_to_submit(client, recruiter, request_ready.id)
    client.post(f"{API}/{posting['id']}/submit", json={}, headers=recruiter)
    calls_before = len(ai.calls)
    for method, url, body in [
        ("post", f"{API}/{posting['id']}/submit", {}),
        ("post", f"{API}/{posting['id']}/regenerate", {"instruction": "x"}),
        ("post", f"{API}/{posting['id']}/versions", {"content": version["content"]}),
        ("post", f"{API}/{posting['id']}/versions/{version['id']}/channel-plans", {}),
        ("patch", plan_url(posting, plan), {"channels": [{"channel_id": "linkedin", "selected": False}]}),
    ]:
        r = getattr(client, method)(url, json=body, headers=recruiter)
        assert r.status_code == 409, (url, r.text)
    assert len(ai.calls) == calls_before


@pytest.mark.parametrize("role", [UserRole.HR_DIRECTOR, UserRole.MANAGER])
def test_only_recruiter_submits(client, as_, recruiter, request_ready, role):
    posting, _, _ = ready_to_submit(client, recruiter, request_ready.id)
    headers, _ = as_(role)
    assert client.post(f"{API}/{posting['id']}/submit", json={}, headers=headers).status_code == 403


def test_resubmission_after_hr_refusal_with_new_plan(client, recruiter, make, session):
    posting = make.posting(status=JobPostingStatus.HR_REFUSED,
                           request=make.approved_request(job_request=JOB_REQUEST_JSON))
    detail = client.get(f"{API}/{posting.id}", headers=recruiter).json()
    version = detail["current_version"]
    p = {"id": str(posting.id)}
    plan = new_plan(client, recruiter, p, version)
    client.post(plan_url(p, plan, "approve"), json={}, headers=recruiter)
    r = client.post(f"{API}/{posting.id}/submit", json={}, headers=recruiter)
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["channel_plan_id"], r.json()["hr_comment"]) == (
        "pending_hr", plan["id"], "Salary range too vague")
    note = session.exec(select(Notification).where(
        Notification.recruitment_request_id == posting.recruitment_request_id)).first()
    assert note is not None and note.message.startswith("Resubmitted")
