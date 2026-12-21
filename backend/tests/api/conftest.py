"""Shared fixtures for API tests: HTTP client on the test transaction, fake AI service, logins."""

import copy
import uuid

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from sqlmodel import Session, func, select

from app.core.security import create_access_token
from app.database.session import get_session
from app.integrations.ai_client import AIServiceError, get_ai_client
from app.integrations.ai_schemas import CatalogChannel, ChannelsResponse, CompletenessResponse, DraftResponse
from app.main import app
from app.models import JobPostingVersion
from app.models.user import UserRole
from tests.integrations.test_ai_client import CHANNELS_OK, DRAFT_OK, JOB_REQUEST

JOB_REQUEST_JSON = JOB_REQUEST.model_dump(mode="json")
TERMS = {"contract_type": "CDI", "salary_range": "80k", "work_mode": "hybride", "start_date": "2027-02-01"}


class FakeAI:
    """Stands in for AIClient. Records calls; answers with DRAFT_OK unless told otherwise."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.draft = copy.deepcopy(DRAFT_OK)
        self.completeness = {"missing": [], "ready": True}
        self.channels = copy.deepcopy(CHANNELS_OK)
        self.catalog = [{"id": "linkedin", "name": "LinkedIn", "type": "professional_network",
                         "best_for": "...", "caption_style": "...", "max_chars": 1300}]
        self.error: AIServiceError | None = None
        self.during_call = None  # hook run while the "AI" is working

    def _answer(self, name, kwargs, model, body):
        self.calls.append((name, kwargs))
        if self.during_call:
            self.during_call()
        if self.error:
            raise self.error
        return model.validate_python(body) if isinstance(model, TypeAdapter) else model.model_validate(body)

    def draft_posting(self, request, terms, previous_draft=None, instruction=""):
        return self._answer("draft", dict(request=request, terms=terms, previous_draft=previous_draft,
                                          instruction=instruction), DraftResponse, self.draft)

    def check_completeness(self, posting, request):
        return self._answer("completeness", dict(posting=posting, request=request), CompletenessResponse,
                            self.completeness)

    def plan_channels(self, posting, request, channels=None):
        return self._answer("channels", dict(posting=posting, request=request, channels=channels or []),
                            ChannelsResponse, self.channels)

    def channel_catalog(self):
        return self._answer("catalog", {}, TypeAdapter(list[CatalogChannel]), self.catalog)


@pytest.fixture()
def ai():
    return FakeAI()


@pytest.fixture()
def client(session, ai):
    def test_session():
        with Session(bind=session.bind, join_transaction_mode="create_savepoint") as s:
            yield s

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[get_ai_client] = lambda: ai
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def as_(make):
    """as_(role) -> (headers, user) for a new user with that role."""
    def login(role, user=None):
        user = user or make.user(role)
        return {"Authorization": f"Bearer {create_access_token(str(user.id))}"}, user
    return login


@pytest.fixture()
def recruiter(as_):
    return as_(UserRole.RECRUITER)[0]


@pytest.fixture()
def request_ready(make):
    """An approved recruitment request with a structured job_request."""
    return make.approved_request(job_request=JOB_REQUEST_JSON)


def new_posting(client, headers, request_id, **extra):
    r = client.post("/api/v1/postings", json={"recruitment_request_id": str(request_id), **extra}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def version_count(session, posting_id):
    return session.exec(select(func.count()).select_from(JobPostingVersion).where(
        JobPostingVersion.posting_id == uuid.UUID(str(posting_id)))).one()


