"""HR Director decision, publication, channel publication record, close and cancel, through HTTP."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from app.integrations.ai_schemas import Terms
from app.models import JobPosting, Notification, RecruitmentRequest
from app.models.enums import NotificationType
from app.models.user import UserRole
from tests.api.conftest import JOB_REQUEST_JSON, TERMS
from tests.api.test_channel_plans_api import API, new_plan
from tests.api.test_submit_api import plan_url, ready_to_submit


def in_days(days: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


@pytest.fixture()
def hrd(as_):
    return as_(UserRole.HR_DIRECTOR)[0]


@pytest.fixture()
def submitted(client, recruiter, request_ready):
    posting, version, plan = ready_to_submit(client, recruiter, request_ready.id)
    r = client.post(f"{API}/{posting['id']}/submit", json={}, headers=recruiter)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def hr_approved(client, hrd, submitted):
    r = client.post(f"{API}/{submitted['id']}/hr-approve", json={}, headers=hrd)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def published(client, recruiter, hr_approved):
    r = client.post(f"{API}/{hr_approved['id']}/publish", json={"application_deadline": in_days(30)}, headers=recruiter)
    assert r.status_code == 200, r.text
    return r.json()


def notes(session, request_id, kind):
    return session.exec(select(Notification).where(
        Notification.recruitment_request_id == request_id, Notification.notification_type == kind)).all()


# --------------------------------------------------------------------------- #
# HR Director
# --------------------------------------------------------------------------- #
def test_hr_approves_and_recruiter_is_notified(client, hrd, submitted, session):
    r = client.post(f"{API}/{submitted['id']}/hr-approve", json={"comment": "Parfait"}, headers=hrd)
    assert r.status_code == 200
    body = r.json()
    assert (body["status"], body["hr_comment"]) == ("hr_approved", "Parfait") and body["hr_decided_by"]
    [note] = notes(session, submitted["recruitment_request_id"], NotificationType.POSTING_REVIEWED)
    assert str(note.recipient_id) == submitted["created_by"] and note.title.startswith("Approved")


def test_hr_refuses_with_comment(client, hrd, submitted, session):
    r = client.post(f"{API}/{submitted['id']}/hr-refuse", json={"comment": "  Salaire trop vague  "}, headers=hrd)
    assert r.status_code == 200
    assert (r.json()["status"], r.json()["hr_comment"]) == ("hr_refused", "Salaire trop vague")
    [note] = notes(session, submitted["recruitment_request_id"], NotificationType.POSTING_REVIEWED)
    assert "Salaire trop vague" in note.message


@pytest.mark.parametrize("body", [{}, {"comment": "   "}])
def test_hr_refusal_needs_comment(client, hrd, submitted, body):
    assert client.post(f"{API}/{submitted['id']}/hr-refuse", json=body, headers=hrd).status_code == 422


def test_hr_decides_only_submitted_postings(client, hrd, recruiter, request_ready):
    posting, _, _ = ready_to_submit(client, recruiter, request_ready.id)  # not submitted
    r = client.post(f"{API}/{posting['id']}/hr-approve", json={}, headers=hrd)
    assert r.status_code == 409 and "draft" in r.json()["detail"]


def test_hr_decision_is_final(client, hrd, hr_approved):
    assert client.post(f"{API}/{hr_approved['id']}/hr-refuse", json={"comment": "x"}, headers=hrd).status_code == 409


@pytest.mark.parametrize("role", [UserRole.RECRUITER, UserRole.MANAGER, UserRole.INTERNAL_EVALUATOR])
def test_only_hr_director_decides(client, as_, submitted, role):
    headers, _ = as_(role)
    assert client.post(f"{API}/{submitted['id']}/hr-approve", json={}, headers=headers).status_code == 403


def test_hr_sees_what_it_approves(client, hrd, submitted):
    detail = client.get(f"{API}/{submitted['id']}", headers=hrd).json()
    assert detail["current_version"]["decision"] == "approved"
    assert detail["channel_plan"]["decision"] == "approved"
    assert [c["channel_id"] for c in detail["channel_plan"]["channels"] if c["selected"]] == ["linkedin"]


# --------------------------------------------------------------------------- #
# Publication
# --------------------------------------------------------------------------- #
def test_publish_notifies_the_manager(client, recruiter, hr_approved, session):
    deadline = in_days(21)
    r = client.post(f"{API}/{hr_approved['id']}/publish", json={"application_deadline": deadline}, headers=recruiter)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "published" and body["published_at"]
    assert datetime.fromisoformat(body["application_deadline"]) == datetime.fromisoformat(deadline)
    request = session.get(RecruitmentRequest, hr_approved["recruitment_request_id"])
    [note] = notes(session, request.id, NotificationType.POSTING_PUBLISHED)
    assert note.recipient_id == request.requested_by


def test_publish_needs_hr_approval(client, recruiter, submitted):
    r = client.post(f"{API}/{submitted['id']}/publish", json={"application_deadline": in_days(30)}, headers=recruiter)
    assert r.status_code == 409 and "pending_hr" in r.json()["detail"]


@pytest.mark.parametrize("deadline, status", [
    (in_days(-1), 422),
    ("2027-03-31T23:59:00", 422),  # no timezone
])
def test_publish_needs_future_deadline_with_timezone(client, recruiter, hr_approved, deadline, status):
    r = client.post(f"{API}/{hr_approved['id']}/publish", json={"application_deadline": deadline}, headers=recruiter)
    assert r.status_code == status


def test_hr_director_cannot_publish(client, hrd, hr_approved):
    assert client.post(f"{API}/{hr_approved['id']}/publish", json={"application_deadline": in_days(5)},
                       headers=hrd).status_code == 403


def test_published_posting_accepts_applications(published, make, session):
    posting = session.get(JobPosting, uuid.UUID(published["id"]))
    application = make.application(posting=posting)  # database trigger checks PUBLISHED + deadline
    assert application.id


# --------------------------------------------------------------------------- #
# Channel publication record
# --------------------------------------------------------------------------- #
def test_record_where_a_channel_was_posted(client, recruiter, published):
    r = client.post(f"{API}/{published['id']}/publications", headers=recruiter,
                    json={"channel_id": "linkedin", "external_url": "https://www.linkedin.com/jobs/view/42"})
    assert r.status_code == 200, r.text
    linkedin = r.json()["channels"][0]
    assert linkedin["external_url"] == "https://www.linkedin.com/jobs/view/42" and linkedin["published_at"]
    assert linkedin["ai_caption"] == "On recrute ! ..."  # AI caption still intact


@pytest.mark.parametrize("body, status", [
    ({"channel_id": "ouedkniss"}, 409),                                       # not selected
    ({"channel_id": "tiktok"}, 422),                                          # not in the plan
    ({"channel_id": "linkedin", "external_url": "javascript:alert(1)"}, 422),
    ({"channel_id": "linkedin", "published_at": in_days(2)}, 422),            # in the future
])
def test_invalid_publication_records(client, recruiter, published, body, status):
    assert client.post(f"{API}/{published['id']}/publications", json=body, headers=recruiter).status_code == status


def test_publication_record_needs_published_posting(client, recruiter, hr_approved):
    r = client.post(f"{API}/{hr_approved['id']}/publications", json={"channel_id": "linkedin"}, headers=recruiter)
    assert r.status_code == 409


# --------------------------------------------------------------------------- #
# Close and cancel
# --------------------------------------------------------------------------- #
def test_close_stops_applications(client, recruiter, published, make, session):
    r = client.post(f"{API}/{published['id']}/close", headers=recruiter)
    assert r.status_code == 200 and r.json()["status"] == "closed" and r.json()["closed_at"]
    posting = session.get(JobPosting, uuid.UUID(published["id"]))
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            make.application(posting=posting)
    assert client.post(f"{API}/{published['id']}/close", headers=recruiter).status_code == 409


def test_cancel_frees_the_request_for_a_new_posting(client, recruiter, submitted):
    r = client.post(f"{API}/{submitted['id']}/cancel", headers=recruiter)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    r = client.post(API, json={"recruitment_request_id": submitted["recruitment_request_id"]}, headers=recruiter)
    assert r.status_code == 201


def test_published_posting_cannot_be_cancelled(client, recruiter, published):
    r = client.post(f"{API}/{published['id']}/cancel", headers=recruiter)
    assert r.status_code == 409 and "published" in r.json()["detail"]


# --------------------------------------------------------------------------- #
# The whole journey
# --------------------------------------------------------------------------- #
def test_full_journey_from_request_to_closed_posting(client, as_, ai, session, make):
    manager_h, manager = as_(UserRole.MANAGER)
    recruiter_h, _ = as_(UserRole.RECRUITER)
    hrd_h, _ = as_(UserRole.HR_DIRECTOR)

    # Steps 1-2: request (with the structured job_request) approved by HR
    request = client.post("/api/v1/recruitment/requests", headers=manager_h, json={
        "title": "Analyste de données", "description": "Besoin", "reason": "activity_increase",
        "responsibilities": "Reporting", "required_skills": [{"name": "SQL"}], "department": "Finance",
        "number_of_positions": 1, "job_request": JOB_REQUEST_JSON}).json()
    # HR's approval creates the posting and its first AI draft in the background (empty terms: not ready)
    ai.draft = {**ai.draft, "missing": ["terms: start_date is missing"], "ready": False}
    assert client.post(f"/api/v1/recruitment/requests/{request['id']}/approve", json={}, headers=hrd_h).status_code == 200

    # Step 3: automatic draft (not ready), regenerate with the terms (ready), approve
    listed = client.get(API, params={"recruitment_request_id": request["id"]}, headers=recruiter_h).json()
    posting = listed[0]
    v1 = client.get(f"{API}/{posting['id']}", headers=recruiter_h).json()["current_version"]
    assert v1["version_no"] == 1 and v1["ready"] is False and v1["terms"]["salary_range"] == ""
    assert client.post(f"{API}/{posting['id']}/versions/{v1['id']}/approve", json={}, headers=recruiter_h).status_code == 409
    ai.draft = {**ai.draft, "missing": [], "ready": True}
    v2 = client.post(f"{API}/{posting['id']}/regenerate", headers=recruiter_h,
                     json={"instruction": "Ajouter la date", "terms": TERMS}).json()
    assert client.post(f"{API}/{posting['id']}/versions/{v2['id']}/approve", json={}, headers=recruiter_h).status_code == 200

    # Step 4: the approval asked the AI for a channel plan in the background; caption edited, approved, submitted
    plan = client.get(f"{API}/{posting['id']}/versions/{v2['id']}/channel-plans", headers=recruiter_h).json()[0]
    client.patch(plan_url(posting, plan), headers=recruiter_h,
                 json={"channels": [{"channel_id": "linkedin", "final_caption": "Rejoignez-nous !"}]})
    assert client.post(plan_url(posting, plan, "approve"), json={}, headers=recruiter_h).status_code == 200
    assert client.post(f"{API}/{posting['id']}/submit", json={}, headers=recruiter_h).json()["status"] == "pending_hr"

    # HR refuses, recruiter asks for another plan, resubmits, HR approves
    client.post(f"{API}/{posting['id']}/hr-refuse", json={"comment": "Ajouter Emploitic"}, headers=hrd_h)
    plan2 = new_plan(client, recruiter_h, posting, v2, channels=["emploitic"])
    assert client.post(plan_url(posting, plan2, "approve"), json={}, headers=recruiter_h).status_code == 200
    assert client.post(f"{API}/{posting['id']}/submit", json={}, headers=recruiter_h).json()["channel_plan_id"] == plan2["id"]
    assert client.post(f"{API}/{posting['id']}/hr-approve", json={}, headers=hrd_h).json()["status"] == "hr_approved"

    # Publication, external post recorded, manager can follow, close
    assert client.post(f"{API}/{posting['id']}/publish", json={"application_deadline": in_days(30)},
                       headers=recruiter_h).json()["status"] == "published"
    client.post(f"{API}/{posting['id']}/publications", json={"channel_id": "linkedin",
                "external_url": "https://linkedin.com/jobs/1"}, headers=recruiter_h)
    seen = client.get(f"{API}/{posting['id']}", headers=manager_h).json()
    assert seen["status"] == "published" and seen["current_version"]["version_no"] == 2
    history = client.get(f"{API}/{posting['id']}/versions", headers=manager_h).json()
    assert [(v["version_no"], v["decision"]) for v in history] == [(2, "approved"), (1, "pending")]
    plans = client.get(f"{API}/{posting['id']}/versions/{v2['id']}/channel-plans", headers=hrd_h).json()
    assert len(plans) == 2
    assert client.post(f"{API}/{posting['id']}/close", headers=recruiter_h).json()["status"] == "closed"

    kinds = [n.notification_type for n in session.exec(select(Notification).where(
        Notification.recruitment_request_id == request["id"]).order_by(Notification.created_at)).all()]
    assert NotificationType.POSTING_SUBMITTED in kinds and NotificationType.POSTING_REVIEWED in kinds
    assert NotificationType.POSTING_PUBLISHED in kinds
    assert NotificationType.AI_TASK_COMPLETED in kinds  # draft ready + channel plan ready
    assert [c[0] for c in ai.calls] == ["draft", "draft", "channels", "channels"]
    assert ai.calls[0][1]["terms"] == Terms()  # the automatic draft never invents terms
