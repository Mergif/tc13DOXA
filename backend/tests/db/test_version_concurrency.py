"""Two saves at the same moment get version 1 and version 2 (the posting row is locked),
instead of one of them failing on the (posting_id, version_no) unique constraint.

Uses real commits on the test database (two connections), then deletes its rows."""

import threading
import time

from sqlalchemy import text
from sqlmodel import Session, select

from app.integrations.ai_schemas import PostingContent, Terms
from app.models import JobPosting, JobPostingVersion
from app.models.enums import PostingVersionSource
from app.services.postings import save_version
from tests.conftest import Factory
from tests.integrations.test_ai_client import JOB_REQUEST, POSTING


def _save(engine, posting_id, user_id, results, label):
    with Session(engine) as s:
        version = save_version(
            s, posting_id, user_id, source=PostingVersionSource.MANUAL_EDIT,
            content=PostingContent.model_validate(POSTING), terms=Terms(), missing=[], ready=True,
        )
        results[label] = (version.version_no, time.monotonic())


def test_concurrent_saves_are_numbered_one_after_the_other(engine):
    with Session(engine) as setup:
        make = Factory(setup)
        posting = make.draft_posting(make.approved_request(job_request=JOB_REQUEST.model_dump(mode="json")))
        ids = {"posting": posting.id, "request": posting.recruitment_request_id, "user": posting.created_by}
        setup.commit()

    results: dict = {}
    try:
        with Session(engine) as holder:
            # Connection A locks the posting (as save_version does) ...
            holder.exec(select(JobPosting).where(JobPosting.id == ids["posting"]).with_for_update()).one()
            # ... while connection B tries to save a version: it must wait.
            other = threading.Thread(target=_save, args=(engine, ids["posting"], ids["user"], results, "B"))
            other.start()
            time.sleep(0.5)
            assert "B" not in results, "B should be waiting for A's lock"
            released_at = time.monotonic()
            holder.commit()  # A releases the lock
        other.join(timeout=10)
        _save(engine, ids["posting"], ids["user"], results, "C")

        assert results["B"][0] == 1 and results["B"][1] >= released_at
        assert results["C"][0] == 2
    finally:
        with engine.begin() as conn:
            p = {"p": ids["posting"]}
            conn.execute(text("UPDATE job_postings SET current_version_id = NULL WHERE id = :p"), p)
            conn.execute(text("DELETE FROM job_posting_versions WHERE posting_id = :p"), p)
            conn.execute(text("DELETE FROM job_postings WHERE id = :p"), p)
            request = conn.execute(text("SELECT requested_by, reviewed_by FROM recruitment_requests WHERE id = :r"),
                                   {"r": ids["request"]}).one()
            conn.execute(text("DELETE FROM recruitment_requests WHERE id = :r"), {"r": ids["request"]})
            conn.execute(text("DELETE FROM users WHERE id IN (:a, :b, :c)"),
                         {"a": request.requested_by, "b": request.reviewed_by, "c": ids["user"]})
        with Session(engine) as check:
            assert check.exec(select(JobPostingVersion).where(JobPostingVersion.posting_id == ids["posting"])).all() == []
