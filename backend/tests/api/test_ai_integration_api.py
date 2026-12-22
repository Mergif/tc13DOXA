"""Backend <-> AI service integration (branch integration-back-ai), with the fake AI of conftest.

Request assistant (DRAFT -> submit), automatic posting draft after HR approval,
CV indexing on apply, AI screening, CV search and its permissions."""

import uuid

import pytest
from sqlmodel import select

from app.core.config import settings
from app.integrations.ai_client import AIServiceError
from app.models import Application, JobPosting, JobPostingVersion, Notification, RecruitmentRequest, User
from app.models.enums import NotificationType
from app.models.user import UserRole
from tests.api.conftest import JOB_REQUEST_JSON

API = "/api/v1"
REQ = f"{API}/recruitment/requests"
PDF = b"%PDF-1.4 test cv"
READY_TURN = {"draft": JOB_REQUEST_JSON, "message": "Tout est complet.", "quick_replies": [], "missing": [],
              "ready": True, "tokens": 700,
              "history": [{"who": "manager", "text": "ok"}, {"who": "assistant", "text": "Tout est complet."}]}


@pytest.fixture(autouse=True)
def uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)


def kinds(session, **where):
    query = select(Notification)
    for key, value in where.items():
        query = query.where(getattr(Notification, key) == value)
    return [n.notification_type for n in session.exec(query).all()]


# --------------------------------------------------------------------------- #
# Request assistant
# --------------------------------------------------------------------------- #
@pytest.fixture()
def manager(as_):
    return as_(UserRole.MANAGER, None)


def start(client, headers, message="Il me faut un data analyst"):
    r = client.post(f"{REQ}/assistant", json={"message": message}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def test_draft_is_private_until_submitted(client, as_, ai, session, manager):
    headers, user = manager
    user.department = "Finance"
    session.flush()
    hrd_h, _ = as_(UserRole.HR_DIRECTOR)
    draft = start(client, headers)
    assert draft["status"] == "draft" and draft["title"] == "Data analyst"
    assert draft["assistant"]["last_reply"] == "Combien de postes ?" and draft["assistant"]["ready"] is False
    assert ai.calls[0] == ("turn", {"draft": {}, "history": [], "message": "Il me faut un data analyst"})

    assert all(r["id"] != draft["id"] for r in client.get(REQ, headers=hrd_h).json())
    assert client.get(f"{REQ}/{draft['id']}", headers=hrd_h).status_code == 403
    assert client.get(f"{REQ}/{draft['id']}", headers=headers).status_code == 200

    # not complete yet: cannot be submitted
    r = client.post(f"{REQ}/{draft['id']}/submit", json={"reason": "new_position"}, headers=headers)
    assert r.status_code == 422 and "number of positions" in r.json()["detail"]

    # second turn: the backend sends back the stored draft and history
    ai.turn = READY_TURN
    turn = client.post(f"{REQ}/{draft['id']}/assistant", json={"message": "2 à Oran, 1 à Alger"}, headers=headers)
    assert turn.status_code == 200, turn.text
    sent = ai.calls[-1][1]
    assert sent["draft"]["title"] == "Data analyst" and len(sent["history"]) == 2

    submitted = client.post(f"{REQ}/{draft['id']}/submit", json={"reason": "activity_increase"}, headers=headers)
    assert submitted.status_code == 200, submitted.text
    body = submitted.json()
    assert body["status"] == "pending" and body["department"] == "Finance" and body["reason"] == "activity_increase"
    assert body["number_of_positions"] == sum(p["count"] for p in JOB_REQUEST_JSON["positions"])
    assert body["description"] == JOB_REQUEST_JSON["reason"]
    must = {q["label"] for q in JOB_REQUEST_JSON["requirements"] if q["level"] == "MUST_HAVE"}
    assert {s["name"] for s in body["required_skills"] if s["essential"]} == must
    assert any(r["id"] == draft["id"] for r in client.get(REQ, headers=hrd_h).json())
    assert NotificationType.REQUEST_SUBMITTED in kinds(session, recruitment_request_id=uuid.UUID(draft["id"]))

    # submitted: the chat is closed, the draft cannot be deleted
    assert client.post(f"{REQ}/{draft['id']}/assistant", json={"message": "x"}, headers=headers).status_code == 409
    assert client.delete(f"{REQ}/{draft['id']}", headers=headers).status_code == 409


def test_department_needed_when_profile_has_none(client, ai, manager):
    headers, _ = manager
    draft = start(client, headers)
    ai.turn = READY_TURN
    client.post(f"{REQ}/{draft['id']}/assistant", json={"message": "ok"}, headers=headers)
    r = client.post(f"{REQ}/{draft['id']}/submit", json={"reason": "replacement"}, headers=headers)
    assert r.status_code == 422 and "department" in r.json()["detail"]
    r = client.post(f"{REQ}/{draft['id']}/submit", json={
        "reason": "replacement", "department": "IT", "evaluation_conditions": " Test SQL live "}, headers=headers)
    assert r.json()["evaluation_conditions"] == "Test SQL live"
    assert r.status_code == 200 and r.json()["department"] == "IT"


def test_other_managers_and_candidates_cannot_touch_a_draft(client, as_, manager):
    headers, _ = manager
    draft = start(client, headers)
    other_h, _ = as_(UserRole.MANAGER)
    candidate_h, _ = as_(UserRole.CANDIDATE)
    assert client.post(f"{REQ}/{draft['id']}/assistant", json={"message": "x"}, headers=other_h).status_code == 404
    assert client.get(f"{REQ}/{draft['id']}", headers=other_h).status_code == 403
    assert client.post(f"{REQ}/assistant", json={"message": "x"}, headers=candidate_h).status_code == 403
    assert client.delete(f"{REQ}/{draft['id']}", headers=other_h).status_code == 404
    assert client.delete(f"{REQ}/{draft['id']}", headers=headers).status_code == 204
    assert client.get(f"{REQ}/{draft['id']}", headers=headers).status_code == 404


def test_ai_failure_on_first_message_leaves_no_empty_draft(client, ai, session, manager):
    headers, user = manager
    ai.error = AIServiceError(503, "The AI service is unreachable")
    r = client.post(f"{REQ}/assistant", json={"message": "Bonjour"}, headers=headers)
    assert r.status_code == 503
    assert session.exec(select(RecruitmentRequest).where(RecruitmentRequest.requested_by == user.id)).all() == []


def test_manager_can_chat_and_resubmit_after_clarification(client, as_, ai, session, manager):
    headers, user = manager
    user.department = "Finance"
    session.flush()
    hrd_h, _ = as_(UserRole.HR_DIRECTOR)
    draft = start(client, headers)
    ai.turn = READY_TURN
    client.post(f"{REQ}/{draft['id']}/assistant", json={"message": "ok"}, headers=headers)
    client.post(f"{REQ}/{draft['id']}/submit", json={"reason": "new_position"}, headers=headers)
    r = client.post(f"{REQ}/{draft['id']}/clarification", json={"comment": "Quel budget ?"}, headers=hrd_h)
    assert r.json()["status"] == "needs_clarification"

    assert client.post(f"{REQ}/{draft['id']}/assistant", json={"message": "Budget validé"}, headers=headers).status_code == 200
    again = client.post(f"{REQ}/{draft['id']}/submit", json={"reason": "new_position"}, headers=headers).json()
    assert again["status"] == "pending"
    assert client.post(f"{REQ}/{draft['id']}/approve", json={}, headers=hrd_h).json()["status"] == "approved"


def test_classic_request_keeps_its_content_when_clarified_in_the_chat(client, as_, ai, manager):
    headers, _ = manager
    hrd_h, _ = as_(UserRole.HR_DIRECTOR)
    body = {"title": "Accountant", "description": "Invoices are late", "reason": "new_position",
            "responsibilities": "- Record invoices", "required_skills": [{"name": "SAP", "essential": True}],
            "department": "Finance", "number_of_positions": 1}
    request = client.post(REQ, json=body, headers=headers).json()
    client.post(f"{REQ}/{request['id']}/clarification", json={"comment": "Which city?"}, headers=hrd_h)
    r = client.post(f"{REQ}/{request['id']}/assistant", json={"message": "Oran"}, headers=headers)
    assert r.status_code == 200, r.text
    sent = ai.calls[-1][1]["draft"]
    assert sent["title"] == "Accountant" and sent["requirements"][0]["label"] == "SAP"
    assert sent["responsibilities"][0]["text"] == "Record invoices"


# --------------------------------------------------------------------------- #
# Automatic posting draft after HR approval
# --------------------------------------------------------------------------- #
def pending_request(make, job_request=JOB_REQUEST_JSON):
    request = make.approved_request(job_request=job_request)
    request.status, request.reviewed_by, request.reviewed_at = request.status.PENDING, None, None
    make.s.flush()
    return request


def test_hr_approval_drafts_the_posting_with_empty_terms(client, as_, ai, session, make):
    hrd_h, _ = as_(UserRole.HR_DIRECTOR)
    recruiter_h, recruiter = as_(UserRole.RECRUITER)
    request = pending_request(make)
    assert client.post(f"{REQ}/{request.id}/approve", json={}, headers=hrd_h).status_code == 200

    posting = session.exec(select(JobPosting).where(JobPosting.recruitment_request_id == request.id)).one()
    version = session.get(JobPostingVersion, posting.current_version_id)
    assert version.version_no == 1 and version.terms == {"contract_type": "", "salary_range": "",
                                                         "work_mode": "", "start_date": ""}
    assert kinds(session, recipient_id=recruiter.id) == [NotificationType.AI_TASK_COMPLETED]


def test_hr_approval_survives_ai_failure(client, as_, ai, session, make):
    hrd_h, _ = as_(UserRole.HR_DIRECTOR)
    _, recruiter = as_(UserRole.RECRUITER)
    request = pending_request(make)
    ai.error = AIServiceError(502, "The AI provider failed: quota exceeded")
    r = client.post(f"{REQ}/{request.id}/approve", json={}, headers=hrd_h)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    posting = session.exec(select(JobPosting).where(JobPosting.recruitment_request_id == request.id)).one()
    assert posting.current_version_id is None  # the recruiter retries with "generate draft"
    note = session.exec(select(Notification).where(Notification.recipient_id == recruiter.id)).one()
    assert note.notification_type == NotificationType.AI_TASK_FAILED and "quota" in note.message


def test_hr_approval_with_invalid_structured_request_only_notifies(client, as_, ai, session, make):
    hrd_h, _ = as_(UserRole.HR_DIRECTOR)
    _, recruiter = as_(UserRole.RECRUITER)
    request = pending_request(make, job_request={"requirements": [{"id": "q1"}]})
    assert client.post(f"{REQ}/{request.id}/approve", json={}, headers=hrd_h).status_code == 200
    assert session.exec(select(JobPosting).where(JobPosting.recruitment_request_id == request.id)).all() == []
    assert kinds(session, recipient_id=recruiter.id) == [NotificationType.AI_TASK_FAILED]
    assert ai.calls == []


# --------------------------------------------------------------------------- #
# CVs: PDF only, indexed when the candidate applies
# --------------------------------------------------------------------------- #
@pytest.fixture()
def posting(make):
    return make.posting(request=make.approved_request(job_request=JOB_REQUEST_JSON))


def candidate_applies(client, as_, posting, content=PDF):
    headers, user = as_(UserRole.CANDIDATE)
    assert client.post(f"{API}/candidates/me", json={"location": "Oran"}, headers=headers).status_code == 201
    r = client.post(f"{API}/candidates/me/documents", headers=headers, files={"file": ("cv.pdf", content)},
                    data={"document_type": "cv"})
    assert r.status_code == 201, r.text
    r = client.post(f"{API}/applications", json={"job_posting_id": str(posting.id)}, headers=headers)
    assert r.status_code == 201, r.text
    return headers, user, r.json()


def test_cv_must_be_a_pdf(client, as_):
    headers, _ = as_(UserRole.CANDIDATE)
    client.post(f"{API}/candidates/me", json={"location": "Oran"}, headers=headers)
    r = client.post(f"{API}/candidates/me/documents", headers=headers,
                    files={"file": ("cv.docx", b"PK\x03\x04 docx")}, data={"document_type": "cv"})
    assert r.status_code == 422 and "PDF" in r.json()["detail"]
    r = client.post(f"{API}/candidates/me/documents", headers=headers,
                    files={"file": ("letter.docx", b"PK\x03\x04 docx")}, data={"document_type": "cover_letter"})
    assert r.status_code == 201


def test_applying_indexes_the_cv(client, as_, ai, session, posting):
    _, _, application = candidate_applies(client, as_, posting)
    row = session.get(Application, uuid.UUID(application["id"]))
    name, sent = ai.calls[-1]
    assert name == "profile" and sent["cv_id"] == str(row.cv_document_id) and sent["pdf"] == PDF
    assert row.ai_screening["cv"]["status"] == "indexed" and row.ai_screening["cv"]["chunks"] == 9


def test_indexing_failure_does_not_block_the_application(client, as_, ai, session, posting):
    ai.error = AIServiceError(503, "The AI service is unreachable")
    _, _, application = candidate_applies(client, as_, posting)
    row = session.get(Application, uuid.UUID(application["id"]))
    assert row.status.value == "submitted" and row.ai_screening["cv"]["status"] == "failed"


# --------------------------------------------------------------------------- #
# AI screening and search
# --------------------------------------------------------------------------- #
@pytest.fixture()
def applicants(client, as_, ai, session, posting):
    ai.error = AIServiceError(503, "down")  # applications come in while the AI is down: not indexed yet
    out = [candidate_applies(client, as_, posting) for _ in range(2)]
    ai.error = None
    rows = [session.get(Application, uuid.UUID(a["id"])) for _, _, a in out]
    return out, rows


def test_screening_indexes_missing_cvs_then_stores_suggestions(client, as_, ai, session, posting, applicants):
    (cand_a, cand_b), rows = applicants
    recruiter_h, recruiter = as_(UserRole.RECRUITER)
    cv = [str(r.cv_document_id) for r in rows]
    ai.screening = {"candidates": [
        {"cv_id": cv[1], "rank": 1, "score": 0.9, "judged": True, "suggestion": "shortlist", "reason": "SQL en banque",
         "verdicts": [{"requirement_id": "q1", "label": "SQL", "level": "MUST_HAVE", "verdict": "met",
                       "evidence": [{"item_id": "e1", "text": "Analyste BI", "quote": "requêtes SQL"}]}]},
        {"cv_id": cv[0], "rank": 2, "score": 0.4, "judged": True, "suggestion": "not_a_fit", "reason": "Pas de SQL"},
        {"cv_id": "someone-else", "rank": 3, "score": 0.1, "judged": False},
    ], "pool_size": 2, "judged": 2, "tokens": 4000}

    r = client.post(f"{API}/postings/{posting.id}/ai-screening", json={"top_n": 5}, headers=recruiter_h)
    assert r.status_code == 202 and r.json()["applications"] == 2
    assert [c[0] for c in ai.calls[-3:]] == ["profile", "profile", "screen"]
    assert sorted(ai.calls[-1][1]["cv_ids"]) == sorted(cv) and ai.calls[-1][1]["top_n"] == 2

    listed = client.get(f"{API}/postings/{posting.id}/ai-screening", headers=recruiter_h).json()
    assert [x["screening"]["suggestion"] for x in listed] == ["shortlist", "not_a_fit"]
    assert listed[0]["screening"]["verdicts"][0]["evidence"][0]["quote"] == "requêtes SQL"
    assert kinds(session, recipient_id=recruiter.id) == [NotificationType.AI_TASK_COMPLETED]
    # suggestions only: no status changed, and candidates never see them
    assert {session.get(Application, r.id).status.value for r in rows} == {"submitted"}
    mine = client.get(f"{API}/applications/me", headers=cand_a[0]).json()
    assert "ai_screening" not in mine[0]
    staff = client.get(f"{API}/applications/{rows[1].id}", headers=recruiter_h).json()
    assert staff["ai_screening"]["screening"]["suggestion"] == "shortlist"


def test_screening_permissions(client, as_, session, posting, applicants):
    manager_id = session.get(RecruitmentRequest, posting.recruitment_request_id).requested_by
    owner_h, _ = as_(UserRole.MANAGER, session.get(User, manager_id))
    other_h, _ = as_(UserRole.MANAGER)
    hrd_h, _ = as_(UserRole.HR_DIRECTOR)
    url = f"{API}/postings/{posting.id}/ai-screening"
    assert client.post(url, json={}, headers=owner_h).status_code == 403  # only recruiters run it
    for headers in (owner_h, hrd_h):
        assert client.get(url, headers=headers).status_code == 200
    assert client.get(url, headers=other_h).status_code == 403
    assert client.get(url, headers=applicants[0][0][0]).status_code == 403


def test_search_only_sends_cvs_the_user_may_see(client, as_, ai, session, make, posting, applicants):
    (_, _), rows = applicants
    recruiter_h, _ = as_(UserRole.RECRUITER)
    client.post(f"{API}/postings/{posting.id}/ai-screening", json={}, headers=recruiter_h)  # indexes both CVs
    cv = [str(r.cv_document_id) for r in rows]
    ai.search_body = {"answer": f"Une personne ({cv[0]}) correspond.", "tokens": 50, "warnings": [], "hits": [
        {"cv_id": cv[0], "match": "yes", "why": "Power BI", "score": 0.8,
         "evidence": [{"item_id": "e1", "text": "BI", "quote": "Power BI"}]},
        {"cv_id": "not-allowed", "match": "yes", "why": "x", "score": 0.9, "evidence": []},
    ]}
    r = client.post(f"{API}/search/cvs", json={"question": "Power BI en banque"}, headers=recruiter_h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert sorted(ai.calls[-1][1]["cv_ids"]) == sorted(cv) and body["searched_cvs"] == 2
    assert [h["application_id"] for h in body["hits"]] == [str(rows[0].id)]  # unknown CV dropped
    name = body["hits"][0]["candidate_name"]
    assert body["answer"] == f"Une personne ({name}) correspond."  # the name, not the internal id

    other_h, _ = as_(UserRole.MANAGER)  # owns no request: nothing to search, no AI call
    calls = len(ai.calls)
    r = client.post(f"{API}/search/cvs", json={"question": "Power BI en banque"}, headers=other_h)
    assert r.json()["searched_cvs"] == 0 and len(ai.calls) == calls

    manager_id = session.get(RecruitmentRequest, posting.recruitment_request_id).requested_by
    owner_h, _ = as_(UserRole.MANAGER, session.get(User, manager_id))
    assert client.post(f"{API}/search/cvs", json={"question": "Power BI"}, headers=owner_h).json()["searched_cvs"] == 2
    candidate_h = applicants[0][0][0]
    assert client.post(f"{API}/search/cvs", json={"question": "Power BI"}, headers=candidate_h).status_code == 403
