import os
import tempfile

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
