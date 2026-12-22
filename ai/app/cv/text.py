"""PDF -> clean text -> redacted text (no name, contact or links). Pure code, no AI.

The redacted text is what goes to the LLM. The name and the city stay on our side (CVRecord).
"""
import io
import re
import unicodedata
from dataclasses import dataclass, field

from pypdf import PdfReader

from app.security import strip_invisible

# Section headings seen in the CVs (French and English), lower-case, without accents.
HEADINGS = [
    "profil", "profile", "summary", "resume", "a propos", "about me", "objectif", "objective",
    "experience", "experiences", "experience professionnelle", "experiences professionnelles", "professional experience",
    "work experience", "parcours professionnel", "stages", "internships",
    "projets", "projects", "projets academiques", "academic projects", "personal projects", "projets personnels",
    "formation", "formations", "education", "parcours academique", "diplomes",
    "competences", "competences techniques", "skills", "technical skills", "hard skills", "soft skills",
    "langues", "languages", "certifications", "certificats", "certificates", "trainings", "formations complementaires",
    "qualites personnelles", "qualites", "personal qualities", "centres d'interet", "interests", "hobbies",
    "activites", "activities", "vie associative", "extracurricular activities", "leadership", "awards", "prix",
    "references",
]

# heading -> the profile list it feeds (used to spot a whole section the model skipped)
SECTION_OF = {
    "experience": "experiences", "experiences": "experiences", "experience professionnelle": "experiences",
    "experiences professionnelles": "experiences", "professional experience": "experiences", "work experience": "experiences",
    "projets": "projects", "projects": "projects", "projets academiques": "projects", "academic projects": "projects",
    "personal projects": "projects", "projets personnels": "projects",
    "formation": "education", "education": "education", "parcours academique": "education", "diplomes": "education",
    "langues": "languages", "languages": "languages",
    "competences": "skills", "competences techniques": "skills", "skills": "skills", "technical skills": "skills",
    "certifications": "trainings", "certificats": "trainings", "certificates": "trainings", "trainings": "trainings",
    "formations complementaires": "trainings",
}

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_URL = re.compile(r"(https?://\S+|www\.\S+|\b(linkedin|github|gitlab|behance)\.com/\S*)", re.IGNORECASE)
_PHONE = re.compile(r"(?<![\w+])(?:\+\d{2,3}[\s.-]?(?:\(0\))?|0)\d(?:[\s.-]?\d){7,8}(?!\d)")  # +213 / 0 numbers, not dates
_SPACED_ACCENT = re.compile(r" ?([\u0300-\u036f])(\w)")  # "Sup ́erieure" -> "Supérieure" (accent belongs to the next letter)


def plain(s: str) -> str:
    """Lower-case, no accents, single spaces: used to compare text."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().lower()


def pdf_to_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return clean_text("\n".join(page.extract_text() or "" for page in reader.pages))


def clean_text(text: str) -> str:
    text = strip_invisible(text)
    text = _SPACED_ACCENT.sub(r"\2\1", text)
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\u00a0", " ").replace("’", "'")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    out, blank = [], False
    for line in lines:
        if line:
            out.append(line)
            blank = False
        elif not blank:
            out.append("")
            blank = True
    return "\n".join(out).strip()


def is_heading(line: str) -> bool:
    return plain(line).rstrip(" :") in HEADINGS


def sections_in(text: str) -> set:
    """Profile lists the CV has a heading for (e.g. {"education", "skills"})."""
    return {SECTION_OF[h] for h in (plain(l).rstrip(" :") for l in text.splitlines()) if h in SECTION_OF}


@dataclass
class Redacted:
    text: str                 # what the LLM sees
    name: str = ""
    city: str = ""
    removed: list = field(default_factory=list)  # kinds of things removed, for the log


def redact(text: str) -> Redacted:
    """Remove the header (name, city line) and every email, phone number and link."""
    lines = text.splitlines()
    first_heading = next((i for i, l in enumerate(lines) if is_heading(l)), None)
    header_end = first_heading if first_heading is not None and first_heading <= 6 else min(2, len(lines))
    # A name / title / city line is short: a long line is already the CV's content, keep it.
    first_long = next((i for i, l in enumerate(lines[:header_end]) if len(l.split()) > 12), None)
    if first_long is not None:
        header_end = first_long
    header = [l for l in lines[:header_end] if l.strip()]

    name = header[0] if header and len(header[0].split()) <= 5 else ""
    city, kept = "", []  # header lines look like "Comptable junior | Bab Ezzouar, Alger, Algérie" or "Batna · Algeria"
    for l in header[1:]:
        for part in (p.strip() for p in l.split("|")):
            if not part or _EMAIL.search(part) or _URL.search(part) or _PHONE.search(part):
                continue
            if not city and ("·" in part or "," in part or "alg" in plain(part)):
                places = [x.strip() for x in re.split(r"\s*[·,–]\s*", part) if x.strip()]
                city = places[-2] if len(places) >= 3 else places[0]
            elif not city and len(part.split()) <= 6:
                kept.append(part)  # the role they target: useful, not personal

    body = "\n".join(kept + lines[header_end:])
    removed = ["header"] if header else []
    for kind, pattern in (("email", _EMAIL), ("url", _URL), ("phone", _PHONE)):
        body, n = pattern.subn(f"[{kind}]", body)
        if n:
            removed.append(kind)
    if name:  # the name can appear again in the body (signature, "I, X, ...")
        body, n = re.subn(re.escape(name), "[candidate]", body, flags=re.IGNORECASE)
        if n:
            removed.append("name")
    return Redacted(body.strip(), name, city, removed)


# ---------------- keywords (search + screening) ----------------

STOPWORDS = set("""
a au aux avec ce ces dans de des du en et la le les leur ou par pour qui que sur un une est sont ont a été
the a an and of in on for with to at by from or is are was were who which that have has as
candidat candidats candidate candidates profil profile cv experience experiences years ans annees knowledge connaissance connaissances worked travaille skills competences
""".split())


def keywords(question: str) -> list[str]:
    words = re.findall(r"[a-z0-9+#.]+", plain(question))
    return list(dict.fromkeys(w.strip(".") for w in words if len(w.strip(".")) >= 2 and w.strip(".") not in STOPWORDS))


def has_word(word: str, text_plain: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text_plain) is not None
