"""Shared fixtures for API tests: HTTP client on the test transaction, fake AI service, logins."""

import copy
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from sqlmodel import Session, func, select

from app.core.security import create_access_token
from app.database.session import get_session
from app.integrations.ai_client import AIServiceError, get_ai_client
from app.integrations.ai_schemas import (
    AssessorProfile, CatalogChannel, ChannelsResponse, CompletenessResponse, CVProfileResponse, DraftResponse,
    ScreenResponse, SearchResponse, SuggestResponse, TurnResponse, UnavailabilityResult,
)
from app.main import app
from app.services.ai_jobs import JobRunner, get_job_runner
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
        self.turn = None          # next assistant answer (dict); None = a valid "not ready yet" answer
        self.profile = {"language": "fr", "indexed_chunks": 9, "tokens": 3000}
        self.screening = {"candidates": [], "pool_size": 0, "judged": 0, "tokens": 0}  # cv ids filled by tests
        self.search_body = {"answer": "", "hits": [], "tokens": 0, "warnings": []}
        self.error: AIServiceError | None = None
        self.during_call = None  # hook run while the "AI" is working
        self.suggestion = None   # dict, or callable(SuggestRequest) -> dict; None = one option per assessor, days 2-4
        self.unavailable: list[dict] = []  # conflicts returned by the unavailability check
        self.unavailable_error: AIServiceError | None = None
        self.profiles: dict[str, dict] = {}

    def _answer(self, name, kwargs, model, body):
        self.calls.append((name, kwargs))
        if self.during_call:
            self.during_call()
        if self.error:
            raise self.error
        if model is None:
            return None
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

    def assistant_turn(self, draft, history, message):
        body = self.turn or {
            "draft": {**draft, "title": draft.get("title") or "Data analyst"}, "message": "Combien de postes ?",
            "quick_replies": ["1"], "missing": ["number of positions and where"], "ready": False, "tokens": 800,
            "history": [*[h.model_dump() if hasattr(h, "model_dump") else h for h in history],
                        {"who": "manager", "text": message}, {"who": "assistant", "text": "Combien de postes ?"}],
        }
        return self._answer("turn", dict(draft=draft, history=history, message=message), TurnResponse, body)

    def profile_cv(self, cv_id, pdf, as_of=None):
        return self._answer("profile", dict(cv_id=cv_id, pdf=pdf, as_of=as_of), CVProfileResponse,
                            {"cv_id": cv_id, **self.profile})

    def unindex_cv(self, cv_id):
        self._answer("unindex", dict(cv_id=cv_id), None, None)

    def screen(self, request, cv_ids, top_n=30, language="fr"):
        return self._answer("screen", dict(request=request, cv_ids=cv_ids, top_n=top_n, language=language),
                            ScreenResponse, self.screening)

    def search(self, question, cv_ids, language=None):
        return self._answer("search", dict(question=question, cv_ids=cv_ids, language=language),
                            SearchResponse, self.search_body)

    def channel_catalog(self):
        return self._answer("catalog", {}, TypeAdapter(list[CatalogChannel]), self.catalog)

    # ---- assessor suggestions (step 7)
    def suggest_assessors(self, body):
        if callable(self.suggestion):
            answer = self.suggestion(body)
        elif self.suggestion is not None:
            answer = self.suggestion
        else:
            base = (datetime.now(timezone.utc) + timedelta(days=2)).replace(hour=8, minute=0, second=0, microsecond=0)
            ids = body.fixed_panel or [a.id for a in body.assessors]
            panels = [ids] if body.fixed_panel else [[i] for i in ids]
            answer = {"options": [
                {"rank": n + 1, "evaluator_ids": panels[n % len(panels)], "evaluator_names": [],
                 "starts_at": (base + timedelta(days=n)).isoformat(),
                 "ends_at": (base + timedelta(days=n, minutes=45)).isoformat(),
                 "score": 0.9 - n / 10, "coverage": 1.0, "criteria": [], "reason": "Couvre SQL (60 %)"}
                for n in range(min(body.k, 3))], "ranking": [], "uncovered": [], "warnings": []}
        return self._answer("suggest", dict(body=body), SuggestResponse, answer)

    def unavailability_conflicts(self, assessor_ids, starts_at, ends_at):
        self.calls.append(("unavailability", dict(assessor_ids=assessor_ids, starts_at=starts_at, ends_at=ends_at)))
        if self.unavailable_error:
            raise self.unavailable_error
        return UnavailabilityResult.model_validate({"conflicts": [
            c for c in self.unavailable if c["assessor_id"] in assessor_ids
            and datetime.fromisoformat(c["start"]) < ends_at and starts_at < datetime.fromisoformat(c["end"])]})

    def get_assessor_profile(self, assessor_id):
        self.calls.append(("get_profile", dict(assessor_id=assessor_id)))
        profile = self.profiles.get(assessor_id)
        return AssessorProfile.model_validate(profile) if profile else None

    def put_assessor_profile(self, assessor_id, profile, updated_by):
        body = {"assessor_id": assessor_id, **profile.model_dump(mode="json"), "updated_by": updated_by}
        self.profiles[assessor_id] = body
        return self._answer("put_profile", dict(assessor_id=assessor_id, profile=profile), AssessorProfile, body)


@pytest.fixture()
def ai():
    return FakeAI()


@pytest.fixture()
def client(session, ai):
    def test_session():
        with Session(bind=session.bind, join_transaction_mode="create_savepoint") as s:
            try:
                yield s
            except Exception:
                s.rollback()
                raise
            # Background jobs run while this request session is still open, on the same test connection:
            # release (not roll back) its savepoint when it holds no pending change, or the job's work,
            # nested inside it, would be rolled back too. (In production each session has its own connection.)
            if s.in_transaction() and not (s.new or s.dirty or s.deleted):
                s.commit()

    app.dependency_overrides[get_session] = test_session
    app.dependency_overrides[get_ai_client] = lambda: ai
    # Background AI jobs: same test transaction, same fake AI (never the database of .env).
    app.dependency_overrides[get_job_runner] = lambda: JobRunner(
        lambda: Session(bind=session.bind, join_transaction_mode="create_savepoint"), ai)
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


