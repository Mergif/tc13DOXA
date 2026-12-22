"""Posting and version endpoints, through HTTP, on the test database, with a fake AI service.

Each test runs in a transaction that is rolled back; the fake AI never calls the network.
"""

import uuid

import pytest

from app.integrations.ai_client import AIServiceError
from app.models import JobPosting
from app.models.enums import JobPostingStatus
from app.models.user import UserRole
from tests.conftest import now
from tests.integrations.test_ai_client import DRAFT_OK, JOB_REQUEST, POSTING

from tests.api.conftest import JOB_REQUEST_JSON, TERMS, new_posting, version_count


# --------------------------------------------------------------------------- #
# Recruitment request with job_request
# --------------------------------------------------------------------------- #
def test_request_can_be_created_with_job_request(client, as_):
    headers, _ = as_(UserRole.MANAGER)
    body = {"title": "Analyste", "description": "Besoin", "reason": "new_position", "responsibilities": "Reporting",
            "required_skills": [{"name": "SQL"}], "department": "Finance", "number_of_positions": 1,
            "job_request": JOB_REQUEST_JSON}
    r = client.post("/api/v1/recruitment/requests", json=body, headers=headers)
    assert r.status_code == 201, r.text
    assert r.json()["job_request"]["requirements"][0]["level"] == "MUST_HAVE"
    bad = {**body, "job_request": {**JOB_REQUEST_JSON, "requirements": [{"id": "q1", "label": "SQL"}]}}  # no level
    assert client.post("/api/v1/recruitment/requests", json=bad, headers=headers).status_code == 422


# --------------------------------------------------------------------------- #
# Creating a posting
# --------------------------------------------------------------------------- #
def test_recruiter_creates_posting(client, recruiter, request_ready):
    posting = new_posting(client, recruiter, request_ready.id, required_document_types=["diploma"])
    assert posting["status"] == "draft" and posting["current_version"] is None
    assert posting["required_document_types"] == ["cv", "diploma"]  # CV always required


@pytest.mark.parametrize("role", [UserRole.MANAGER, UserRole.HR_DIRECTOR, UserRole.CANDIDATE])
def test_only_recruiters_create_postings(client, as_, request_ready, role):
    headers, _ = as_(role)
    r = client.post("/api/v1/postings", json={"recruitment_request_id": str(request_ready.id)}, headers=headers)
    assert r.status_code == 403


def test_posting_needs_approved_request(client, recruiter, make, session):
    from app.models import RecruitmentRequestStatus

    request = make.approved_request(job_request=JOB_REQUEST_JSON)
    request.status, request.hr_comment = RecruitmentRequestStatus.NEEDS_CLARIFICATION, "Budget?"
    session.flush()
    r = client.post("/api/v1/postings", json={"recruitment_request_id": str(request.id)}, headers=recruiter)
    assert r.status_code == 409 and "approved" in r.json()["detail"]


def test_posting_from_a_classic_form_request(client, recruiter, make, session):
    """No job_request: it is derived from the form fields, without inventing a city."""
    from app.services.postings import job_request_of

    request = make.approved_request()
    request.responsibilities = "- Build dashboards\n\n- Check data quality"
    request.required_skills = [{"name": "SQL", "essential": True}, {"name": "Power BI", "essential": False}]
    session.flush()
    r = client.post("/api/v1/postings", json={"recruitment_request_id": str(request.id)}, headers=recruiter)
    assert r.status_code == 201, r.text
    job = job_request_of(request)
    assert [x.text for x in job.responsibilities] == ["Build dashboards", "Check data quality"]
    assert [(q.id, q.label, q.level.value) for q in job.requirements] == [
        ("q1", "SQL", "MUST_HAVE"), ("q2", "Power BI", "TEACHABLE")]
    assert job.positions == []


def test_posting_refuses_an_invalid_job_request(client, recruiter, make):
    request = make.approved_request(job_request={"requirements": [{"id": "q1"}]})
    r = client.post("/api/v1/postings", json={"recruitment_request_id": str(request.id)}, headers=recruiter)
    assert r.status_code == 422 and "job_request" in r.json()["detail"]


def test_one_active_posting_per_request(client, recruiter, request_ready):
    new_posting(client, recruiter, request_ready.id)
    r = client.post("/api/v1/postings", json={"recruitment_request_id": str(request_ready.id)}, headers=recruiter)
    assert r.status_code == 409


def test_unknown_request_is_404(client, recruiter):
    r = client.post("/api/v1/postings", json={"recruitment_request_id": str(uuid.uuid4())}, headers=recruiter)
    assert r.status_code == 404


# --------------------------------------------------------------------------- #
# First draft
# --------------------------------------------------------------------------- #
def test_first_draft_is_saved_as_version_1(client, recruiter, request_ready, ai):
    posting = new_posting(client, recruiter, request_ready.id)
    r = client.post(f"/api/v1/postings/{posting['id']}/draft", json={"terms": TERMS}, headers=recruiter)
    assert r.status_code == 201, r.text
    v = r.json()
    assert (v["version_no"], v["source"], v["ready"], v["tokens"], v["decision"]) == (1, "ai_draft", True, 2100, "pending")
    assert v["content"]["title"] == POSTING["title"] and v["terms"] == TERMS and v["language"] == "fr"
    name, sent = ai.calls[0]
    assert name == "draft" and sent["request"].positions[0].city == "Alger" and sent["terms"].salary_range == "80k"
    detail = client.get(f"/api/v1/postings/{posting['id']}", headers=recruiter).json()
    assert detail["current_version_id"] == v["id"] and detail["current_version"]["version_no"] == 1


def test_not_ready_draft_keeps_missing_list(client, recruiter, request_ready, ai):
    ai.draft = {**DRAFT_OK, "missing": ["terms: salary_range is missing (placeholder in the text)"], "ready": False}
    posting = new_posting(client, recruiter, request_ready.id)
    v = client.post(f"/api/v1/postings/{posting['id']}/draft", json={}, headers=recruiter).json()
    assert v["ready"] is False and v["missing"] == ["terms: salary_range is missing (placeholder in the text)"]


def test_second_first_draft_refused_without_ai_call(client, recruiter, request_ready, ai):
    posting = new_posting(client, recruiter, request_ready.id)
    client.post(f"/api/v1/postings/{posting['id']}/draft", json={}, headers=recruiter)
    r = client.post(f"/api/v1/postings/{posting['id']}/draft", json={}, headers=recruiter)
    assert r.status_code == 409 and len(ai.calls) == 1


@pytest.mark.parametrize("status, message", [
    (503, "The AI service is unreachable at http://localhost:8001"),
    (504, "The AI service did not answer within 120 seconds"),
    (502, "The AI service returned an invalid response; nothing was saved"),
])
def test_ai_failure_saves_nothing(client, recruiter, request_ready, ai, session, status, message):
    ai.error = AIServiceError(status, message)
    posting = new_posting(client, recruiter, request_ready.id)
    r = client.post(f"/api/v1/postings/{posting['id']}/draft", json={}, headers=recruiter)
    assert r.status_code == status and r.json()["detail"] == message
    assert version_count(session, posting["id"]) == 0
    assert client.get(f"/api/v1/postings/{posting['id']}", headers=recruiter).json()["current_version_id"] is None


def test_only_recruiters_generate(client, as_, request_ready, recruiter, ai):
    posting = new_posting(client, recruiter, request_ready.id)
    headers, _ = as_(UserRole.HR_DIRECTOR)
    assert client.post(f"/api/v1/postings/{posting['id']}/draft", json={}, headers=headers).status_code == 403
    assert ai.calls == []


# --------------------------------------------------------------------------- #
# Regenerate
# --------------------------------------------------------------------------- #
def _with_v1(client, recruiter, request_ready):
    posting = new_posting(client, recruiter, request_ready.id)
    v1 = client.post(f"/api/v1/postings/{posting['id']}/draft", json={"terms": TERMS}, headers=recruiter).json()
    return posting, v1


def test_regenerate_creates_new_version_from_current(client, recruiter, request_ready, ai):
    posting, v1 = _with_v1(client, recruiter, request_ready)
    ai.draft = {**DRAFT_OK, "posting": {**POSTING, "title": "Analyste data (CDI)"}, "tokens": 1800}
    r = client.post(f"/api/v1/postings/{posting['id']}/regenerate", json={"instruction": "  Plus court  "},
                    headers=recruiter)
    assert r.status_code == 201, r.text
    v2 = r.json()
    assert (v2["version_no"], v2["source"], v2["base_version_id"], v2["instruction"]) == (2, "ai_regenerate", v1["id"], "Plus court")
    assert v2["title"] == "Analyste data (CDI)" and v2["terms"] == TERMS  # terms of the base version by default
    _, sent = ai.calls[-1]
    assert sent["instruction"] == "Plus court" and sent["previous_draft"].title == POSTING["title"]
    v1_again = client.get(f"/api/v1/postings/{posting['id']}/versions/{v1['id']}", headers=recruiter).json()
    assert v1_again["title"] == POSTING["title"]  # previous version untouched


def test_regenerate_from_older_version_with_new_terms(client, recruiter, request_ready, ai):
    posting, v1 = _with_v1(client, recruiter, request_ready)
    client.post(f"/api/v1/postings/{posting['id']}/regenerate", json={"instruction": "Plus court"}, headers=recruiter)
    new_terms = {**TERMS, "salary_range": "90k"}
    v3 = client.post(f"/api/v1/postings/{posting['id']}/regenerate",
                     json={"instruction": "Revenir à la v1", "base_version_id": v1["id"], "terms": new_terms},
                     headers=recruiter).json()
    assert v3["version_no"] == 3 and v3["base_version_id"] == v1["id"] and v3["terms"]["salary_range"] == "90k"


def test_regenerate_needs_instruction(client, recruiter, request_ready):
    posting, _ = _with_v1(client, recruiter, request_ready)
    r = client.post(f"/api/v1/postings/{posting['id']}/regenerate", json={"instruction": "   "}, headers=recruiter)
    assert r.status_code == 422


def test_regenerate_before_first_draft_refused(client, recruiter, request_ready, ai):
    posting = new_posting(client, recruiter, request_ready.id)
    r = client.post(f"/api/v1/postings/{posting['id']}/regenerate", json={"instruction": "x"}, headers=recruiter)
    assert r.status_code == 409 and ai.calls == []


def test_base_version_of_another_posting_is_404(client, recruiter, request_ready, make, ai):
    posting, _ = _with_v1(client, recruiter, request_ready)
    other, other_v1 = _with_v1(client, recruiter, make.approved_request(job_request=JOB_REQUEST_JSON))
    r = client.post(f"/api/v1/postings/{posting['id']}/regenerate",
                    json={"instruction": "x", "base_version_id": other_v1["id"]}, headers=recruiter)
    assert r.status_code == 404


# --------------------------------------------------------------------------- #
# Manual edit
# --------------------------------------------------------------------------- #
def test_manual_edit_is_checked_and_saved(client, recruiter, request_ready, ai):
    posting, v1 = _with_v1(client, recruiter, request_ready)
    ai.completeness = {"missing": ["no 'how to apply'"], "ready": False}
    edited = {**v1["content"], "summary": "Résumé réécrit par la recruteuse", "how_to_apply": ""}
    r = client.post(f"/api/v1/postings/{posting['id']}/versions", json={"content": edited}, headers=recruiter)
    assert r.status_code == 201, r.text
    v2 = r.json()
    assert (v2["version_no"], v2["source"], v2["base_version_id"], v2["tokens"]) == (2, "manual_edit", v1["id"], 0)
    assert v2["content"]["summary"] == "Résumé réécrit par la recruteuse"
    assert (v2["ready"], v2["missing"]) == (False, ["no 'how to apply'"])
    name, sent = ai.calls[-1]
    assert name == "completeness" and sent["posting"].summary == "Résumé réécrit par la recruteuse"


def test_manual_first_version_without_ai_draft(client, recruiter, request_ready):
    posting = new_posting(client, recruiter, request_ready.id)
    v1 = client.post(f"/api/v1/postings/{posting['id']}/versions", json={"content": POSTING}, headers=recruiter).json()
    assert (v1["version_no"], v1["source"], v1["base_version_id"]) == (1, "manual_edit", None)


def test_manual_edit_needs_title(client, recruiter, request_ready, ai):
    posting = new_posting(client, recruiter, request_ready.id)
    r = client.post(f"/api/v1/postings/{posting['id']}/versions", json={"content": {**POSTING, "title": " "}},
                    headers=recruiter)
    assert r.status_code == 422 and ai.calls == []


# --------------------------------------------------------------------------- #
# Workflow state
# --------------------------------------------------------------------------- #
def test_no_new_version_while_with_hr(client, recruiter, make, ai):
    posting = make.posting(status=JobPostingStatus.PENDING_HR,
                           request=make.approved_request(job_request=JOB_REQUEST_JSON))
    for path, body in (("regenerate", {"instruction": "x"}), ("versions", {"content": POSTING})):
        r = client.post(f"/api/v1/postings/{posting.id}/{path}", json=body, headers=recruiter)
        assert r.status_code == 409 and "pending_hr" in r.json()["detail"]
    assert ai.calls == []


def test_ai_answer_discarded_if_posting_changed_meanwhile(client, recruiter, request_ready, ai, make, session):
    posting = new_posting(client, recruiter, request_ready.id)

    def cancel_meanwhile():  # someone cancels the posting while the AI is writing
        p = session.get(JobPosting, uuid.UUID(posting["id"]))
        p.status, p.closed_at = JobPostingStatus.CANCELLED, now()
        session.flush()

    ai.during_call = cancel_meanwhile
    r = client.post(f"/api/v1/postings/{posting['id']}/draft", json={}, headers=recruiter)
    assert r.status_code == 409 and "discarded" in r.json()["detail"]
    assert version_count(session, posting["id"]) == 0


def test_revising_after_hr_refusal_goes_back_to_draft(client, recruiter, make, session):
    posting = make.posting(status=JobPostingStatus.HR_REFUSED,
                           request=make.approved_request(job_request=JOB_REQUEST_JSON))
    r = client.post(f"/api/v1/postings/{posting.id}/regenerate", json={"instruction": "Préciser le salaire"},
                    headers=recruiter)
    assert r.status_code == 201, r.text
    detail = client.get(f"/api/v1/postings/{posting.id}", headers=recruiter).json()
    assert detail["status"] == "draft" and detail["channel_plan_id"] is None
    assert detail["hr_comment"] == "Salary range too vague" and detail["current_version"]["version_no"] == 2


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #
def test_history_newest_first_without_content(client, recruiter, request_ready):
    posting, _ = _with_v1(client, recruiter, request_ready)
    client.post(f"/api/v1/postings/{posting['id']}/regenerate", json={"instruction": "x"}, headers=recruiter)
    history = client.get(f"/api/v1/postings/{posting['id']}/versions", headers=recruiter).json()
    assert [v["version_no"] for v in history] == [2, 1] and "content" not in history[0]


def test_version_of_another_posting_is_404(client, recruiter, request_ready, make):
    posting, _ = _with_v1(client, recruiter, request_ready)
    _, other_v1 = _with_v1(client, recruiter, make.approved_request(job_request=JOB_REQUEST_JSON))
    assert client.get(f"/api/v1/postings/{posting['id']}/versions/{other_v1['id']}", headers=recruiter).status_code == 404


def test_who_sees_what(client, as_, recruiter, make):
    owner_headers, owner = as_(UserRole.MANAGER)
    mine = new_posting(client, recruiter, make.approved_request(manager=owner, job_request=JOB_REQUEST_JSON).id)
    theirs = new_posting(client, recruiter, make.approved_request(job_request=JOB_REQUEST_JSON).id)

    listed = {p["id"] for p in client.get("/api/v1/postings", headers=owner_headers).json()}
    assert mine["id"] in listed and theirs["id"] not in listed
    assert client.get(f"/api/v1/postings/{mine['id']}", headers=owner_headers).status_code == 200
    assert client.get(f"/api/v1/postings/{theirs['id']}", headers=owner_headers).status_code == 403

    hrd, _ = as_(UserRole.HR_DIRECTOR)
    assert client.get(f"/api/v1/postings/{theirs['id']}", headers=hrd).status_code == 200
    candidate, _ = as_(UserRole.CANDIDATE)
    assert client.get("/api/v1/postings", headers=candidate).status_code == 403
    assert client.get(f"/api/v1/postings/{mine['id']}/versions", headers=candidate).status_code == 403
    assert client.get("/api/v1/postings").status_code == 401


def test_list_shows_current_title_and_filters(client, recruiter, request_ready, make):
    posting, _ = _with_v1(client, recruiter, request_ready)
    rows = client.get("/api/v1/postings", params={"recruitment_request_id": str(request_ready.id)},
                      headers=recruiter).json()
    assert [(r["id"], r["current_title"]) for r in rows] == [(posting["id"], POSTING["title"])]
    assert client.get("/api/v1/postings", params={"status": "published", "recruitment_request_id": str(request_ready.id)},
                      headers=recruiter).json() == []
