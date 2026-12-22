"""AI interview proposals (step 7): prepared at shortlist, re-checked when opened, confirmed through the
normal scheduling path; the extended slot check (buffer, daily cap, unavailability); evaluator profiles."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlmodel import select

from app.core.config import settings
from app.integrations.ai_client import AIServiceError
from app.models import Application, Evaluation, Interview, Notification, User
from app.models.enums import EvaluationRecommendation, EvaluationStatus, InterviewMode, InterviewType, NotificationType
from app.models.user import UserRole
from tests.api.test_applications_flow_api import RUBRIC, shortlisted, staff, uploads  # noqa: F401 (fixtures)
from tests.api.test_applications_flow_api import posting  # noqa: F401

API = "/api/v1"


def at(hours: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat()


@pytest.fixture()
def evaluators(as_):
    return [as_(UserRole.OPERATIONAL_EVALUATOR) for _ in range(2)]


@pytest.fixture()
def rubric(client, posting, staff):  # noqa: F811
    assert client.put(f"{API}/postings/{posting.id}/rubric", json=RUBRIC, headers=staff["manager"]).status_code == 200


def proposals_of(session, app_id):
    session.expire_all()
    return session.get(Application, uuid.UUID(app_id)).interview_proposals


def book(session, app_id, evaluator, start, minutes=45, by=None):
    """An existing interview of `evaluator`, written directly (no checks)."""
    iv = Interview(application_id=uuid.UUID(app_id), round_number=_next_round(session, app_id),
                   interview_type=InterviewType.INTERVIEW, interview_mode=InterviewMode.IN_PERSON, location="HQ",
                   scheduled_start=start, scheduled_end=start + timedelta(minutes=minutes), scheduled_by=by or evaluator.id)
    session.add(iv)
    session.flush()
    session.add(Evaluation(interview_id=iv.id, evaluator_id=evaluator.id, assigned_by=by or evaluator.id))
    session.flush()
    return iv


def _next_round(session, app_id):
    rounds = session.exec(select(Interview.round_number).where(Interview.application_id == uuid.UUID(app_id))).all()
    return max(rounds, default=0) + 1


# --------------------------------------------------------------------------- #
# Prepared at shortlist
# --------------------------------------------------------------------------- #
def test_shortlist_prepares_proposals_and_notifies_coordinators(client, as_, posting, staff, session, ai, evaluators,
                                                              rubric):
    _, _, app_id = shortlisted(client, as_, posting, staff)
    data = proposals_of(session, app_id)
    assert data["status"] == "ready" and len(data["options"]) == 3 and data["error"] is None

    (name, call), = [c for c in ai.calls if c[0] == "suggest"]
    body = call["body"]
    assert [(c.name, c.weight) for c in body.criteria] == [("SQL", 60), ("Communication", 40)]
    assert {a.id for a in body.assessors} >= {str(u.id) for _, u in evaluators}
    assert body.fixed_panel is None

    coordinator = session.exec(select(Notification).where(
        Notification.notification_type == NotificationType.AI_TASK_COMPLETED,
        Notification.application_id == uuid.UUID(app_id))).all()
    assert coordinator and "ready-to-confirm" in coordinator[0].message


def test_without_rubric_the_requirements_are_used_or_it_fails_softly(client, as_, posting, staff, session, ai,
                                                                    evaluators):
    _, _, app_id = shortlisted(client, as_, posting, staff)
    data = proposals_of(session, app_id)
    calls = [c for c in ai.calls if c[0] == "suggest"]
    if calls:  # the posting's request has a structured job_request: weighted by level
        assert all(c.weight in (3.0, 1.0, 0.5) for c in calls[0][1]["body"].criteria)
    else:
        assert data["status"] == "failed" and "rubric" in data["error"]


def test_ai_failure_is_stored_and_notified(client, as_, posting, staff, session, ai, evaluators, rubric):
    ai.error = AIServiceError(503, "AI down")
    _, _, app_id = shortlisted(client, as_, posting, staff)
    data = proposals_of(session, app_id)
    assert data["status"] == "failed" and data["error"] == "AI down"
    assert session.exec(select(Notification).where(Notification.notification_type == NotificationType.AI_TASK_FAILED,
                                                   Notification.application_id == uuid.UUID(app_id))).first()


def test_history_and_load_are_sent(client, as_, posting, staff, session, ai, evaluators, rubric):
    (_, ev), _ = evaluators
    _, _, first = shortlisted(client, as_, posting, staff)
    past = book(session, first, ev, datetime.now(timezone.utc) - timedelta(days=10))
    row = session.exec(select(Evaluation).where(Evaluation.interview_id == past.id)).one()
    row.status, row.submitted_at = EvaluationStatus.SUBMITTED, past.scheduled_end + timedelta(days=5)
    row.criteria_scores = [{"criterion": "SQL", "weight": 60, "score": 4}]
    row.overall_score, row.recommendation = 48, EvaluationRecommendation.HIRE
    book(session, first, ev, datetime.now(timezone.utc) + timedelta(days=1))
    session.flush()

    _, _, app_id = shortlisted(client, as_, posting, staff)
    body = [c for c in ai.calls if c[0] == "suggest"][-1][1]["body"]
    mine = next(a for a in body.assessors if a.id == str(ev.id))
    assert mine.upcoming_load == 1 and len(mine.busy) == 1
    assert mine.history[0].criteria == ["SQL"] and mine.history[0].late is True


# --------------------------------------------------------------------------- #
# Opened: re-checked, regenerated when stale
# --------------------------------------------------------------------------- #
def test_read_rechecks_and_regenerates_when_fewer_than_two_are_valid(client, as_, posting, staff, session, ai,
                                                                     evaluators, rubric):
    coord = staff["coordinator"]
    (_, ev0), (_, ev1) = evaluators
    ai.suggestion = {"options": [
        {"rank": 1, "evaluator_ids": [str(ev0.id)], "starts_at": at(50), "ends_at": at(50.75), "score": 0.9,
         "coverage": 1.0},
        {"rank": 2, "evaluator_ids": [str(ev1.id)], "starts_at": at(74), "ends_at": at(74.75), "score": 0.8,
         "coverage": 1.0}]}
    _, _, app_id = shortlisted(client, as_, posting, staff)
    r = client.get(f"{API}/applications/{app_id}/interview-proposals", headers=coord)
    assert r.status_code == 200 and r.json()["regenerated"] is False
    assert [o["valid"] for o in r.json()["options"]] == [True, True]

    # option 1's evaluator gets booked at that time by someone else -> 1 valid left -> regenerated
    first = r.json()["options"][0]
    _, _, other = shortlisted(client, as_, posting, staff)
    book(session, other, ev0, datetime.fromisoformat(first["starts_at"]))
    ai.suggestion = lambda body: {"options": [
        {"rank": 1, "evaluator_ids": [str(evaluators[1][1].id)], "starts_at": at(100), "ends_at": at(101),
         "score": 0.8, "coverage": 1.0},
        {"rank": 2, "evaluator_ids": [str(evaluators[1][1].id)], "starts_at": at(124), "ends_at": at(125),
         "score": 0.7, "coverage": 1.0}]}
    r = client.get(f"{API}/applications/{app_id}/interview-proposals", headers=coord)
    assert r.json()["regenerated"] is True and [o["valid"] for o in r.json()["options"]] == [True, True]


def test_read_keeps_old_options_with_a_reason_when_refresh_fails(client, as_, posting, staff, session, ai,
                                                                evaluators, rubric):
    _, _, app_id = shortlisted(client, as_, posting, staff)
    for option in proposals_of(session, app_id)["options"]:
        book(session, app_id, session.get(User, uuid.UUID(option["evaluator_ids"][0])),
             datetime.fromisoformat(option["starts_at"]))
    ai.error = AIServiceError(503, "AI down")
    r = client.get(f"{API}/applications/{app_id}/interview-proposals", headers=staff["coordinator"])
    assert r.status_code == 200 and not any(o["valid"] for o in r.json()["options"])
    assert "AI down" in r.json()["error"]
    assert all(o["problems"] for o in r.json()["options"])


def test_only_schedulers_read_proposals(client, as_, posting, staff, evaluators, rubric):
    _, _, app_id = shortlisted(client, as_, posting, staff)
    assert client.get(f"{API}/applications/{app_id}/interview-proposals",
                      headers=evaluators[0][0]).status_code == 403


# --------------------------------------------------------------------------- #
# Confirmed
# --------------------------------------------------------------------------- #
def test_confirm_creates_the_interview_and_uses_the_proposals(client, as_, posting, staff, session, ai, evaluators,
                                                            rubric):
    coord = staff["coordinator"]
    cand, _, app_id = shortlisted(client, as_, posting, staff)
    option = proposals_of(session, app_id)["options"][1]
    r = client.post(f"{API}/applications/{app_id}/interview-proposals/2/confirm", headers=coord,
                    json={"interview_mode": "video", "meeting_link": "https://meet.example.com/x"})
    assert r.status_code == 200, r.text
    iv = r.json()
    assert iv["evaluator_ids"] == option["evaluator_ids"]
    assert datetime.fromisoformat(iv["scheduled_start"]) == datetime.fromisoformat(option["starts_at"])
    assert iv["skills_to_assess"] == ["SQL", "Communication"]
    data = proposals_of(session, app_id)
    assert data["status"] == "used" and data["used_rank"] == 2 and data["interview_id"] == iv["id"]
    assert client.get(f"{API}/applications/me/{app_id}", headers=cand).json()["status"] == "interview_scheduled"

    again = client.post(f"{API}/applications/{app_id}/interview-proposals/1/confirm", headers=coord,
                        json={"interview_mode": "video", "meeting_link": "https://meet.example.com/x"})
    assert again.status_code == 409


def test_confirm_a_slot_taken_meanwhile_is_refused(client, as_, posting, staff, session, ai, evaluators, rubric):
    """The race: the slot was free when proposed, another coordinator booked the evaluator before the confirm."""
    coord = staff["coordinator"]
    _, _, app_id = shortlisted(client, as_, posting, staff)
    option = proposals_of(session, app_id)["options"][0]
    _, _, other = shortlisted(client, as_, posting, staff)
    taken = {"application_id": other, "interview_mode": "in_person", "location": "HQ",
             "starts_at": option["starts_at"], "ends_at": option["ends_at"], "evaluator_ids": option["evaluator_ids"]}
    assert client.post(f"{API}/interviews", json=taken, headers=coord).status_code == 201
    r = client.post(f"{API}/applications/{app_id}/interview-proposals/1/confirm", headers=coord,
                    json={"interview_mode": "in_person", "location": "HQ"})
    assert r.status_code == 409 and "another interview" in r.json()["detail"]
    assert proposals_of(session, app_id)["status"] == "ready"  # nothing used, nothing booked
    assert not session.exec(select(Interview).where(Interview.application_id == uuid.UUID(app_id))).all()


def test_confirm_validates_how_the_interview_takes_place(client, as_, posting, staff, evaluators, rubric):
    _, _, app_id = shortlisted(client, as_, posting, staff)
    r = client.post(f"{API}/applications/{app_id}/interview-proposals/1/confirm", headers=staff["coordinator"],
                    json={"interview_mode": "video"})
    assert r.status_code == 422 and "meeting_link" in r.json()["detail"]
    assert client.post(f"{API}/applications/{app_id}/interview-proposals/9/confirm", headers=staff["coordinator"],
                       json={"interview_mode": "phone"}).status_code == 404


def test_reschedule_request_proposes_new_slots_for_the_same_panel(client, as_, posting, staff, session, ai,
                                                                 evaluators, rubric):
    coord = staff["coordinator"]
    cand, _, app_id = shortlisted(client, as_, posting, staff)
    r = client.post(f"{API}/applications/{app_id}/interview-proposals/1/confirm", headers=coord,
                    json={"interview_mode": "phone"})
    iid, panel = r.json()["id"], r.json()["evaluator_ids"]
    assert client.post(f"{API}/interviews/{iid}/request-reschedule", json={"reason": "Exam"},
                       headers=cand).status_code == 200
    data = proposals_of(session, app_id)
    assert data["reschedule_of"] == iid and data["status"] == "ready"
    assert [c for c in ai.calls if c[0] == "suggest"][-1][1]["body"].fixed_panel == panel
    assert all(o["evaluator_ids"] == panel for o in data["options"])

    r = client.post(f"{API}/applications/{app_id}/interview-proposals/2/confirm", headers=coord,
                    json={"comment": "New date as requested"})
    assert r.status_code == 200, r.text
    assert r.json()["id"] == iid and r.json()["status"] == "scheduled"
    assert datetime.fromisoformat(r.json()["scheduled_start"]) == datetime.fromisoformat(data["options"][1]["starts_at"])


def test_cancelling_the_last_interview_prepares_new_proposals(client, as_, posting, staff, session, ai, evaluators,
                                                             rubric):
    coord = staff["coordinator"]
    _, _, app_id = shortlisted(client, as_, posting, staff)
    iid = client.post(f"{API}/applications/{app_id}/interview-proposals/1/confirm", headers=coord,
                      json={"interview_mode": "phone"}).json()["id"]
    n = len([c for c in ai.calls if c[0] == "suggest"])
    assert client.post(f"{API}/interviews/{iid}/cancel", json={"reason": "Evaluator sick"},
                       headers=coord).status_code == 200
    assert len([c for c in ai.calls if c[0] == "suggest"]) == n + 1
    assert proposals_of(session, app_id)["status"] == "ready"


# --------------------------------------------------------------------------- #
# The extended slot check (every scheduling path)
# --------------------------------------------------------------------------- #
def test_buffer_between_two_interviews_of_an_evaluator(client, as_, posting, staff, session, evaluators):
    (_, ev), _ = evaluators
    _, _, a = shortlisted(client, as_, posting, staff)
    _, _, b = shortlisted(client, as_, posting, staff)
    start = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=3)
    book(session, a, ev, start)
    body = {"application_id": b, "interview_mode": "phone", "evaluator_ids": [str(ev.id)]}
    too_close = start + timedelta(minutes=45 + settings.INTERVIEW_BUFFER_MINUTES - 5)
    r = client.post(f"{API}/interviews", headers=staff["coordinator"],
                    json={**body, "starts_at": too_close.isoformat(), "ends_at": (too_close + timedelta(hours=1)).isoformat()})
    assert r.status_code == 409 and ev.full_name in r.json()["detail"]
    ok = start + timedelta(minutes=45 + settings.INTERVIEW_BUFFER_MINUTES)
    assert client.post(f"{API}/interviews", headers=staff["coordinator"],
                       json={**body, "starts_at": ok.isoformat(),
                             "ends_at": (ok + timedelta(hours=1)).isoformat()}).status_code == 201


def test_daily_cap_per_evaluator(client, as_, posting, staff, session, evaluators):
    (_, ev), _ = evaluators
    _, _, a = shortlisted(client, as_, posting, staff)
    _, _, b = shortlisted(client, as_, posting, staff)
    day = (datetime.now(timezone.utc) + timedelta(days=4)).replace(hour=8, minute=0, second=0, microsecond=0)
    for n in range(settings.INTERVIEW_MAX_PER_DAY):
        book(session, a, ev, day + timedelta(hours=n))
    start = day + timedelta(hours=settings.INTERVIEW_MAX_PER_DAY + 1)
    r = client.post(f"{API}/interviews", headers=staff["coordinator"], json={
        "application_id": b, "interview_mode": "phone", "evaluator_ids": [str(ev.id)],
        "starts_at": start.isoformat(), "ends_at": (start + timedelta(minutes=45)).isoformat()})
    assert r.status_code == 409 and "interviews that day" in r.json()["detail"]


def test_two_evaluators_one_unavailable(client, as_, posting, staff, ai, evaluators):
    (_, ev1), (_, ev2) = evaluators
    _, _, app_id = shortlisted(client, as_, posting, staff)
    ai.unavailable = [{"assessor_id": str(ev2.id), "start": at(0), "end": at(72), "reason": "congé"}]
    body = {"application_id": app_id, "interview_mode": "phone", "evaluator_ids": [str(ev1.id), str(ev2.id)],
            "starts_at": at(30), "ends_at": at(31)}
    r = client.post(f"{API}/interviews", json=body, headers=staff["coordinator"])
    assert r.status_code == 409 and f"{ev2.full_name} is unavailable then (congé)" in r.json()["detail"]
    assert client.post(f"{API}/interviews", json={**body, "starts_at": at(80), "ends_at": at(81)},
                       headers=staff["coordinator"]).status_code == 201


def test_unavailability_check_never_blocks_when_the_ai_is_down(client, as_, posting, staff, ai, evaluators):
    ai.unavailable_error = AIServiceError(503, "AI down")
    _, _, app_id = shortlisted(client, as_, posting, staff)
    r = client.post(f"{API}/interviews", headers=staff["coordinator"], json={
        "application_id": app_id, "interview_mode": "phone", "evaluator_ids": [str(evaluators[0][1].id)],
        "starts_at": at(30), "ends_at": at(31)})
    assert r.status_code == 201


# --------------------------------------------------------------------------- #
# Evaluator profiles
# --------------------------------------------------------------------------- #
def test_profiles_self_or_scheduler(client, as_, staff, ai, evaluators):
    (me_h, me), (other_h, _) = evaluators
    profile = {"skills": ["SQL", "Négociation"], "languages": ["français"], "description": "Data team lead",
               "unavailable": [{"start": at(24), "end": at(48), "reason": "formation"}]}
    r = client.put(f"{API}/evaluators/{me.id}/profile", json=profile, headers=me_h)
    assert r.status_code == 200 and r.json()["skills"] == ["SQL", "Négociation"]
    assert r.json()["updated_by"] == str(me.id)
    assert client.put(f"{API}/evaluators/{me.id}/profile", json=profile, headers=other_h).status_code == 403
    assert client.get(f"{API}/evaluators/{me.id}/profile", headers=staff["coordinator"]).json()["description"] == \
        "Data team lead"
    assert client.get(f"{API}/evaluators/{staff_user_id(as_)}/profile",
                      headers=staff["coordinator"]).status_code == 404  # not an operational evaluator
    bad = {**profile, "unavailable": [{"start": at(48), "end": at(24)}]}
    assert client.put(f"{API}/evaluators/{me.id}/profile", json=bad, headers=me_h).status_code == 422


def test_empty_profile_when_none_yet(client, staff, evaluators):
    r = client.get(f"{API}/evaluators/{evaluators[0][1].id}/profile", headers=staff["coordinator"])
    assert r.status_code == 200 and r.json()["skills"] == []


def staff_user_id(as_):
    return as_(UserRole.RECRUITER)[1].id


def test_proposal_status_values_are_only_suggestions(session, client, as_, posting, staff, evaluators, rubric):
    """Shortlisting never books anything by itself."""
    _, _, app_id = shortlisted(client, as_, posting, staff)
    assert not session.exec(select(Interview).where(Interview.application_id == uuid.UUID(app_id))).all()
    assert session.get(Application, uuid.UUID(app_id)).status.value == "shortlisted"
