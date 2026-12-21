"""The structured CV profile ("standard form"), and the code that checks it. Made once per CV.

Split of work:
  - the LLM reads the CV and fills the profile, with a short exact quote for every item;
  - code checks each quote really is in the CV (else the item is dropped), computes durations,
    and keeps the name / city out of what the LLM sees.
"""
import json
import re
from datetime import date
from typing import ClassVar, Literal, Optional, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .text import plain

ExperienceKind = Literal["job", "internship", "freelance", "academic", "club", "volunteer", "other"]
ProjectContext = Literal["professional", "academic", "personal", "hackathon", "club"]
TrainingKind = Literal["certification", "course", "bootcamp", "workshop", "online"]
SkillCategory = Literal["technical", "tool", "domain", "soft"]
LanguageLevel = Literal["native", "fluent", "professional", "intermediate", "basic", "unknown"]

QUOTE = "Copy 4 to 20 words EXACTLY as written in the CV (same spelling, even if it looks broken). Never rephrase."
DATE = "YYYY-MM or YYYY as written; empty if not given."


def _as_list(v, key: str = "name"):
    """Bring the shapes models invent back to a list of objects:
    None -> []                        "Python" / ["Python", "SQL"] -> [{"name": "Python"}, ...]
    {"category": "x", "items": [...]} -> the items, each with category "x"
    {"technical": ["Python"], "tool": ["Git"]} -> [{"name": "Python", "category": "technical"}, ...]
    {"degree": ["A", "B"], "school": ["X", "Y"]} (list turned inside out) -> [{"degree": "A", "school": "X"}, ...]
    one object -> [object]"""
    if v is None:
        return []
    if isinstance(v, str):
        v = [v]
    if isinstance(v, list):
        return [{key: x} if isinstance(x, str) else x for x in v]
    if not isinstance(v, dict):
        return v
    wrapped = [k for k, x in v.items() if isinstance(x, list) and x and all(isinstance(i, dict) for i in x)]
    if len(wrapped) == 1:
        extra = {k: x for k, x in v.items() if not isinstance(x, (list, dict))}
        return [{**extra, **item} for item in v[wrapped[0]]]
    cols = list(v.values())
    if cols and all(isinstance(c, list) and all(isinstance(i, str) for i in c) for c in cols):
        if len({len(c) for c in cols}) == 1 and any(k in v for k in (key, "degree", "title", "language")):
            return [dict(zip(v.keys(), row)) for row in zip(*cols)]
        return [{key: name, "category": cat} for cat, names in v.items() for name in names]
    return [v]


class _Item(BaseModel):
    """The model's output is often a bit off: another key name ('role' for 'title'), 'Job' or 'training' for a fixed
    value, a list sent as a JSON string or turned inside out. Repair what is safe instead of failing the whole CV."""

    model_config = ConfigDict(json_schema_extra=lambda schema, cls: schema.update(
        required=sorted(set(schema.get("required", [])) | set(getattr(cls, "ASK_FOR", ())))))

    ASK_FOR: ClassVar[tuple] = ()  # shown to the model as required, but tolerated when missing (the guard decides)
    ENUMS: ClassVar[dict] = {}    # field -> (fallback, {synonym: value})
    ALIASES: ClassVar[dict] = {}  # key the model sometimes uses -> our field
    LISTS: ClassVar[tuple] = ()

    @model_validator(mode="before")
    @classmethod
    def _repair(cls, data):
        if not isinstance(data, dict):
            return data
        data = dict(data)
        for k, v in list(data.items()):
            if isinstance(v, str) and v.strip()[:1] in ("[", "{"):
                try:
                    data[k] = json.loads(v)
                except ValueError:
                    pass
        for alt, real in cls.ALIASES.items():
            if alt in data and not data.get(real):
                data[real] = data.pop(alt)
        for k in cls.LISTS:
            if k == "domains":  # plain strings
                v = data.get(k)
                data[k] = [v] if isinstance(v, str) else (v or [])
            else:
                data[k] = _as_list(data.get(k), "language" if k == "languages" else "name")
        for k, (fallback, synonyms) in cls.ENUMS.items():
            v = data.get(k)
            if v is None or isinstance(v, str):
                v = (v or "").strip().strip("'\"").strip().lower()
                data[k] = v if v in get_args(cls.model_fields[k].annotation) else synonyms.get(v, fallback)
        return data


class Experience(_Item):
    ASK_FOR: ClassVar[tuple] = ("title", "kind", "summary", "quote")
    ENUMS: ClassVar[dict] = {"kind": ("other", {
        "employment": "job", "full-time": "job", "part-time": "job", "cdi": "job", "cdd": "job", "work": "job",
        "professional": "job", "stage": "internship", "intern": "internship", "self-employed": "freelance",
        "contract": "freelance", "project": "academic", "school project": "academic", "student project": "academic",
        "association": "club", "student club": "club", "volunteering": "volunteer", "benevolat": "volunteer"})}
    ALIASES: ClassVar[dict] = {"role": "title", "position": "title", "headline": "title", "job_title": "title",
                               "company": "organization", "employer": "organization"}
    title: str = ""
    organization: str = ""
    kind: ExperienceKind = Field(description="job, internship (stage), freelance, academic (school project listed as experience), club (student club role), volunteer.")
    start: str = Field("", description=DATE)
    end: str = Field("", description=DATE + " 'present' if ongoing.")
    summary: str = Field("", description="One sentence: what they did. In the CV's language.")
    skills: list[str] = Field(default_factory=list, description="Tools / skills used in THIS experience, as named in the CV.")
    quote: str = Field("", description=QUOTE)
    months: Optional[int] = None  # computed by code


class Project(_Item):
    ASK_FOR: ClassVar[tuple] = ("name", "context", "summary", "quote")
    ENUMS: ClassVar[dict] = {"context": ("personal", {"school": "academic", "university": "academic", "work": "professional",
                                                     "association": "club"})}
    ALIASES: ClassVar[dict] = {"title": "name"}
    name: str = ""
    context: ProjectContext
    start: str = Field("", description=DATE)
    end: str = Field("", description=DATE)
    summary: str = Field("", description="One sentence. In the CV's language.")
    technologies: list[str] = Field(default_factory=list)
    quote: str = Field("", description=QUOTE)


class Education(_Item):
    ASK_FOR: ClassVar[tuple] = ("degree", "quote")
    ENUMS: ClassVar[dict] = {"status": ("completed", {"in progress": "ongoing", "current": "ongoing", "expected": "ongoing"})}
    ALIASES: ClassVar[dict] = {"school": "institution", "diploma": "degree", "title": "degree"}
    degree: str = Field("", description="As written in the CV (e.g. 'Ingénieur d'État', 'Licence', 'Baccalauréat'). Never translate or guess a level.")
    field: str = ""
    institution: str = ""
    start: str = Field("", description=DATE)
    end: str = Field("", description=DATE + " Expected date if ongoing.")
    status: Literal["completed", "ongoing"] = "completed"
    quote: str = Field("", description=QUOTE)


class Training(_Item):
    ASK_FOR: ClassVar[tuple] = ("name", "kind", "quote")
    ENUMS: ClassVar[dict] = {"kind": ("course", {"certificate": "certification", "mooc": "online", "training": "course"})}
    ALIASES: ClassVar[dict] = {"title": "name"}
    name: str = ""
    provider: str = ""
    kind: TrainingKind
    duration: str = Field("", description="How LONG it lasted, as written (e.g. '2 jours', '40h', '3 months'). Not a year or a date. Empty if not given.")
    quote: str = Field("", description=QUOTE)


class Skill(_Item):
    ASK_FOR: ClassVar[tuple] = ("name", "category", "quote")
    ENUMS: ClassVar[dict] = {"category": ("technical", {"software": "tool", "soft skill": "soft", "language": "technical"})}
    name: str = ""
    category: SkillCategory = Field(description="technical (language, method), tool (software), domain (business field), soft.")
    quote: str = Field("", description=QUOTE)


class LanguageSkill(_Item):
    ASK_FOR: ClassVar[tuple] = ("language", "level", "quote")
    ENUMS: ClassVar[dict] = {"level": ("unknown", {"courant": "fluent", "bilingue": "fluent", "maternelle": "native",
                                                  "c1": "fluent", "c2": "fluent", "b1": "intermediate", "b2": "intermediate",
                                                  "a1": "basic", "a2": "basic", "notions": "basic", "beginner": "basic"})}
    ALIASES: ClassVar[dict] = {"name": "language"}
    language: str = Field("", description="Language name in English: French, English, Arabic, Tamazight, Spanish...")
    level: LanguageLevel = Field(description="native (maternelle), fluent (courant, bilingue, C1-C2), professional, intermediate (B1-B2), basic (notions, A1-A2), unknown.")
    quote: str = Field("", description=QUOTE)


class CVProfile(_Item):
    ASK_FOR: ClassVar[tuple] = ("headline", "domains")
    """Everything the CV says, in one fixed shape whatever the CV's language or layout."""

    LISTS: ClassVar[tuple] = ("domains", "experiences", "projects", "education", "trainings", "skills", "languages")

    headline: str = Field("", description="One sentence: who this candidate is (level, field, what they look for). In the CV's language.")
    domains: list[str] = Field(default_factory=list, description="1 to 3 professional fields in English, e.g. software development, accounting, marketing, data analysis.")
    experiences: list[Experience] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    trainings: list[Training] = Field(default_factory=list, description="Courses, certifications, MOOCs, bootcamps, workshops (not degrees).")
    skills: list[Skill] = Field(default_factory=list)
    languages: list[LanguageSkill] = Field(default_factory=list)


class CVRecord(BaseModel):
    """What we store for one CV."""

    cv_id: str
    as_of: str = ""                       # date the CV was received; "present" in the CV means this date
    language: Literal["fr", "en"] = "fr"  # main language of the CV, detected by code
    name: str = ""                 # from the header, never sent to the LLM
    city: str = ""
    profile: CVProfile
    experience_months: dict[str, int] = Field(default_factory=dict)  # per kind (job, internship...), computed by code
    dropped: list[str] = Field(default_factory=list)                  # items whose quote is not in the CV
    removed: list[str] = Field(default_factory=list)                  # what redaction removed (header, email...)
    tokens: int = 0


# ---------------- quote check ----------------

def squash(s: str) -> str:
    """No accents, no case, no spaces, no punctuation: survives PDF glitches like 'Sup erieure'."""
    return re.sub(r"[^a-z0-9]", "", plain(s))


def quote_found(quote: str, text: str, squashed_text: Optional[str] = None) -> bool:
    q = squash(quote)
    if len(q) < 3:  # "C", "R", "Go": must be a whole word of the CV
        return bool(q) and re.search(rf"(?<![\w+#]){re.escape(quote.strip())}(?![\w+#])", text) is not None
    st = squashed_text if squashed_text is not None else squash(text)
    if q in st:
        return True
    # small differences (a word added or dropped): most of the quote's words must be in the CV
    words = [squash(w) for w in plain(quote).split() if len(squash(w)) >= 3]
    return len(words) >= 3 and sum(w in st for w in words) / len(words) >= 0.85


LISTS = ("experiences", "projects", "education", "trainings", "skills", "languages")


def _label(item) -> str:
    for attr in ("title", "name", "degree", "language", "organization", "institution"):
        if getattr(item, attr, ""):
            return getattr(item, attr)
    return ""


LANGUAGE_NAMES = {  # English name -> how CVs write it
    "french": ["french", "francais"], "english": ["english", "anglais"], "arabic": ["arabic", "arabe"],
    "tamazight": ["tamazight", "berbere", "kabyle", "amazigh", "chaoui", "mozabite"], "spanish": ["spanish", "espagnol"],
    "german": ["german", "allemand"], "italian": ["italian", "italien"], "turkish": ["turkish", "turc"],
    "chinese": ["chinese", "chinois", "mandarin"], "russian": ["russian", "russe"], "korean": ["korean", "coreen"],
    "japanese": ["japanese", "japonais"], "portuguese": ["portuguese", "portugais"],
}


def _names_in_quote(item, list_name: str) -> bool:
    """The quote must be ABOUT the item: a language quote names the language, a skill quote names the skill."""
    q = plain(item.quote)
    if list_name == "languages":
        lang = plain(item.language)
        return any(alias in q for alias in LANGUAGE_NAMES.get(lang, [lang]))
    if list_name == "skills":
        name = squash(item.name)
        if name and name in squash(item.quote):
            return True
        words = [squash(w) for w in plain(item.name).split() if len(squash(w)) >= 3]
        return bool(words) and sum(w in squash(item.quote) for w in words) / len(words) >= 0.5
    return True


def _evidence_from_label(item, list_name: str, text: str) -> str:
    """Return the item's label if it appears in the CV (for a language: the CV's line that names it), else ''."""
    if list_name == "languages":
        aliases = LANGUAGE_NAMES.get(plain(item.language), [plain(item.language)])
        return next((line for line in text.splitlines() if any(a in plain(line) for a in aliases)), "")
    return _label(item)


def detect_language(text: str) -> str:
    words = re.findall(r"[a-zà-ÿ]+", text.lower())
    fr = sum(w in {"et", "de", "des", "les", "en", "pour", "avec", "du", "une", "dans", "compétences", "expériences"} for w in words)
    en = sum(w in {"and", "of", "the", "for", "with", "in", "to", "skills", "experience", "projects"} for w in words)
    return "en" if en > fr else "fr"


def guard_profile(profile: CVProfile, text: str) -> tuple:
    """Drop every item whose quote is not in the CV, or is not about the item. Returns (profile, dropped labels)."""
    st = squash(text)
    dropped, updates = [], {}
    for name in LISTS:
        kept = []
        for item in getattr(profile, name):
            if not item.quote.strip():  # no quote: the item's own name is the evidence
                item = item.model_copy(update={"quote": _evidence_from_label(item, name, text)})
            ok = quote_found(item.quote, text, st) and _names_in_quote(item, name)
            if not ok:  # wrong quote: keep the item if its own name is in the CV
                fallback = item.model_copy(update={"quote": _evidence_from_label(item, name, text)})
                if quote_found(fallback.quote, text, st) and _names_in_quote(fallback, name):
                    item, ok = fallback, True
            if ok:
                kept.append(item)
            else:
                dropped.append(f"{name}: {_label(item)!r} (not found in the CV; quote was {item.quote[:60]!r})")
        updates[name] = kept
    updates["trainings"] = [t.model_copy(update={"duration": ""}) if _JUST_A_DATE.match(t.duration) else t
                            for t in updates["trainings"]]  # "2021" is when, not how long
    return profile.model_copy(update=updates), dropped


_JUST_A_DATE = re.compile(r"^\s*\(?\s*(\w+\.?\s+)?(19|20)\d{2}(\s*[-–/]\s*((\w+\.?\s+)?(19|20)\d{2}|\d{1,2}))?\s*\)?\s*$")


# ---------------- durations ----------------

_YM = re.compile(r"^\s*(\d{4})(?:[-/.](\d{1,2}))?\s*$")


def _parse(value: str, is_end: bool, today: date):
    v = plain(value or "")
    if v in ("present", "now", "current", "aujourd'hui", "en cours", "actuel", "ongoing"):
        return today.year, today.month
    m = _YM.match(v)
    if not m:
        return None
    year, month = int(m.group(1)), m.group(2)
    if month is None or not 1 <= int(month) <= 12:
        return year, 12 if is_end else 1
    return year, int(month)


def _span(start: str, end: str, as_of: date):
    """(first month, last month) as month numbers, end capped at as_of. Missing end = one month. None if unknown."""
    s = _parse(start, False, as_of)
    if s is None:
        return None
    e = _parse(end, True, as_of) if (end or "").strip() else s
    if e is None:
        return None
    e = min(e, (as_of.year, as_of.month))
    a, b = s[0] * 12 + s[1], e[0] * 12 + e[1]
    return (a, b) if b >= a else None


def months_between(start: str, end: str, as_of: Optional[date] = None) -> Optional[int]:
    """Inclusive month count ("present" = as_of: the date the CV was received)."""
    span = _span(start, end, as_of or date.today())
    return span[1] - span[0] + 1 if span else None


def _union_months(spans: list) -> int:
    """Months covered by at least one span: two club roles at the same time count once."""
    total, last = 0, None
    for a, b in sorted(spans):
        if last is not None and a <= last:
            a = last + 1
        if b >= a:
            total += b - a + 1
        last = b if last is None else max(last, b)
    return total


def add_durations(profile: CVProfile, as_of: Optional[date] = None) -> tuple:
    """Fill experience.months, and the months per kind (overlaps counted once)."""
    as_of = as_of or date.today()
    spans: dict[str, list] = {}
    exps = []
    for e in profile.experiences:
        span = _span(e.start, e.end, as_of)
        exps.append(e.model_copy(update={"months": span[1] - span[0] + 1 if span else None}))
        if span:
            spans.setdefault(e.kind, []).append(span)
    return profile.model_copy(update={"experiences": exps}), {k: _union_months(v) for k, v in spans.items()}


_YEAR = re.compile(r"(?<!\d)(19[89]\d|20[0-4]\d)(?!\d)")


_RANGE = re.compile(
    r"(19|20)\d{2}([-/]\d{1,2})?\s*[-–—]\s*(\w+\.?\s+)?((19|20)\d{2}|present|now|current|today|aujourd'hui|en cours|actuel)")


def date_ranges_in(text: str) -> int:
    """How many periods ("2019 – 2021", "May 2022 – Present") the CV contains: each is an item the profile should have."""
    return len(_RANGE.findall(plain(text)))


def dated_items(profile: CVProfile) -> int:
    return sum(1 for group in (profile.experiences, profile.projects, profile.education) for x in group if x.start)


_FUTURE = re.compile(r"expected|prevu|attendu|anticipated|en cours d'obtention")


def latest_date_in(text: str, today: Optional[date] = None) -> date:
    """For CVs with no upload date (the sample dataset): the latest year the CV mentions, capped at today.
    A CV saying "2021 - present" and mentioning nothing after 2022 was written around 2022."""
    today = today or date.today()
    lines = [l for l in text.splitlines() if not _FUTURE.search(plain(l))]  # "Expected 2025" is not when it was written
    years = [int(y) for l in lines for y in _YEAR.findall(l) if int(y) <= today.year]
    if not years or max(years) >= today.year:
        return today
    return date(max(years), 12, 1)
