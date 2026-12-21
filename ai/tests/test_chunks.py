"""Profile -> chunks (pure code): every item becomes one chunk that says what kind of evidence it is."""
from app.cv.chunks import profile_chunks
from app.cv.schema import add_durations
from datetime import date

from tests.test_cv import profile


def test_one_chunk_per_item_with_kind_and_duration():
    p, _ = add_durations(profile(), date(2022, 12, 1))
    chunks = {c.item_id: c for c in profile_chunks(p)}
    assert list(chunks) == ["h0", "e1", "e2", "d1", "t1", "s1", "s2", "l1"]

    job = chunks["e1"]
    assert (job.section, job.kind, job.months) == ("experiences", "job", 22)
    assert job.text.startswith("job: Analyste BI at Banque Populaire (22 months, 2021-03 to present).")
    assert "Tools: Power BI." in job.text and job.quote.startswith("Tableaux de bord Power BI")

    training = chunks["t1"]  # the 2-day Power BI course is clearly a training, not experience
    assert training.text == "training (course, 2 jours): Power BI" and training.months is None
    assert chunks["l1"].text == "language: English (fluent)"
    assert chunks["h0"].text == "profile: Analyste de données en banque. Fields: Data Analysis, data analysis, Banking."


def test_empty_profile_gives_no_chunks():
    from app.cv.schema import CVProfile
    assert profile_chunks(CVProfile()) == []
