"""Profile -> searchable chunks (pure code). One chunk per item, so a match always says WHAT KIND of evidence it is.

The text is written in English labels + the CV's own words, e.g.
  "job: Analyste BI at Banque Populaire (22 months). Tableaux de bord Power BI. Tools: Power BI, SQL"
  "training (course, 2 jours): Power BI"
so "Power BI" found in a 2-day training and "Power BI" found in a 22-month job are different chunks.
"""
from dataclasses import dataclass
from typing import Optional

from .schema import CVProfile


@dataclass
class Chunk:
    item_id: str
    section: str
    kind: str
    text: str
    quote: str = ""
    months: Optional[int] = None


def _join(*parts) -> str:
    return " ".join(p.strip() for p in parts if p and p.strip())


def _dates(start: str, end: str) -> str:
    return f"{start} to {end}" if start and end else start or end


def profile_chunks(p: CVProfile) -> list[Chunk]:
    chunks: list[Chunk] = []
    if p.headline or p.domains:
        chunks.append(Chunk("h0", "headline", "headline",
                            _join(f"profile: {p.headline}", f"Fields: {', '.join(p.domains)}." if p.domains else "")))
    for i, e in enumerate(p.experiences, 1):
        span = ", ".join(x for x in (f"{e.months} months" if e.months else "", _dates(e.start, e.end)) if x)
        head = f"{e.kind}: {e.title}" + (f" at {e.organization}" if e.organization else "") + (f" ({span})" if span else "")
        chunks.append(Chunk(f"e{i}", "experiences", e.kind,
                            _join(head + ".", e.summary, f"Tools: {', '.join(e.skills)}." if e.skills else ""),
                            e.quote, e.months))
    for i, x in enumerate(p.projects, 1):
        chunks.append(Chunk(f"p{i}", "projects", x.context,
                            _join(f"project ({x.context}): {x.name}.", x.summary,
                                  f"Technologies: {', '.join(x.technologies)}." if x.technologies else ""), x.quote))
    for i, d in enumerate(p.education, 1):
        where = ", ".join(v for v in (d.field, d.institution) if v)
        chunks.append(Chunk(f"d{i}", "education", d.status,
                            _join(f"education ({d.status}): {d.degree}" + (f", {where}" if where else ""),
                                  f"({_dates(d.start, d.end)})" if d.start or d.end else ""), d.quote))
    for i, t in enumerate(p.trainings, 1):
        detail = ", ".join(v for v in (t.kind, t.duration) if v)
        chunks.append(Chunk(f"t{i}", "trainings", t.kind,
                            _join(f"training ({detail}): {t.name}" + (f" by {t.provider}" if t.provider else "")), t.quote))
    for i, s in enumerate(p.skills, 1):
        chunks.append(Chunk(f"s{i}", "skills", s.category, f"skill ({s.category}): {s.name}", s.quote))
    for i, lang in enumerate(p.languages, 1):
        chunks.append(Chunk(f"l{i}", "languages", lang.level, f"language: {lang.language} ({lang.level})", lang.quote))
    return chunks
