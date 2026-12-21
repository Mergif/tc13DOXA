"""Candidate sign-up: POST /api/v1/auth/register."""

import pytest
from sqlmodel import select

from app.models.user import User, UserRole

URL = "/api/v1/auth/register"
BODY = {"email": "Sarah.New@Example.com", "password": "secret123", "first_name": "Sarah", "last_name": "New",
        "phone": "+213 555 12 34 56"}


def test_register_creates_a_candidate_and_logs_in(client, session):
    r = client.post(URL, json=BODY)
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["user"]["role"] == "candidate" and data["user"]["email"] == "sarah.new@example.com"
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.json()["id"] == data["user"]["id"]
    user = session.exec(select(User).where(User.email == "sarah.new@example.com")).one()
    assert user.role == UserRole.CANDIDATE and user.hashed_password != "secret123" and user.department is None


def test_login_after_register_is_case_insensitive(client):
    client.post(URL, json=BODY)
    r = client.post("/api/v1/auth/login", data={"username": "SARAH.NEW@example.com", "password": "secret123"})
    assert r.status_code == 200 and r.json()["access_token"]
    assert client.post("/api/v1/auth/login", data={"username": "sarah.new@example.com",
                                                   "password": "wrong123"}).status_code == 401


def test_next_steps_work_with_the_new_account(client):
    token = client.post(URL, json=BODY).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/v1/candidates/me", json={"location": "Algiers"}, headers=headers).status_code == 201
    assert client.get("/api/v1/postings", headers=headers).status_code == 403  # still a candidate, not staff


def test_duplicate_email_refused(client):
    assert client.post(URL, json=BODY).status_code == 201
    r = client.post(URL, json={**BODY, "email": "sarah.new@EXAMPLE.com"})
    assert r.status_code == 409


@pytest.mark.parametrize("change", [
    {"role": "hr_director"},                 # cannot choose a role
    {"department": "HR"},                    # no staff fields
    {"email": "not-an-email"},
    {"password": "short1"},                  # < 8 characters
    {"password": "onlyletters"},             # needs a digit
    {"password": "12345678"},                # needs a letter
    {"first_name": "  "},
    {"phone": "call me"},
])
def test_invalid_sign_ups_refused(client, change):
    assert client.post(URL, json={**BODY, **change}).status_code == 422
