"""HTTP client for the external AI service (steps 3-4).

The AI service writes posting drafts and channel recommendations. This module
only sends requests to it, checks what comes back, and turns every failure
into one ``AIServiceError`` with the HTTP status our API should return:

    AI service says / what happens        -> our API answers
    -----------------------------------------------------------------------
    401 (our X-AI-Key is wrong/missing)   -> 502  (configuration problem on our side)
    422 (it refused our request body)     -> 502
    502 (LLM provider / unusable output)  -> 502
    503 (AI service has no LLM key)       -> 503
    any other non-2xx                     -> 502
    cannot connect                        -> 503
    no answer within AI_SERVICE_TIMEOUT   -> 504
    answer that is not the expected shape -> 502

Nothing is ever invented locally: on error the caller saves nothing.
"""

import logging
from datetime import datetime
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.core.config import settings
from app.integrations.ai_schemas import (
    AssessorProfile,
    AssessorProfileIn,
    SuggestRequest,
    SuggestResponse,
    UnavailabilityResult,
    CatalogChannel,
    ChannelsRequest,
    ChannelsResponse,
    CompletenessRequest,
    CompletenessResponse,
    DraftRequest,
    DraftResponse,
    JobRequest,
    PostingContent,
    ScreenRequest,
    ScreenResponse,
    SearchRequest,
    SearchResponse,
    Terms,
    TurnRequest,
    TurnResponse,
    CVProfileResponse,
)

logger = logging.getLogger("doxa.ai")

T = TypeVar("T")


class _UnavailabilityCheck(BaseModel):
    assessor_ids: list[str]
    starts_at: datetime
    ends_at: datetime


class _ProfileWrite(AssessorProfileIn):
    updated_by: str = ""


class AIServiceError(Exception):
    """The AI service could not give a usable answer. ``status_code`` is what our API returns."""

    def __init__(self, status_code: int, detail: str, upstream_status: int | None = None) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.upstream_status = upstream_status


def _upstream_detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    if detail is None:
        return response.text[:300] or response.reason_phrase
    return detail if isinstance(detail, str) else str(detail)[:500]


class AIClient:
    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        timeout: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key or None
        self.timeout = httpx.Timeout(timeout, connect=10.0)
        self.transport = transport  # tests pass an httpx.MockTransport

    # ------------------------------------------------------------------ public API
    def draft_posting(
        self,
        request: JobRequest,
        terms: Terms,
        previous_draft: PostingContent | None = None,
        instruction: str = "",
    ) -> DraftResponse:
        """POST /v1/posting/draft: first draft, or a revision of previous_draft following instruction."""
        body = DraftRequest(request=request, terms=terms, previous_draft=previous_draft, instruction=instruction)
        return self._call("POST", "/v1/posting/draft", DraftResponse, body)

    def check_completeness(self, posting: PostingContent, request: JobRequest) -> CompletenessResponse:
        """POST /v1/posting/completeness: what is still missing after a manual edit (no LLM, free)."""
        body = CompletenessRequest(posting=posting, request=request)
        return self._call("POST", "/v1/posting/completeness", CompletenessResponse, body)

    def plan_channels(
        self, posting: PostingContent, request: JobRequest, channels: list[str] | None = None
    ) -> ChannelsResponse:
        """POST /v1/posting/channels: rank catalog channels and caption the recommended (or forced) ones."""
        body = ChannelsRequest(posting=posting, request=request, channels=channels or [])
        return self._call("POST", "/v1/posting/channels", ChannelsResponse, body)

    def channel_catalog(self) -> list[CatalogChannel]:
        """GET /v1/posting/channels/catalog: the channels the AI can choose from (no LLM, free)."""
        return self._call("GET", "/v1/posting/channels/catalog", list[CatalogChannel])

    def assistant_turn(self, draft: dict, history: list, message: str) -> TurnResponse:
        """POST /v1/request-assistant/turn: one chat turn (stateless: we send the draft and history)."""
        body = TurnRequest(draft=draft, history=history, message=message)
        return self._call("POST", "/v1/request-assistant/turn", TurnResponse, body)

    def profile_cv(self, cv_id: str, pdf: bytes, as_of: str | None = None) -> CVProfileResponse:
        """POST /v1/cvs/profile: the AI service builds the CV profile and indexes it for screening/search."""
        data = {"cv_id": cv_id, **({"as_of": as_of} if as_of else {})}
        return self._call("POST", "/v1/cvs/profile", CVProfileResponse,
                          files={"file": ("cv.pdf", pdf, "application/pdf")}, data=data)

    def unindex_cv(self, cv_id: str) -> None:
        """DELETE /v1/cvs/{cv_id}: remove a CV from the AI index (idempotent)."""
        self._call("DELETE", f"/v1/cvs/{cv_id}", None)

    def screen(self, request: JobRequest, cv_ids: list[str], top_n: int = 30, language: str = "fr") -> ScreenResponse:
        """POST /v1/screening/run: rank the applicants' CVs; the LLM judges the top N with cited evidence."""
        body = ScreenRequest(request=request, cv_ids=cv_ids, top_n=top_n, language=language)
        return self._call("POST", "/v1/screening/run", ScreenResponse, body)

    def search(self, question: str, cv_ids: list[str], language: str | None = None) -> SearchResponse:
        """POST /v1/search: natural-language question over the given CVs only."""
        return self._call("POST", "/v1/search", SearchResponse, SearchRequest(question=question, cv_ids=cv_ids,
                                                                              language=language))

    def suggest_assessors(self, body: SuggestRequest) -> SuggestResponse:
        """POST /v1/assessors/suggest: ranked "panel + time slot" options (pure code + local embeddings, no LLM)."""
        return self._call("POST", "/v1/assessors/suggest", SuggestResponse, body)

    def unavailability_conflicts(self, assessor_ids: list[str], starts_at: datetime, ends_at: datetime
                                 ) -> UnavailabilityResult:
        """POST /v1/assessors/unavailability-check: declared unavailability overlapping a slot."""
        body = _UnavailabilityCheck(assessor_ids=assessor_ids, starts_at=starts_at, ends_at=ends_at)
        return self._call("POST", "/v1/assessors/unavailability-check", UnavailabilityResult, body)

    def get_assessor_profile(self, assessor_id: str) -> AssessorProfile | None:
        """GET /v1/assessors/{id}/profile; None when the assessor has no profile yet."""
        try:
            return self._call("GET", f"/v1/assessors/{assessor_id}/profile", AssessorProfile)
        except AIServiceError as exc:
            if exc.upstream_status == 404:
                return None
            raise

    def put_assessor_profile(self, assessor_id: str, profile: AssessorProfileIn, updated_by: str) -> AssessorProfile:
        """PUT /v1/assessors/{id}/profile: create or replace (skills are embedded by the AI service)."""
        body = _ProfileWrite(**profile.model_dump(), updated_by=updated_by)
        return self._call("PUT", f"/v1/assessors/{assessor_id}/profile", AssessorProfile, body)

    # ------------------------------------------------------------------ plumbing
    def _call(self, method: str, path: str, response_type: Any, body: BaseModel | None = None,
              *, files: dict | None = None, data: dict | None = None) -> Any:
        if not self.base_url:
            raise AIServiceError(503, "The AI service is not configured (AI_SERVICE_URL is empty)")
        headers = {"X-AI-Key": self.api_key} if self.api_key else {}
        payload = body.model_dump(mode="json") if body is not None else None
        try:
            with httpx.Client(base_url=self.base_url, timeout=self.timeout, transport=self.transport) as client:
                response = client.request(method, path, json=payload, headers=headers, files=files, data=data)
        except httpx.TimeoutException:
            logger.warning("AI service timeout on %s %s", method, path)
            raise AIServiceError(504, f"The AI service did not answer within {self.timeout.read:.0f} seconds") from None
        except httpx.TransportError as exc:
            logger.warning("AI service unreachable on %s %s: %s", method, path, exc)
            raise AIServiceError(503, f"The AI service is unreachable at {self.base_url}") from None

        if response.status_code >= 400:
            raise self._map_error(method, path, response)
        if response_type is None:
            return None
        try:
            return TypeAdapter(response_type).validate_json(response.content)
        except ValidationError as exc:
            logger.error("AI service returned an invalid %s %s response: %s", method, path, exc.errors()[:3])
            raise AIServiceError(
                502, "The AI service returned an invalid response; nothing was saved",
                upstream_status=response.status_code,
            ) from None

    @staticmethod
    def _map_error(method: str, path: str, response: httpx.Response) -> AIServiceError:
        status, detail = response.status_code, _upstream_detail(response)
        logger.warning("AI service error %s on %s %s: %s", status, method, path, detail)
        if status == 401:
            return AIServiceError(502, "The AI service rejected our key (check AI_SERVICE_KEY)", status)
        if status == 422:
            return AIServiceError(502, f"The AI service refused the request: {detail}", status)
        if status == 503:
            return AIServiceError(503, f"The AI service is not available: {detail}", status)
        if status == 502:
            return AIServiceError(502, f"The AI provider failed: {detail}", status)
        return AIServiceError(502, f"The AI service failed (HTTP {status}): {detail}", status)


def get_ai_client() -> AIClient:
    """FastAPI dependency (tests override it with a fake client)."""
    return AIClient(settings.AI_SERVICE_URL, settings.AI_SERVICE_KEY, settings.AI_SERVICE_TIMEOUT)
