"""Public job board: only published, open postings, only public fields."""

from datetime import timedelta

from app.models.base import utcnow
from app.models.enums import JobPostingStatus


def test_only_open_published_postings_are_listed(client, make, session):
    open_posting = make.posting()  # PUBLISHED, deadline in 30 days
    draft = make.posting(status=JobPostingStatus.DRAFT)
    expired = make.posting()
    expired.published_at = utcnow() - timedelta(days=2)
    expired.application_deadline = utcnow() - timedelta(minutes=1)
    session.flush()

    jobs = client.get("/api/v1/jobs").json()  # no login
    ids = {j["id"] for j in jobs}
    assert str(open_posting.id) in ids and str(draft.id) not in ids and str(expired.id) not in ids
    job = next(j for j in jobs if j["id"] == str(open_posting.id))
    assert job["title"] == "Analyste de données" and job["required_document_types"] == ["cv"]
    assert set(job["content"]) <= {"title", "company", "summary", "responsibilities", "required", "trainable",
                                   "bonus", "locations", "terms", "how_to_apply", "full_text"}

    assert client.get(f"/api/v1/jobs/{open_posting.id}").status_code == 200
    assert client.get(f"/api/v1/jobs/{draft.id}").status_code == 404
    assert client.get(f"/api/v1/jobs/{expired.id}").status_code == 404


def test_lists_carry_names_and_titles(client, make, as_, session):
    from app.models.user import UserRole

    posting = make.posting()
    candidate = make.candidate()
    document = make.document(candidate)
    from app.models import Application
    make.add(Application(job_posting_id=posting.id, candidate_id=candidate.id, cv_document_id=document.id))
    headers, _ = as_(UserRole.RECRUITER)
    row = next(r for r in client.get("/api/v1/applications", headers=headers).json()
               if r["job_posting_id"] == str(posting.id))
    assert row["job_title"] == "Analyste de données" and row["candidate_name"] and "@" in row["candidate_email"]
    from app.models import User
    me_headers, _ = as_(UserRole.CANDIDATE, session.get(User, candidate.user_id))
    mine = client.get("/api/v1/applications/me", headers=me_headers).json()
    assert mine[0]["job_title"] == "Analyste de données" and "candidate_name" not in mine[0]
    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert "department" in me
