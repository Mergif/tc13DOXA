"""Doxa AI service.   Run:  uvicorn app.main:app --reload --port 8001   then open http://localhost:8001/docs"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api_common import warn_if_auth_open
from app.assessor_match.router import router as assessor_router
from app.assistant.router import router as assistant_router
from app.cv.router import router as cv_router
from app.db import database_configured, init_db
from app.decision.router import router as decision_router
from app.llm import MODEL, llm_configured
from app.posting.router import router as posting_router
from app.request_assistant.router import router as request_assistant_router
from app.screening.router import router as screening_router
from app.search.router import router as search_router


logger = logging.getLogger(__name__)


def prepare_database() -> None:
    """Create the pgvector extension, the `ai` schema and its tables if missing (idempotent).
    A database problem is logged, not fatal: the endpoints that need it answer 503/500 on their own."""
    if not database_configured():
        logger.warning("DATABASE_URL is not set: CV profiles, screening and search are disabled.")
        return
    try:
        init_db()
    except Exception as e:  # unreachable host, missing rights...: keep the LLM-only features running
        logger.error("Could not prepare the `ai` schema: %s", e)


@asynccontextmanager
async def lifespan(_: FastAPI):
    warn_if_auth_open()
    prepare_database()
    yield


app = FastAPI(title="Doxa AI service", lifespan=lifespan)
app.include_router(request_assistant_router)
app.include_router(posting_router)
app.include_router(cv_router)
app.include_router(screening_router)
app.include_router(search_router)
app.include_router(assistant_router)
app.include_router(decision_router)
app.include_router(assessor_router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": MODEL, "llm_configured": llm_configured()}
