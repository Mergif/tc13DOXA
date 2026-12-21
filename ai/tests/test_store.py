"""Saving and searching chunks in a REAL Postgres + pgvector (the Docker one). Opt-in:  pytest -m db
Uses a fake embedder (word hashing) so it needs neither the model download nor any token."""
import hashlib
import math
from datetime import date

import pytest

from app import db, embeddings
from app.cv.schema import CVRecord, add_durations
from app.cv.store import delete_record, save_record, search_chunks
from tests.test_cv import profile

pytestmark = pytest.mark.db


class WordHashEmbedder:
    """Texts sharing words get close vectors: enough to test the SQL, not the model."""

    def _vec(self, text):
        v = [0.0] * db.EMBED_DIM
        for w in text.lower().replace(":", " ").replace(".", " ").split():
            if w in ("query", "passage"):
                continue
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % db.EMBED_DIM] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setattr(embeddings, "get_embedder", lambda: WordHashEmbedder())
    db.init_db()
    ids = ["test-cv-1", "test-cv-2"]
    yield ids
    with db.session() as s:
        s.query(db.CVProfileRow).filter(db.CVProfileRow.cv_id.in_(ids)).delete()
        s.commit()


def test_save_replace_and_search(store):
    p, months = add_durations(profile(), date(2022, 12, 1))
    other = profile(experiences=[], trainings=[], skills=[{"name": "Comptabilité", "category": "domain", "quote": "x"}])
    with db.session() as s:
        n = save_record(s, CVRecord(cv_id="test-cv-1", profile=p, experience_months=months))
        save_record(s, CVRecord(cv_id="test-cv-2", profile=other))
        n_again = save_record(s, CVRecord(cv_id="test-cv-1", profile=p, experience_months=months))  # replaces, no duplicates
        s.commit()
        assert n == n_again == 8
        assert s.query(db.CVChunk).filter(db.CVChunk.cv_id == "test-cv-1").count() == 8

        hits = search_chunks(s, "Power BI", k=5, cv_ids=store)
        assert hits[0]["cv_id"] == "test-cv-1" and hits[0]["keywords"] == ["power", "bi"]
        assert {"e1", "t1"} <= {h["item_id"] for h in hits}  # the job AND the 2-day training are both found...
        job = next(h for h in hits if h["item_id"] == "e1")
        assert job["kind"] == "job" and job["months"] == 22   # ...and they say what they are

        only_trainings = search_chunks(s, "Power BI", k=5, cv_ids=store, sections=["trainings"])
        assert [h["item_id"] for h in only_trainings] == ["t1"]
        assert search_chunks(s, "Power BI", k=5, cv_ids=["test-cv-2"])[0]["cv_id"] == "test-cv-2"  # access filter


def test_keywords_ignore_small_words():
    from app.cv.text import keywords
    assert keywords("Power BI dans une banque") == ["power", "bi", "banque"]
    assert keywords("C++ et Node.js pour le candidat") == ["c++", "node.js"]


def test_delete_record_removes_profile_and_chunks(store):
    p, _ = add_durations(profile(), date(2026, 1, 1))
    with db.session() as s:
        save_record(s, CVRecord(cv_id="test-cv-1", profile=p))
        s.commit()
        assert delete_record(s, "test-cv-1") is True
        s.commit()
        assert s.get(db.CVProfileRow, "test-cv-1") is None
        assert s.query(db.CVChunk).filter(db.CVChunk.cv_id == "test-cv-1").count() == 0
        assert delete_record(s, "test-cv-1") is False
