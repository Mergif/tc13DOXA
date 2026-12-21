"""Saving profiles + chunks in the `ai` schema, and the basic retrieval queries (the "R" of the RAG)."""
import re
from typing import Optional

from sqlalchemy import delete, func, literal_column, select
from sqlalchemy.orm import Session

from app import embeddings
from app.db import CVChunk, CVProfileRow

from .chunks import profile_chunks
from .schema import CVRecord
from .text import plain


def save_record(s: Session, rec: CVRecord) -> int:
    """Insert or replace one CV (profile + chunks, embedded locally). Returns the number of chunks."""
    chunks = profile_chunks(rec.profile)
    vectors = embeddings.embed_passages([c.text for c in chunks])
    s.execute(delete(CVChunk).where(CVChunk.cv_id == rec.cv_id))
    s.merge(CVProfileRow(
        cv_id=rec.cv_id, name=rec.name, city=rec.city, language=rec.language, as_of=rec.as_of,
        profile=rec.profile.model_dump(mode="json"), experience_months=rec.experience_months,
    ))
    s.flush()
    s.add_all(CVChunk(cv_id=rec.cv_id, item_id=c.item_id, section=c.section, kind=c.kind, months=c.months,
                      text=c.text, quote=c.quote, embedding=v) for c, v in zip(chunks, vectors))
    return len(chunks)


def counts(s: Session) -> tuple:
    return s.scalar(select(func.count()).select_from(CVProfileRow)), s.scalar(select(func.count()).select_from(CVChunk))


STOPWORDS = set("""
a au aux avec ce ces dans de des du en et la le les leur ou par pour qui que sur un une est sont ont a été
the a an and of in on for with to at by from or is are was were who which that have has as
candidat candidats candidate candidates profil profile cv experience experiences years ans annees knowledge connaissance connaissances worked travaille skills competences
""".split())
KEYWORD_BONUS = 0.08  # added to the similarity when ALL the question's keywords are in the chunk (pro rata otherwise)


def keywords(question: str) -> list[str]:
    words = re.findall(r"[a-z0-9+#.]+", plain(question))
    return list(dict.fromkeys(w.strip(".") for w in words if len(w.strip(".")) >= 2 and w.strip(".") not in STOPWORDS))


def search_chunks(s: Session, question: str, k: int = 20, cv_ids: Optional[list] = None,
                  sections: Optional[list] = None) -> list[dict]:
    """Hybrid search: vector similarity (meaning, French/English) + a bonus for the question's keywords.
    Filters: cv_ids (access rights decided by the backend), sections (e.g. only experiences)."""
    qv = embeddings.embed_query(question)
    words = keywords(question)
    distance = CVChunk.embedding.cosine_distance(qv)

    def base():
        stmt = select(CVChunk, (1 - distance).label("similarity"))
        if cv_ids is not None:
            stmt = stmt.where(CVChunk.cv_id.in_(cv_ids))
        if sections:
            stmt = stmt.where(CVChunk.section.in_(sections))
        return stmt

    rows = {c.id: (c, sim) for c, sim in s.execute(base().order_by(distance).limit(k * 4))}
    if words:  # chunks containing any keyword, even if their vector is not in the top
        tsq = func.to_tsquery(literal_column("'simple'"), " | ".join(words))
        for c, sim in s.execute(base().where(CVChunk.tsv.op("@@")(tsq)).order_by(distance).limit(k * 4)):
            rows[c.id] = (c, sim)

    hits = []
    for c, sim in rows.values():
        haystack = plain(f"{c.text} {c.quote}")
        found = [w for w in words if re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", haystack)]
        share = len(found) / len(words) if words else 0.0
        hits.append({
            "cv_id": c.cv_id, "item_id": c.item_id, "section": c.section, "kind": c.kind, "months": c.months,
            "text": c.text, "quote": c.quote, "similarity": round(float(sim), 4), "keywords": found,
            "score": round(float(sim) + KEYWORD_BONUS * share, 4),
        })
    hits.sort(key=lambda h: -h["score"])
    return hits[:k]
