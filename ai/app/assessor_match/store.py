"""Assessor profiles in the `ai` schema: one row per assessor + one embedded row per skill/language/description."""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import embeddings
from app.db import AssessorProfileRow, AssessorSkillRow
from app.security import strip_invisible


def _clean(items: list[str]) -> list[str]:
    out = []
    for item in items:
        text = " ".join(strip_invisible(item).split())
        if text and text.lower() not in {x.lower() for x in out}:
            out.append(text)
    return out


def knowledge_items(skills: list[str], languages: list[str], description: str) -> list[tuple[str, str]]:
    """(kind, text) pieces that get embedded and matched to rubric criteria."""
    items = [("skill", s) for s in skills] + [("language", l) for l in languages]
    if description.strip():
        items.append(("description", description.strip()))
    return items


def save_profile(s: Session, assessor_id: str, skills: list[str], description: str, languages: list[str],
                 unavailable: list[dict], updated_by: str = "") -> AssessorProfileRow:
    """Create or replace the profile and re-embed its pieces (local model, no tokens)."""
    skills, languages = _clean(skills), _clean(languages)
    description = " ".join(strip_invisible(description).split())
    row = s.get(AssessorProfileRow, assessor_id)
    if row is None:
        row = AssessorProfileRow(assessor_id=assessor_id)
        s.add(row)
    row.skills, row.languages, row.description = skills, languages, description
    row.unavailable = sorted(unavailable, key=lambda u: u["start"])
    row.updated_by, row.updated_at = updated_by, datetime.now(timezone.utc)
    s.flush()
    s.execute(delete(AssessorSkillRow).where(AssessorSkillRow.assessor_id == assessor_id))
    items = knowledge_items(skills, languages, description)
    vectors = embeddings.embed_passages([t for _, t in items])
    s.add_all([AssessorSkillRow(assessor_id=assessor_id, kind=k, text=t, embedding=v)
               for (k, t), v in zip(items, vectors)])
    s.flush()
    return row


def get_profile(s: Session, assessor_id: str) -> Optional[AssessorProfileRow]:
    return s.get(AssessorProfileRow, assessor_id)


def delete_profile(s: Session, assessor_id: str) -> bool:
    row = s.get(AssessorProfileRow, assessor_id)
    if row is None:
        return False
    s.delete(row)  # skills go with it (ON DELETE CASCADE)
    return True


def load_profiles(s: Session, ids: list[str]) -> dict[str, tuple[AssessorProfileRow, list[tuple[str, list[float]]]]]:
    """id -> (profile, [(text, vector)]) for the assessors that have a profile."""
    if not ids:
        return {}
    rows = {r.assessor_id: r for r in s.scalars(select(AssessorProfileRow).where(AssessorProfileRow.assessor_id.in_(ids)))}
    pieces: dict[str, list[tuple[str, list[float]]]] = {i: [] for i in rows}
    for sk in s.scalars(select(AssessorSkillRow).where(AssessorSkillRow.assessor_id.in_(list(rows)))
                        .order_by(AssessorSkillRow.id)):
        pieces[sk.assessor_id].append((sk.text, [float(x) for x in sk.embedding]))
    return {i: (rows[i], pieces[i]) for i in rows}


def parse_unavailable(raw: list[dict]) -> list[tuple[datetime, datetime, str]]:
    out = []
    for u in raw or []:
        try:
            out.append((datetime.fromisoformat(u["start"]), datetime.fromisoformat(u["end"]), u.get("reason", "")))
        except (KeyError, TypeError, ValueError):
            continue
    return out
