import os
import tempfile
from datetime import datetime, timedelta, timezone
from uuid import UUID

# Base SQLite jetable : les tests ne touchent jamais ta vraie base.
TMP = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{TMP}/test.db"
os.environ["UPLOAD_DIR"] = f"{TMP}/uploads"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-123456"

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlmodel import Session

from app.core.security import create_access_token
from app.database.init_db import init_db
from app.database.session import engine
from app.main import app
from app.models.job_profile import JobProfile
from app.models.application import Application, ApplicationStatus
from app.models.user import User, UserRole


@event.listens_for(engine, "connect")
def enable_foreign_keys(connection, _):
    connection.execute("PRAGMA foreign_keys=ON")


init_db()
client = TestClient(app)
API = "/api/v1"


def make_user(role):
    with Session(engine) as session:
        user = User(email=f"{os.urandom(4).hex()}@example.com", first_name="A",
                    last_name="B", role=role, hashed_password="x")
        session.add(user)
        session.commit()
        return {"Authorization": f"Bearer {create_access_token(str(user.id))}"}


def make_user_record(role):
    with Session(engine) as session:
        user = User(email=f"{os.urandom(4).hex()}@example.com", first_name="A",
                    last_name="B", role=role, hashed_password="x")
        session.add(user)
        session.commit()
        return {"Authorization": f"Bearer {create_access_token(str(user.id))}"}, user.id


def make_user_headers(user_id):
    return {"Authorization": f"Bearer {create_access_token(str(user_id))}"}


def make_job():
    with Session(engine) as session:
        job = JobProfile(title="Dev")
        session.add(job)
        session.commit()
        return str(job.id)


def upload(headers, name="cv.pdf", content=b"%PDF-1.4 test"):
    return client.post(f"{API}/candidates/me/documents", headers=headers,
                       files={"file": (name, content)})


def test_full_flow():
    cand, other = make_user(UserRole.CANDIDATE), make_user(UserRole.CANDIDATE)
    rec, hr = make_user(UserRole.RECRUITER), make_user(UserRole.HR_DIRECTOR)
    manager, job = make_user(UserRole.MANAGER), make_job()

    # profil
    assert client.get(f"{API}/candidates/me", headers=cand).status_code == 404
    profile = client.post(f"{API}/candidates/me", headers=cand, json={})
    assert profile.status_code == 201
    assert client.post(f"{API}/candidates/me", headers=cand, json={}).status_code == 409
    patched = client.patch(f"{API}/candidates/me", headers=cand, json={"location": "Alger"})
    assert patched.json()["location"] == "Alger"
    assert client.get(f"{API}/candidates/me", headers=cand).status_code == 200
    assert client.get(f"{API}/candidates/{profile.json()['id']}", headers=rec).status_code == 200
    assert client.post(f"{API}/candidates/me", headers=rec, json={}).status_code == 403

    # candidature et CV
    body = {"job_profile_id": job}
    assert client.post(f"{API}/applications", headers=cand, json=body).status_code == 400
    assert upload(cand, "a.exe", b"MZ").status_code == 415
    assert upload(cand, content=b"%PDF-" + b"0" * (5 * 1024 * 1024)).status_code == 413
    doc = upload(cand).json()["id"]
    docs = f"{API}/candidates/me/documents"
    assert len(client.get(docs, headers=cand).json()) == 1
    assert client.get(f"{docs}/{doc}", headers=cand).content.startswith(b"%PDF")
    client.post(f"{API}/candidates/me", headers=other, json={})
    assert client.get(f"{docs}/{doc}", headers=other).status_code == 404

    created = client.post(f"{API}/applications", headers=cand, json=body)
    assert created.status_code == 201, created.text
    url = f"{API}/applications/{created.json()['id']}"
    mine = url.replace("applications/", "applications/me/")
    assert client.post(f"{API}/applications", headers=cand, json=body).status_code == 409
    assert client.delete(f"{docs}/{doc}", headers=cand).status_code == 409
    assert len(client.get(f"{API}/applications/me", headers=cand).json()) == 1
    assert client.get(mine, headers=cand).status_code == 200
    assert client.get(mine, headers=other).status_code == 404

    # droits
    for headers in (cand, manager):
        assert client.get(f"{API}/applications", headers=headers).status_code == 403
        assert client.get(url, headers=headers).status_code == 403
    assert client.post(f"{url}/shortlist", headers=hr, json={}).status_code == 403
    assert client.get(url, headers=hr).json()["documents"][0]["id"] == doc
    assert client.get(f"{url}/documents/{doc}", headers=rec).status_code == 200

    # screening
    review = {"criteria": [{"name": "Python", "score": 4}, {"name": "SQL", "score": 3}],
              "recommendation": "shortlist", "notes": "Bon profil"}
    result = client.post(f"{url}/reviews", headers=rec, json=review)
    assert result.status_code == 201, result.text
    assert result.json()["score"] == 3.5
    assert len(client.get(f"{url}/reviews", headers=hr).json()) == 1
    assert client.post(f"{url}/shortlist", headers=rec, json={}).json()["status"] == "shortlisted"
    listed = client.get(f"{API}/applications?status=shortlisted&job_profile_id={job}", headers=rec)
    assert len(listed.json()) == 1
    assert client.post(f"{url}/reject", headers=rec, json={"reason": "  "}).status_code == 422
    rejected = client.post(f"{url}/reject", headers=rec, json={"reason": "Poste pourvu"})
    assert rejected.json()["status"] == "rejected"
    assert client.post(f"{url}/shortlist", headers=rec, json={}).status_code == 409
    assert client.post(f"{url}/reviews", headers=rec, json=review).status_code == 409
    steps = [h["new_status"] for h in client.get(f"{url}/history", headers=rec).json()]
    assert steps == ["submitted", "under_review", "shortlisted", "rejected"]

    # suppression d'un second CV
    extra = upload(cand).json()["id"]
    assert client.delete(f"{docs}/{extra}", headers=cand).status_code == 204


def test_interview_evaluation_and_final_decision_flow():
    recruiter = make_user(UserRole.RECRUITER)
    hr, hr_id = make_user_record(UserRole.HR_DIRECTOR)
    manager, manager_id = make_user_record(UserRole.MANAGER)
    evaluator1, evaluator1_user_id = make_user_record(UserRole.OPERATIONAL_EVALUATOR)
    evaluator2, evaluator2_user_id = make_user_record(UserRole.HR_EVALUATOR)
    evaluator3, evaluator3_user_id = make_user_record(UserRole.OPERATIONAL_EVALUATOR)
    job = make_job()

    candidate = make_user(UserRole.CANDIDATE)
    assert client.post(f"{API}/candidates/me", headers=candidate, json={}).status_code == 201
    assert upload(candidate).status_code == 201
    app_response = client.post(
        f"{API}/applications", headers=candidate, json={"job_profile_id": job}
    )
    assert app_response.status_code == 201
    application_id = app_response.json()["id"]
    with Session(engine) as session:
        application = session.get(Application, UUID(application_id))
        application.status = ApplicationStatus.SHORTLISTED
        session.add(application)
        session.commit()

    created_evaluator1 = client.post(
        f"{API}/evaluators", headers=recruiter, json={"user_id": str(evaluator1_user_id)}
    )
    created_evaluator2 = client.post(
        f"{API}/evaluators", headers=hr, json={"user_id": str(evaluator2_user_id)}
    )
    created_evaluator3 = client.post(
        f"{API}/evaluators", headers=recruiter, json={"user_id": str(evaluator3_user_id)}
    )
    assert created_evaluator1.status_code == 201, created_evaluator1.text
    assert created_evaluator2.status_code == 201, created_evaluator2.text
    assert created_evaluator3.status_code == 201, created_evaluator3.text
    evaluator1_id = created_evaluator1.json()["id"]
    evaluator2_id = created_evaluator2.json()["id"]
    evaluator3_id = created_evaluator3.json()["id"]
    assert len(client.get(f"{API}/evaluators", headers=recruiter).json()) >= 2
    assert client.post(
        f"{API}/evaluators", headers=recruiter, json={"user_id": str(evaluator1_user_id)}
    ).status_code == 409

    slot_start = datetime.now(timezone.utc) + timedelta(days=2)
    slot_end = slot_start + timedelta(hours=1)
    availability = {
        "starts_at": (slot_start - timedelta(minutes=30)).isoformat(),
        "ends_at": (slot_end + timedelta(hours=3)).isoformat(),
    }
    availability1 = client.post(
        f"{API}/evaluators/me/availability", headers=make_user_headers(evaluator1_user_id),
        json=availability,
    )
    availability2 = client.post(
        f"{API}/evaluators/me/availability", headers=make_user_headers(evaluator2_user_id),
        json=availability,
    )
    availability3 = client.post(
        f"{API}/evaluators/me/availability", headers=make_user_headers(evaluator3_user_id),
        json=availability,
    )
    assert availability1.status_code == 201, availability1.text
    assert availability2.status_code == 201, availability2.text
    assert availability3.status_code == 201, availability3.text
    assert len(client.get(f"{API}/evaluators/me/availability", headers=make_user_headers(evaluator1_user_id)).json()) == 1
    assert client.post(
        f"{API}/evaluators/me/availability", headers=make_user_headers(evaluator1_user_id),
        json={"starts_at": "2030-01-02T10:00:00", "ends_at": "2030-01-02T11:00:00"},
    ).status_code == 422

    interview_data = {
        "application_id": application_id,
        "stage": "technical",
        "starts_at": slot_start.isoformat(),
        "ends_at": slot_end.isoformat(),
        "evaluator_ids": [evaluator1_id],
        "location": "Video call",
    }
    proposed = client.post(f"{API}/interviews", headers=recruiter, json=interview_data)
    assert proposed.status_code == 201, proposed.text
    interview_id = proposed.json()["id"]
    assert proposed.json()["status"] == "proposed"
    assigned = client.post(
        f"{API}/interviews/{interview_id}/evaluators",
        headers=make_user_headers(evaluator2_user_id),
        json={"evaluator_ids": [evaluator2_id]},
    )
    assert assigned.status_code == 200, assigned.text
    assert set(assigned.json()["evaluator_ids"]) == {evaluator1_id, evaluator2_id}
    assert client.get(f"{API}/interviews", headers=recruiter).status_code == 200
    assert client.get(f"{API}/interviews/me", headers=candidate).json()[0]["id"] == interview_id
    assert client.get(
        f"{API}/interviews/me", headers=make_user_headers(evaluator1_user_id)
    ).json()[0]["id"] == interview_id
    assert client.get(
        f"{API}/interviews/{interview_id}", headers=make_user_headers(evaluator1_user_id)
    ).status_code == 200

    second_candidate = make_user(UserRole.CANDIDATE)
    client.post(f"{API}/candidates/me", headers=second_candidate, json={})
    upload(second_candidate)
    second_application = client.post(
        f"{API}/applications", headers=second_candidate, json={"job_profile_id": job}
    ).json()
    with Session(engine) as session:
        application = session.get(Application, UUID(second_application["id"]))
        application.status = ApplicationStatus.SHORTLISTED
        session.add(application)
        session.commit()
    conflict_data = {**interview_data, "application_id": second_application["id"]}
    conflict_proposal = client.post(f"{API}/interviews", headers=recruiter, json=conflict_data)
    assert conflict_proposal.status_code == 201, conflict_proposal.text
    conflict_id = conflict_proposal.json()["id"]
    assert client.post(
        f"{API}/interviews/{interview_id}/confirm", headers=recruiter
    ).json()["status"] == "scheduled"
    assert client.post(
        f"{API}/interviews/{conflict_id}/confirm", headers=recruiter
    ).status_code == 409
    same_candidate_proposal = client.post(
        f"{API}/interviews",
        headers=recruiter,
        json={**interview_data, "evaluator_ids": [evaluator3_id]},
    )
    assert same_candidate_proposal.status_code == 201, same_candidate_proposal.text
    same_candidate_interview_id = same_candidate_proposal.json()["id"]
    assert client.post(
        f"{API}/interviews/{same_candidate_interview_id}/confirm",
        headers=recruiter,
    ).status_code == 409
    assert client.post(
        f"{API}/interviews/{same_candidate_interview_id}/cancel",
        headers=recruiter,
        json={"reason": "Conflicts with the confirmed interview"},
    ).status_code == 200
    notifications = client.get(f"{API}/notifications/me", headers=candidate).json()
    assert len(notifications) >= 2
    assert notifications[0]["email_status"] == "not_configured"
    assert client.post(
        f"{API}/notifications/{notifications[0]['id']}/read", headers=candidate
    ).json()["read_at"] is not None
    assert client.post(
        f"{API}/notifications/{notifications[0]['id']}/read", headers=second_candidate
    ).status_code == 404
    assert client.get(
        f"{API}/notifications/me", headers=make_user_headers(evaluator1_user_id)
    ).status_code == 200

    moved_start = slot_start + timedelta(hours=2)
    moved_end = moved_start + timedelta(hours=1)
    rescheduled = client.post(
        f"{API}/interviews/{interview_id}/reschedule",
        headers=recruiter,
        json={
            "starts_at": moved_start.isoformat(),
            "ends_at": moved_end.isoformat(),
            "comment": "Candidate requested a change",
        },
    )
    assert rescheduled.status_code == 200, rescheduled.text
    assert rescheduled.json()["starts_at"].startswith(moved_start.isoformat()[:19])
    assert len(client.get(f"{API}/interviews/{interview_id}/history", headers=recruiter).json()) == 3
    assert client.post(
        f"{API}/interviews/{interview_id}/complete", headers=recruiter
    ).json()["status"] == "completed"
    assert client.post(
        f"{API}/interviews/{conflict_id}/cancel",
        headers=recruiter,
        json={"reason": "Not needed anymore"},
    ).json()["status"] == "cancelled"

    form_response = client.post(
        f"{API}/evaluation-forms",
        headers=make_user_headers(evaluator2_user_id),
        json={
            "name": "Technical assessment",
            "stage": "technical",
            "criteria": [
                {"name": "Problem solving", "max_score": 5},
                {"name": "Communication", "max_score": 5},
            ],
        },
    )
    assert form_response.status_code == 201, form_response.text
    form_id = form_response.json()["id"]
    criteria = form_response.json()["criteria"]
    assert len(client.get(f"{API}/evaluation-forms", headers=make_user_headers(evaluator2_user_id)).json()) == 1
    assert len(client.get(f"{API}/evaluation-forms", headers=make_user_headers(evaluator1_user_id)).json()) == 1
    evaluation_data = {
        "interview_id": interview_id,
        "form_id": form_id,
        "criteria": [
            {"criterion_id": criteria[0]["id"], "score": 4},
            {"criterion_id": criteria[1]["id"], "score": 5},
        ],
        "recommendation": "recommend",
        "comments": "Good overall fit",
    }
    assert client.post(
        f"{API}/evaluations", headers=make_user_headers(evaluator3_user_id), json=evaluation_data
    ).status_code == 403
    invalid_score_data = {
        **evaluation_data,
        "criteria": [
            {"criterion_id": criteria[0]["id"], "score": 6},
            {"criterion_id": criteria[1]["id"], "score": 5},
        ],
    }
    assert client.post(
        f"{API}/evaluations",
        headers=make_user_headers(evaluator1_user_id),
        json=invalid_score_data,
    ).status_code == 422
    evaluation1 = client.post(
        f"{API}/evaluations", headers=make_user_headers(evaluator1_user_id), json=evaluation_data
    )
    assert evaluation1.status_code == 201, evaluation1.text
    assert evaluation1.json()["overall_score"] == 90
    assert client.post(
        f"{API}/evaluations", headers=make_user_headers(evaluator1_user_id), json=evaluation_data
    ).status_code == 409
    assert client.post(
        f"{API}/applications/{application_id}/decision",
        headers=hr,
        json={"decision": "accept"},
    ).status_code == 409
    evaluation2_data = {**evaluation_data, "criteria": [
        {"criterion_id": criteria[0]["id"], "score": 3},
        {"criterion_id": criteria[1]["id"], "score": 5},
    ]}
    assert client.post(
        f"{API}/evaluations", headers=make_user_headers(evaluator2_user_id), json=evaluation2_data
    ).status_code == 201
    with Session(engine) as session:
        application = session.get(Application, UUID(application_id))
        assert application.status == ApplicationStatus.EVALUATION_PENDING
    summary = client.get(
        f"{API}/applications/{application_id}/evaluation-summary",
        headers=make_user_headers(evaluator2_user_id),
    )
    assert summary.status_code == 200
    assert summary.json()["evaluation_count"] == 2
    assert summary.json()["average_score"] == 85

    assigned_manager = client.post(
        f"{API}/applications/{application_id}/decision-manager",
        headers=hr,
        json={"manager_id": str(manager_id)},
    )
    assert assigned_manager.status_code == 200, assigned_manager.text
    vote_url = f"{API}/applications/{application_id}/decision"
    unassigned_manager, _ = make_user_record(UserRole.MANAGER)
    assert client.post(
        vote_url, headers=unassigned_manager, json={"decision": "accept"}
    ).status_code == 403
    manager_vote = client.post(
        vote_url, headers=manager, json={"decision": "accept", "comment": "Strong fit"}
    )
    assert manager_vote.status_code == 200, manager_vote.text
    assert manager_vote.json()["decision"] is None
    final = client.post(
        vote_url, headers=hr, json={"decision": "accept", "comment": "Approved"}
    )
    assert final.status_code == 200, final.text
    assert final.json()["decision"] == "accept"
    assert client.get(f"{API}/applications/{application_id}", headers=recruiter).json()["status"] == "accepted"
    assert client.get(
        f"{API}/applications/{application_id}/history", headers=recruiter
    ).json()[-1]["new_status"] == "accepted"
    assert client.post(
        vote_url, headers=hr, json={"decision": "reject"}
    ).status_code == 409
    assert client.delete(
        f"{API}/evaluators/me/availability/{availability1.json()['id']}",
        headers=make_user_headers(evaluator1_user_id),
    ).status_code == 204
