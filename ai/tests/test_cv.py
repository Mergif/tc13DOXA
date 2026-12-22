"""CV profiles: text cleaning, redaction, the quote guard, output repair, durations, and the chain with a fake LLM."""
import io
from datetime import date

from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.cv import router as cv_router
from app.cv import service
from app.cv.schema import (CVProfile, CVRecord, add_durations, guard_profile, latest_date_in, months_between,
                           quote_found)
from app.cv.service import build_record_from_text
from app.cv.text import clean_text, redact
from app.main import app

client = TestClient(app)

CV = """Amina Benali
Oran · Algérie
amina.benali@mail.dz | +213 555 12 34 56 | linkedin.com/in/amina
Profil
Analyste de données, 3 ans en banque. Amina Benali aime les chiffres.
Expériences professionnelles
Analyste BI - Banque Populaire 2021-03 – present
• Tableaux de bord Power BI pour la direction des risques
Stage data - Sonatrach 2020-06 – 2020-09
Formation
Master Data Science, USTHB 2019 – 2021
Formations complémentaires
• Power BI : formation de 2 jours
Compétences
Python, SQL, Power BI, C
Langues
Anglais : courant ; Arabe : maternelle"""


def profile(**overrides) -> CVProfile:
    data = {
        "headline": "Analyste de données en banque.",
        "domains": ["Data Analysis", "data analysis", "Banking"],
        "experiences": [
            {"title": "Analyste BI", "organization": "Banque Populaire", "kind": "job", "start": "2021-03", "end": "present",
             "summary": "Tableaux de bord.", "skills": ["Power BI"], "quote": "Tableaux de bord Power BI pour la direction des risques"},
            {"title": "Stage data", "organization": "Sonatrach", "kind": "internship", "start": "2020-06", "end": "2020-09",
             "summary": "Stage.", "quote": "Stage data - Sonatrach"},
        ],
        "education": [{"degree": "Master Data Science", "institution": "USTHB", "start": "2019", "end": "2021",
                       "quote": "Master Data Science, USTHB"}],
        "trainings": [{"name": "Power BI", "kind": "course", "duration": "2 jours", "quote": "Power BI : formation de 2 jours"}],
        "skills": [{"name": "Python", "category": "technical", "quote": "Python, SQL, Power BI"},
                   {"name": "C", "category": "technical", "quote": "C"}],
        "languages": [{"language": "English", "level": "fluent", "quote": "Anglais : courant"}],
    }
    data.update(overrides)
    return CVProfile.model_validate(data)


# ---------------- text ----------------

def test_clean_text_fixes_detached_accents_and_spaces():
    assert clean_text("Sup \u0301erieure   d’Informatique\n\n\n\nx") == "Supérieure d'Informatique\n\nx"


def test_redact_removes_header_contacts_and_name():
    r = redact(CV)
    assert r.name == "Amina Benali" and r.city == "Oran"
    assert "Amina" not in r.text and "@" not in r.text and "555" not in r.text and "linkedin" not in r.text
    assert "[candidate] aime les chiffres" in r.text
    assert "2021-03" in r.text and "2019 – 2021" in r.text  # dates are not phone numbers
    assert r.text.startswith("[email]") or r.text.startswith("Profil")


# ---------------- guard ----------------

def test_redact_keeps_target_role_and_finds_city():
    r = redact("Nour B\nComptable junior | Bab Ezzouar, Alger, Algérie\nProfil\nTexte")
    assert (r.name, r.city) == ("Nour B", "Alger") and r.text.startswith("Comptable junior\nProfil")
    assert redact("Ali D\nSkikda · Algérie\nProfil\nx").city == "Skikda"


def test_redact_keeps_a_cv_that_starts_with_its_content():
    text = ("Amine Khelifi - BI developer. 4 years in banking: data warehouse on SQL Server, ETL with\n"
            "SSIS, Power BI reports for risk and finance teams. Master in computer science (Oran 1).")
    r = redact(text)
    assert "SQL Server" in r.text and "Power BI" in r.text and "[candidate]" not in r.text


def test_training_duration_is_not_a_year():
    p = profile(trainings=[{"name": "Power BI", "kind": "course", "duration": "2021", "quote": "Power BI : formation de 2 jours"},
                           {"name": "Python", "kind": "course", "duration": "40h", "quote": "Python, SQL"}])
    kept, _ = guard_profile(p, redact(CV).text)
    assert [t.duration for t in kept.trainings] == ["", "40h"]


def test_quote_found_survives_pdf_glitches():
    text = "Ecole Nationale Sup erieure d'Informatique\nPython, C, Go"
    assert quote_found("École Nationale Supérieure", text)
    assert quote_found("C", text) and not quote_found("R", text)
    assert not quote_found("Kubernetes en production", text)


def test_guard_drops_invented_items():
    red = redact(CV).text
    p = profile(
        skills=[{"name": "Kubernetes", "category": "tool", "quote": "Kubernetes en production"},   # not in the CV
                {"name": "SQL", "category": "technical", "quote": "Analyste de données"}],        # wrong quote, but SQL is in the CV
        languages=[{"language": "French", "level": "native", "quote": "Analyste de données, 3 ans en banque."},  # deduced, never named
                   {"language": "Arabic", "level": "native", "quote": ""}],                                      # no quote, but named
    )
    kept, dropped = guard_profile(p, red)
    assert [s.name for s in kept.skills] == ["SQL"] and kept.skills[0].quote == "SQL"
    assert [l.language for l in kept.languages] == ["Arabic"]
    assert len(dropped) == 2 and any("Kubernetes" in d for d in dropped) and any("French" in d for d in dropped)


def test_model_output_is_repaired_not_rejected():
    p = CVProfile.model_validate({
        "education": '{"degree": ["Master", "Licence"], "institution": ["USTHB", "ESI"]}',  # JSON string, inside out
        "experiences": [{"role": "Dev", "kind": "CDI"}, {"title": "X", "kind": "something else"}],
        "trainings": [{"title": "Docker", "kind": "Training"}],
        "languages": [{"name": "Arabe", "level": "Maternelle"}],
    })
    assert [(e.degree, e.institution) for e in p.education] == [("Master", "USTHB"), ("Licence", "ESI")]
    assert [(e.title, e.kind) for e in p.experiences] == [("Dev", "job"), ("X", "other")]
    assert (p.trainings[0].name, p.trainings[0].kind) == ("Docker", "course")
    assert (p.languages[0].language, p.languages[0].level) == ("Arabe", "native")


def test_wrapped_and_grouped_lists_are_unwrapped():
    p = CVProfile.model_validate({
        "skills": {"category": "technical", "items": [{"name": "Python", "quote": "Python"}, {"name": "SQL", "quote": "SQL"}]},
        "languages": ["Arabe", "Anglais"],
        "domains": "data analysis",
    })
    assert [(s.name, s.category) for s in p.skills] == [("Python", "technical"), ("SQL", "technical")]
    assert [l.language for l in p.languages] == ["Arabe", "Anglais"] and p.domains == ["data analysis"]
    p = CVProfile.model_validate({"skills": {"technical": ["Python", "SQL"], "tool": ["Git"]}})
    assert [(s.name, s.category) for s in p.skills] == [("Python", "technical"), ("SQL", "technical"), ("Git", "tool")]


# ---------------- durations ----------------

def test_present_means_the_date_the_cv_was_received():
    assert months_between("2021-03", "present", date(2022, 12, 1)) == 22
    assert months_between("2020", "2021") == 24 and months_between("2021-05", "") == 1
    assert months_between("", "2021") is None and months_between("2023", "2021") is None


def test_overlapping_roles_count_once():
    p = profile(experiences=[
        {"title": "A", "kind": "club", "start": "2020-01", "end": "2020-12", "quote": "x"},
        {"title": "B", "kind": "club", "start": "2020-06", "end": "2021-05", "quote": "x"},
        {"title": "C", "kind": "job", "start": "2021-01", "end": "2021-02", "quote": "x"},
    ])
    exps, totals = add_durations(p, date(2026, 12, 1))
    assert [e.months for e in exps.experiences] == [12, 12, 2]
    assert totals == {"club": 17, "job": 2}


def test_latest_date_in_text():
    assert latest_date_in("2019 – 2021\nIntern 2022\nDegree, Expected 2025", date(2026, 12, 21)) == date(2022, 12, 1)
    assert latest_date_in("no dates", date(2026, 12, 21)) == date(2026, 12, 21)


# ---------------- chain ----------------

def test_build_record_with_fake_llm(fake_llm):
    fake = fake_llm(["bad output", profile()], target=service)
    rec = build_record_from_text("cv-1", CV, as_of=date(2022, 12, 1))
    assert fake.calls == 2  # retried once
    sent = fake.last_prompt.to_messages()[1].content
    assert "Amina" not in sent and "@" not in sent       # the LLM never sees the name or contacts
    assert rec.name == "Amina Benali" and rec.city == "Oran" and rec.language == "fr"
    assert rec.profile.domains == ["data analysis", "banking"]
    assert rec.experience_months == {"job": 22, "internship": 4}
    assert rec.profile.trainings[0].duration == "2 jours"  # the 2-day Power BI course stays a training, not experience
    assert rec.as_of == "2022-12-01" and rec.tokens == 100 and rec.dropped == []


# ---------------- HTTP ----------------

def _blank_pdf() -> bytes:
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


FAKE_DB = "postgresql+psycopg://user:pw@db.invalid/doxa"  # never connected to: storage is patched


def test_profile_endpoint_saves_the_record(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", FAKE_DB)
    rec = CVRecord(cv_id="cv-1", profile=profile())
    calls = {}

    def fake_build(cv_id, data, as_of):
        calls["as_of"] = as_of
        return rec

    def fake_index(record):
        calls["saved"] = record.cv_id
        return 7

    monkeypatch.setattr(cv_router, "build_record", fake_build)
    monkeypatch.setattr(cv_router.store, "index_record", fake_index)
    r = client.post("/v1/cvs/profile", data={"cv_id": "cv-1", "as_of": "2026-03-01"},
                    files={"file": ("cv.pdf", _blank_pdf(), "application/pdf")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["cv_id"] == "cv-1" and body["indexed_chunks"] == 7
    assert calls == {"as_of": date(2026, 3, 1), "saved": "cv-1"}


def test_profile_endpoint_without_database_spends_no_tokens(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    called = []
    monkeypatch.setattr(cv_router, "build_record", lambda *a: called.append(1))
    r = client.post("/v1/cvs/profile", data={"cv_id": "cv-1"}, files={"file": ("cv.pdf", _blank_pdf(), "application/pdf")})
    assert r.status_code == 503 and "DATABASE_URL" in r.json()["detail"]
    assert called == []


def test_profile_endpoint_rejects_bad_files(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", FAKE_DB)
    r = client.post("/v1/cvs/profile", data={"cv_id": "x"}, files={"file": ("cv.txt", b"hello", "text/plain")})
    assert r.status_code == 422
    r = client.post("/v1/cvs/profile", data={"cv_id": "x"}, files={"file": ("cv.pdf", _blank_pdf(), "application/pdf")})
    assert r.status_code == 422 and "no extractable text" in r.json()["detail"]
    r = client.post("/v1/cvs/profile", data={"cv_id": "x" * 65}, files={"file": ("cv.pdf", _blank_pdf(), "application/pdf")})
    assert r.status_code == 422  # longer than ai.cv_profile.cv_id


def test_profile_endpoint_rejects_oversized_pdf(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", FAKE_DB)
    big = b"%PDF" + b"0" * cv_router.MAX_BYTES
    r = client.post("/v1/cvs/profile", data={"cv_id": "x"}, files={"file": ("cv.pdf", big, "application/pdf")})
    assert r.status_code == 413


def test_delete_endpoint(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", FAKE_DB)
    deleted = []
    monkeypatch.setattr(cv_router.store, "unindex", lambda cv_id: deleted.append(cv_id) or False)
    assert client.delete("/v1/cvs/cv-1").status_code == 204
    assert client.delete("/v1/cvs/cv-1").status_code == 204  # idempotent
    assert deleted == ["cv-1", "cv-1"]
    monkeypatch.delenv("DATABASE_URL")
    assert client.delete("/v1/cvs/cv-1").status_code == 503


def test_incomplete_profile_is_asked_again(fake_llm):
    # the CV has 3 periods; the first answer only has 1 dated item -> second try, the more complete one is kept
    first = profile(experiences=[], education=[])
    fake = fake_llm([first, profile()], target=service)
    rec = build_record_from_text("cv-1", CV, as_of=date(2022, 12, 1))
    assert fake.calls == 2 and len(rec.profile.experiences) == 2 and rec.tokens == 200
    hint = fake.last_prompt.to_messages()[1].content
    assert "contains 3 dated periods" in hint and "gave nothing: education, experiences" in hint


def test_complete_profile_is_not_asked_again(fake_llm):
    fake = fake_llm([profile()], target=service)
    build_record_from_text("cv-1", CV)
    assert fake.calls == 1
