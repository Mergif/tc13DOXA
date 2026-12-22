"""Steps 5-9 through HTTP (Khadidja's endpoints, adapted to the 13-table schema).

Her two flow tests (application -> screening, interview -> final decision) rewritten for
PostgreSQL and job_postings, plus the rules around them."""

from datetime import datetime, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlmodel import select

from app.core.config import settings
from app.models import Application, Interview, JobPosting, Notification, RecruitmentRequest, User
from app.models.enums import NotificationType
from app.models.user import UserRole

API = "/api/v1"
PDF = b"%PDF-1.4 test cv"


def at(hours: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()


@pytest.fixture(autouse=True)
def uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    return tmp_path


@pytest.fixture()
def posting(make):
    return make.posting()  # PUBLISHED, deadline in 30 days, required documents: CV


@pytest.fixture()
def staff(as_, session, posting):
    manager = session.get(User, session.get(RecruitmentRequest, posting.recruitment_request_id).requested_by)
    return {
        "recruiter": as_(UserRole.RECRUITER)[0],
        "hrd": as_(UserRole.HR_DIRECTOR)[0],
        "coordinator": as_(UserRole.INTERNAL_EVALUATOR)[0],
        "manager": as_(UserRole.MANAGER, manager)[0],
    }


def new_candidate(client, as_):
    headers, user = as_(UserRole.CANDIDATE)
    r = client.post(f"{API}/candidates/me", json={"location": "Algiers", "skills": ["SQL"]}, headers=headers)
    assert r.status_code == 201, r.text
    return headers, user


def upload(client, headers, name="cv.pdf", content=PDF, document_type="cv", url=f"{API}/candidates/me/documents"):
    return client.post(url, headers=headers, files={"file": (name, content)}, data={"document_type": document_type})


def apply(client, headers, posting):
    assert upload(client, headers).status_code == 201
    r = client.post(f"{API}/applications", json={"job_posting_id": str(posting.id)}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def shortlisted(client, as_, posting, staff):
    headers, user = new_candidate(client, as_)
    app_id = apply(client, headers, posting)["id"]
    rec = staff["recruiter"]
    assert client.post(f"{API}/applications/{app_id}/reviews", headers=rec,
                       json={"result": "shortlist"}).status_code == 201
    assert client.post(f"{API}/applications/{app_id}/shortlist", json={}, headers=rec).status_code == 200
    assert client.post(f"{API}/applications/{app_id}/send-to-evaluator", headers=rec).status_code == 200
    return headers, user, app_id


# --------------------------------------------------------------------------- #
# Step 5-6 (Khadidja's test_full_flow)
# --------------------------------------------------------------------------- #
def test_application_and_screening_flow(client, as_, posting, staff, uploads):
    headers, user = new_candidate(client, as_)
    assert client.post(f"{API}/candidates/me", json={"location": "Oran"}, headers=headers).status_code == 409
    assert client.patch(f"{API}/candidates/me", json={"headline": "Analyst"}, headers=headers).json()["headline"] == "Analyst"

    # no CV yet
    r = client.post(f"{API}/applications", json={"job_posting_id": str(posting.id)}, headers=headers)
    assert r.status_code == 422 and "CV" in r.json()["detail"]
    # files are checked by content and size; the stored name is not the user's
    assert upload(client, headers, "cv.pdf", b"not a pdf").status_code == 422
    assert upload(client, headers, "cv.exe", b"MZ").status_code == 422
    assert upload(client, headers, content=b"%PDF-" + b"0" * settings.MAX_UPLOAD_BYTES).status_code == 422
    doc = upload(client, headers, "../../etc/passwd.pdf").json()
    assert doc["original_filename"] == "passwd.pdf" and len(list(uploads.rglob("*.pdf"))) == 1

    app_id = client.post(f"{API}/applications", json={"job_posting_id": str(posting.id)}, headers=headers).json()["id"]
    assert client.post(f"{API}/applications", json={"job_posting_id": str(posting.id)},
                       headers=headers).status_code == 409
    assert [a["id"] for a in client.get(f"{API}/applications/me", headers=headers).json()] == [app_id]
    assert client.get(f"{API}/applications", headers=headers).status_code == 403

    rec = staff["recruiter"]
    detail = client.get(f"{API}/applications/{app_id}", headers=rec).json()
    assert detail["status"] == "submitted" and detail["candidate"]["email"] == user.email
    assert detail["missing_documents"] == []
    assert client.get(f"{API}/applications/{app_id}/documents/{doc['id']}", headers=rec).content == PDF

    # a decision needs a documented review first (spec step 6)
    assert client.post(f"{API}/applications/{app_id}/shortlist", json={}, headers=rec).status_code == 409
    r = client.post(f"{API}/applications/{app_id}/reviews", json={"result": "reject"}, headers=rec)
    assert r.status_code == 422  # a rejection needs reasons
    assert client.post(f"{API}/applications/{app_id}/reviews", headers=rec,
                       json={"result": "shortlist", "score": 82, "comments": "Strong SQL"}).status_code == 201
    r = client.post(f"{API}/applications/{app_id}/shortlist", json={"comment": "Good fit"}, headers=rec)
    assert r.status_code == 200 and r.json()["status"] == "shortlisted"
    history = client.get(f"{API}/applications/{app_id}/history", headers=rec).json()
    assert [h["to_status"] for h in history] == ["submitted", "under_review", "shortlisted"]


def test_coordinator_sees_a_shortlisted_candidate_once_the_recruiter_sends_it(client, as_, posting, staff):
    headers, _ = new_candidate(client, as_)
    application = apply(client, headers, posting)
    url, rec, coord = f"{API}/applications/{application['id']}", staff["recruiter"], staff["coordinator"]
    cv = f"{url}/documents/{application['cv_document_id']}"
    listed = lambda: [a["id"] for a in client.get(f"{API}/applications", headers=coord).json()]  # noqa: E731
    notes = lambda: [n for n in client.get(f"{API}/notifications/me", headers=coord).json()  # noqa: E731
                     if n["application_id"] == application["id"]]

    assert client.post(f"{url}/send-to-evaluator", headers=rec).status_code == 409  # not shortlisted yet
    client.post(f"{url}/reviews", json={"result": "shortlist"}, headers=rec)
    r = client.post(f"{url}/shortlist", json={}, headers=rec)
    assert r.status_code == 200 and r.json()["sent_to_evaluator_at"] is None
    assert application["id"] not in listed() and notes() == []
    assert client.get(cv, headers=coord).status_code == 404

    for h in (coord, staff["manager"], headers):
        assert client.post(f"{url}/send-to-evaluator", headers=h).status_code == 403
    r = client.post(f"{url}/send-to-evaluator", headers=rec)
    assert r.status_code == 200 and r.json()["status"] == "shortlisted" and r.json()["sent_to_evaluator_at"]
    assert application["id"] in listed() and any(n["title"] == "Candidate to interview" for n in notes())
    assert client.get(cv, headers=coord).content == PDF
    assert client.post(f"{url}/send-to-evaluator", headers=rec).status_code == 409  # only once


def test_reject_notifies_candidate_and_is_final(client, as_, posting, staff, session):
    headers, user = new_candidate(client, as_)
    app_id = apply(client, headers, posting)["id"]
    rec = staff["recruiter"]
    assert client.post(f"{API}/applications/{app_id}/reject", json={"reason": "No"}, headers=rec).status_code == 422
    r = client.post(f"{API}/applications/{app_id}/reject", json={"reason": "No SQL experience"}, headers=rec)
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert client.post(f"{API}/applications/{app_id}/shortlist", json={}, headers=rec).status_code == 409
    assert session.exec(select(Notification).where(Notification.recipient_id == user.id)).first() is not None


def test_cannot_apply_to_a_closed_posting(client, as_, make):
    headers, _ = new_candidate(client, as_)
    closed = make.posting(status=make_status("CLOSED"))
    upload(client, headers)
    r = client.post(f"{API}/applications", json={"job_posting_id": str(closed.id)}, headers=headers)
    assert r.status_code == 409


def make_status(name):
    from app.models.enums import JobPostingStatus
    return JobPostingStatus[name]


def test_who_sees_an_application(client, as_, posting, staff):
    headers, _ = new_candidate(client, as_)
    app_id = apply(client, headers, posting)["id"]
    other_candidate, _ = new_candidate(client, as_)
    other_manager, _ = as_(UserRole.MANAGER)
    evaluator, _ = as_(UserRole.OPERATIONAL_EVALUATOR)
    assert client.get(f"{API}/applications/me/{app_id}", headers=other_candidate).status_code == 404
    assert client.get(f"{API}/applications/{app_id}", headers=staff["manager"]).status_code == 200
    assert client.get(f"{API}/applications/{app_id}", headers=other_manager).status_code == 404
    assert client.get(f"{API}/applications/{app_id}", headers=evaluator).status_code == 404  # not assigned
    assert client.get(f"{API}/applications/{app_id}", headers=staff["coordinator"]).status_code == 404  # not shortlisted
    assert [a["id"] for a in client.get(f"{API}/applications", headers=other_manager).json()] == []


def test_supporting_documents_and_withdraw(client, as_, make):
    posting = make.posting(required_document_types=["CV", "COVER_LETTER"])
    headers, _ = new_candidate(client, as_)
    app_id = apply(client, headers, posting)["id"]
    rec, _ = as_(UserRole.RECRUITER)
    assert client.get(f"{API}/applications/{app_id}", headers=rec).json()["missing_documents"] == ["cover_letter"]
    url = f"{API}/applications/me/{app_id}/documents"
    assert upload(client, headers, url=url, document_type="cv").status_code == 422
    assert upload(client, headers, url=url, document_type="cover_letter").status_code == 201
    assert client.get(f"{API}/applications/{app_id}", headers=rec).json()["missing_documents"] == []
    r = client.post(f"{API}/applications/me/{app_id}/withdraw", headers=headers)
    assert r.json()["status"] == "withdrawn"


# --------------------------------------------------------------------------- #
# Steps 7-9 (Khadidja's test_interview_evaluation_and_final_decision_flow)
# --------------------------------------------------------------------------- #
RUBRIC = {"criteria": [{"criterion": "SQL", "weight": 60}, {"criterion": "Communication", "weight": 40}]}


def test_interview_evaluation_and_final_decision_flow(client, as_, posting, staff, session):
    cand, cand_user, app_id = shortlisted(client, as_, posting, staff)
    ev_headers, ev = as_(UserRole.OPERATIONAL_EVALUATOR)
    other_ev_headers, _ = as_(UserRole.OPERATIONAL_EVALUATOR)
    coord, rec, hrd, mgr = staff["coordinator"], staff["recruiter"], staff["hrd"], staff["manager"]

    # the manager prepares the rubric (only them; weights add up to 100)
    assert client.put(f"{API}/postings/{posting.id}/rubric", json=RUBRIC, headers=rec).status_code == 403
    bad = {"criteria": [{"criterion": "SQL", "weight": 50}]}
    assert client.put(f"{API}/postings/{posting.id}/rubric", json=bad, headers=mgr).status_code == 422
    assert client.put(f"{API}/postings/{posting.id}/rubric", json=RUBRIC, headers=mgr).status_code == 200

    # the internal evaluator schedules; the coordinator now sees the shortlisted application
    assert [e["id"] for e in client.get(f"{API}/evaluators", headers=coord).json()].count(str(ev.id)) == 1
    body = {"application_id": app_id, "interview_mode": "video", "meeting_link": "https://meet.example.com/x",
            "starts_at": at(24), "ends_at": at(25), "evaluator_ids": [str(ev.id)]}
    r = client.post(f"{API}/interviews", json=body, headers=coord)
    assert r.status_code == 201, r.text
    interview = r.json()
    assert interview["skills_to_assess"] == ["SQL", "Communication"] and interview["evaluator_ids"] == [str(ev.id)]
    assert client.get(f"{API}/applications/me/{app_id}", headers=cand).json()["status"] == "interview_scheduled"

    # the same evaluator cannot be in two places (Khadidja's conflict check)
    _, _, other_app = shortlisted(client, as_, posting, staff)
    clash = {**body, "application_id": other_app, "starts_at": at(24.5), "ends_at": at(25.5)}
    assert client.post(f"{API}/interviews", json=clash, headers=coord).status_code == 409

    # the candidate confirms, or asks for another date
    iid = interview["id"]
    assert client.post(f"{API}/interviews/{iid}/confirm", headers=other_ev_headers).status_code == 404
    assert client.post(f"{API}/interviews/{iid}/request-reschedule", json={"reason": "Exam that day"},
                       headers=cand).json()["status"] == "reschedule_requested"
    r = client.post(f"{API}/interviews/{iid}/reschedule", json={"starts_at": at(48), "ends_at": at(49)}, headers=coord)
    assert r.json()["status"] == "scheduled"
    assert client.post(f"{API}/interviews/{iid}/confirm", headers=cand).json()["status"] == "confirmed"
    assert [i["id"] for i in client.get(f"{API}/interviews/me", headers=ev_headers).json()] == [iid]

    # cannot complete before it starts; then the interview takes place
    assert client.post(f"{API}/interviews/{iid}/complete", headers=coord).status_code == 409
    row = session.get(Interview, iid)
    row.scheduled_start, row.scheduled_end = datetime.now(timezone.utc) - timedelta(hours=2), \
        datetime.now(timezone.utc) - timedelta(hours=1)
    session.flush()
    assert client.post(f"{API}/interviews/{iid}/complete", headers=coord).json()["status"] == "completed"

    # evaluation against the rubric
    form = {"interview_id": iid, "recommendation": "hire",
            "criteria": [{"criterion": "SQL", "score": 5}, {"criterion": "Communication", "score": 3}]}
    assert client.post(f"{API}/evaluations", json=form, headers=other_ev_headers).status_code == 403
    assert client.post(f"{API}/evaluations", json={**form, "criteria": form["criteria"][:1]},
                       headers=ev_headers).status_code == 422
    r = client.post(f"{API}/evaluations", json=form, headers=ev_headers)
    assert r.status_code == 200 and r.json()["overall_score"] == 84  # 5/5*60 + 3/5*40
    assert client.post(f"{API}/evaluations", json=form, headers=ev_headers).status_code == 409
    assert client.put(f"{API}/postings/{posting.id}/rubric", json=RUBRIC, headers=mgr).status_code == 409  # locked
    assert client.get(f"{API}/applications/me/{app_id}", headers=cand).json()["status"] == "interview_completed"
    summary = client.get(f"{API}/applications/{app_id}/evaluation-summary", headers=rec).json()
    assert summary["evaluation_count"] == 1 and summary["average_score"] == 84

    # step 8: the recruiter forwards; step 9: manager, then HR - both must agree
    assert client.post(f"{API}/applications/{app_id}/decision", json={"decision": "select"},
                       headers=hrd).status_code == 409  # not forwarded yet
    r = client.post(f"{API}/applications/{app_id}/forward", json={"summary": "Best candidate, strong SQL."},
                    headers=rec)
    assert r.json()["status"] == "pending_decision"
    assert client.post(f"{API}/applications/{app_id}/decision", json={"decision": "select"},
                       headers=hrd).status_code == 409  # manager first
    assert client.post(f"{API}/applications/{app_id}/manager-decision", json={"decision": "select"},
                       headers=rec).status_code == 403
    assert client.post(f"{API}/applications/{app_id}/manager-decision", json={"decision": "select", "comment": "Yes"},
                       headers=mgr).status_code == 200
    r = client.post(f"{API}/applications/{app_id}/decision", json={"decision": "reject"}, headers=hrd)
    assert r.status_code == 409 and "both must agree" in r.json()["detail"]
    r = client.post(f"{API}/applications/{app_id}/decision", json={"decision": "select", "comment": "Welcome"},
                    headers=hrd)
    assert r.status_code == 200 and r.json()["status"] == "accepted" and r.json()["decided_at"]

    final = session.exec(select(Notification).where(Notification.recipient_id == cand_user.id,
                                                    Notification.notification_type == NotificationType.FINAL_DECISION))
    assert final.first() is not None
    unread = client.get(f"{API}/notifications/me?unread_only=true", headers=cand).json()
    assert client.post(f"{API}/notifications/{unread[0]['id']}/read", headers=cand).json()["read_at"]
    assert client.post(f"{API}/notifications/{unread[0]['id']}/read", headers=hrd).status_code == 404


def test_additional_evaluation_clears_manager_position(client, as_, posting, staff, session):
    _, _, app_id = shortlisted(client, as_, posting, staff)
    app = session.get(Application, app_id)
    from app.models.enums import ApplicationStatus, HiringDecision
    app.status, app.recruiter_summary = ApplicationStatus.PENDING_DECISION, "Summary"
    app.manager_decision, app.manager_decision_by = HiringDecision.SELECT, session.get(JobPosting, posting.id).created_by
    app.manager_decision_at = datetime.now(timezone.utc)
    session.flush()
    _, ev = as_(UserRole.OPERATIONAL_EVALUATOR)
    body = {"application_id": app_id, "interview_mode": "phone", "interview_type": "role_play",
            "starts_at": at(24), "ends_at": at(25), "evaluator_ids": [str(ev.id)]}
    r = client.post(f"{API}/interviews", json=body, headers=staff["hrd"])
    assert r.status_code == 201
    session.refresh(app)
    assert app.status == ApplicationStatus.INTERVIEW_SCHEDULED and app.manager_decision is None


def test_cancelling_the_only_interview_returns_to_shortlist(client, as_, posting, staff):
    cand, _, app_id = shortlisted(client, as_, posting, staff)
    _, ev = as_(UserRole.OPERATIONAL_EVALUATOR)
    body = {"application_id": app_id, "interview_mode": "in_person", "location": "Room 2",
            "starts_at": at(24), "ends_at": at(25), "evaluator_ids": [str(ev.id)]}
    iid = client.post(f"{API}/interviews", json=body, headers=staff["coordinator"]).json()["id"]
    r = client.post(f"{API}/interviews/{iid}/cancel", json={"reason": "Evaluator ill"}, headers=staff["coordinator"])
    assert r.json()["status"] == "cancelled"
    assert client.get(f"{API}/applications/me/{app_id}", headers=cand).json()["status"] == "shortlisted"


def test_interview_input_rules(client, as_, posting, staff):
    _, _, app_id = shortlisted(client, as_, posting, staff)
    hr_user = as_(UserRole.HR_DIRECTOR)[1]
    base = {"application_id": app_id, "interview_mode": "video", "starts_at": at(24), "ends_at": at(25)}
    coord = staff["coordinator"]
    assert client.post(f"{API}/interviews", json={**base, "evaluator_ids": [str(hr_user.id)],
                       "meeting_link": "https://x.example"}, headers=coord).status_code == 422  # not an evaluator
    _, ev = as_(UserRole.OPERATIONAL_EVALUATOR)
    assert client.post(f"{API}/interviews", json={**base, "evaluator_ids": [str(ev.id)]},
                       headers=coord).status_code == 422  # video without link
    past = {**base, "starts_at": at(-2), "ends_at": at(-1), "meeting_link": "https://x.example",
            "evaluator_ids": [str(ev.id)]}
    assert client.post(f"{API}/interviews", json=past, headers=coord).status_code == 422
    candidate_headers, _ = as_(UserRole.CANDIDATE)
    assert client.post(f"{API}/interviews", json=past, headers=candidate_headers).status_code == 403


# --------------------------------------------------------------------------- #
# Evaluators drop out / are replaced, evaluation conditions, information requests
# --------------------------------------------------------------------------- #
def planned_interview(client, staff, app_id, evaluator_ids, hours=24):
    r = client.post(f"{API}/interviews", headers=staff["coordinator"], json={
        "application_id": app_id, "interview_mode": "phone", "starts_at": at(hours), "ends_at": at(hours + 1),
        "evaluator_ids": [str(i) for i in evaluator_ids]})
    assert r.status_code == 201, r.text
    return r.json()


def test_evaluator_declares_unavailable_and_is_replaced(client, as_, posting, staff, session):
    headers, _, app_id = shortlisted(client, as_, posting, staff)
    (e1_h, e1), (e2_h, e2) = as_(UserRole.OPERATIONAL_EVALUATOR), as_(UserRole.OPERATIONAL_EVALUATOR)
    coordinator = staff["coordinator"]
    url = f"{API}/interviews/{planned_interview(client, staff, app_id, [e1.id])['id']}"
    assert client.post(f"{url}/confirm", headers=headers).status_code == 200

    body = {"reason": "Client emergency", "proposed_slot": "Monday 10:00"}
    assert client.post(f"{url}/unavailable", json=body, headers=e2_h).status_code == 404  # not on this interview
    assert client.post(f"{url}/unavailable", json=body, headers=headers).status_code == 404  # the candidate
    assert client.post(f"{url}/unavailable", json=body, headers=e1_h).status_code == 204
    assert client.get(f"{API}/interviews/me", headers=e1_h).json() == []
    assert client.get(url, headers=coordinator).json()["evaluator_ids"] == []
    notes = [n["message"] for n in client.get(f"{API}/notifications/me", headers=coordinator).json()]
    assert any("Client emergency" in n and "Monday 10:00" in n for n in notes)

    # replaced without moving the interview: the candidate's confirmation stays
    r = client.put(f"{url}/evaluators", json={"evaluator_ids": [str(e2.id)]}, headers=coordinator)
    assert r.status_code == 200 and r.json()["evaluator_ids"] == [str(e2.id)] and r.json()["status"] == "confirmed"
    # saved again without any change: the evaluators already assigned are told the date and time (Algiers, not UTC)
    before = len(client.get(f"{API}/notifications/me", headers=e2_h).json())
    r = client.put(f"{url}/evaluators", json={"evaluator_ids": [str(e1.id), str(e2.id)]}, headers=coordinator)
    assert r.status_code == 200, r.text
    start = datetime.fromisoformat(r.json()["scheduled_start"]).astimezone(ZoneInfo("Africa/Algiers"))
    for h in (e1_h, e2_h):
        notes = client.get(f"{API}/notifications/me", headers=h).json()
        assert any(f"{start:%d/%m/%Y %H:%M}" in n["message"] for n in notes)
    assert len(client.get(f"{API}/notifications/me", headers=e2_h).json()) == before + 1
    # moved and handed back to the first evaluator in one call
    r = client.post(f"{url}/reschedule", headers=coordinator, json={
        "starts_at": at(48), "ends_at": at(49), "evaluator_ids": [str(e1.id)]})
    assert r.status_code == 200, r.text
    assert r.json()["evaluator_ids"] == [str(e1.id)] and r.json()["status"] == "scheduled"
    assert client.get(f"{API}/interviews/me", headers=e2_h).json() == []
    assert client.put(f"{url}/evaluators", json={"evaluator_ids": []}, headers=coordinator).status_code == 422
    assert client.put(f"{url}/evaluators", json={"evaluator_ids": [str(e2.id)]}, headers=e1_h).status_code == 403


def test_replacement_must_be_free_and_interview_needs_an_evaluator(client, as_, posting, staff, session):
    _, _, app1 = shortlisted(client, as_, posting, staff)
    _, _, app2 = shortlisted(client, as_, posting, staff)
    (e1_h, e1), (_, e2) = as_(UserRole.OPERATIONAL_EVALUATOR), as_(UserRole.OPERATIONAL_EVALUATOR)
    first = planned_interview(client, staff, app1, [e1.id])
    planned_interview(client, staff, app2, [e2.id])
    url = f"{API}/interviews/{first['id']}"
    r = client.put(f"{url}/evaluators", json={"evaluator_ids": [str(e2.id)]}, headers=staff["coordinator"])
    assert r.status_code == 409 and "another interview" in r.json()["detail"]

    assert client.post(f"{url}/unavailable", json={"reason": "Sick"}, headers=e1_h).status_code == 204
    interview = session.get(Interview, UUID(first["id"]))
    session.refresh(interview)
    interview.scheduled_start = datetime.now(timezone.utc) - timedelta(hours=1)
    session.commit()
    r = client.post(f"{url}/complete", headers=staff["coordinator"])
    assert r.status_code == 409 and "no evaluator" in r.json()["detail"]


def test_evaluation_conditions_are_only_for_the_author_and_evaluators(client, as_, posting, staff, session):
    r = client.post(f"{API}/recruitment/requests", headers=staff["manager"], json={
        "title": "Analyst", "description": "Growth", "reason": "new_position", "responsibilities": "- Reports",
        "required_skills": [{"name": "SQL"}], "department": "IT", "number_of_positions": 1,
        "evaluation_conditions": "Test SQL live"})
    assert r.status_code == 201 and r.json()["evaluation_conditions"] == "Test SQL live"
    notes = client.get(f"{API}/notifications/me", headers=staff["hrd"]).json()
    assert [n["notification_type"] for n in notes if n["recruitment_request_id"] == r.json()["id"]] == ["request_submitted"]
    url = f"{API}/recruitment/requests"
    for who, expected in (("manager", "Test SQL live"), ("recruiter", None), ("hrd", None)):
        listed = next(x for x in client.get(url, headers=staff[who]).json() if x["id"] == r.json()["id"])
        assert listed["evaluation_conditions"] == expected
        assert client.get(f"{url}/{r.json()['id']}", headers=staff[who]).json()["evaluation_conditions"] == expected
    approved = client.post(f"{url}/{r.json()['id']}/approve", json={}, headers=staff["hrd"])
    assert approved.status_code == 200 and approved.json()["evaluation_conditions"] is None

    session.get(RecruitmentRequest, posting.recruitment_request_id).evaluation_conditions = "Ask about teamwork"
    session.commit()
    headers, _, app_id = shortlisted(client, as_, posting, staff)
    evaluator_h, evaluator = as_(UserRole.OPERATIONAL_EVALUATOR)
    interview = planned_interview(client, staff, app_id, [evaluator.id])
    for h, expected in ((staff["coordinator"], "Ask about teamwork"), (evaluator_h, "Ask about teamwork"),
                        (staff["recruiter"], None), (staff["hrd"], None), (headers, None)):
        assert client.get(f"{API}/interviews/{interview['id']}", headers=h).json()["evaluation_conditions"] == expected
    # The evaluator's pages read the list, not the single interview.
    mine = client.get(f"{API}/interviews/me", headers=evaluator_h).json()
    assert [i["evaluation_conditions"] for i in mine if i["id"] == interview["id"]] == ["Ask about teamwork"]


def test_information_request_reaches_the_candidate_and_back(client, as_, posting, staff):
    headers, _ = new_candidate(client, as_)
    app_id = apply(client, headers, posting)["id"]
    rec = staff["recruiter"]
    r = client.post(f"{API}/applications/{app_id}/request-information", json={"reason": "Send your diploma"}, headers=rec)
    assert r.status_code == 200 and r.json()["status"] == "needs_information"
    assert client.get(f"{API}/applications/me", headers=headers).json()[0]["information_request"] == "Send your diploma"
    r = upload(client, headers, "diploma.pdf", document_type="diploma", url=f"{API}/applications/me/{app_id}/documents")
    assert r.status_code == 201, r.text
    assert any(n["title"] == "Information received"
               for n in client.get(f"{API}/notifications/me", headers=rec).json())
    names = [d["original_filename"] for d in client.get(f"{API}/applications/{app_id}", headers=rec).json()["documents"]]
    assert "diploma.pdf" in names
    client.post(f"{API}/applications/{app_id}/reviews", json={"result": "shortlist", "score": 70}, headers=rec)
    assert client.get(f"{API}/applications/me", headers=headers).json()[0]["information_request"] is None
