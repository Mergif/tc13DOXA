"""Doxa AI service.   Run:  uvicorn app.main:app --reload --port 8001   then open http://localhost:8001/docs"""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api_common import warn_if_auth_open
from app.assistant.router import router as assistant_router
from app.cv.router import router as cv_router
from app.decision.router import router as decision_router
from app.llm import MODEL, llm_configured
from app.posting.router import router as posting_router
from app.request_assistant.router import router as request_assistant_router
from app.screening.router import router as screening_router
from app.search.router import router as search_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    warn_if_auth_open()
    yield


app = FastAPI(title="Doxa AI service", lifespan=lifespan)
app.include_router(request_assistant_router)
app.include_router(posting_router)
app.include_router(cv_router)
app.include_router(screening_router)
app.include_router(search_router)
app.include_router(assistant_router)
app.include_router(decision_router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": MODEL, "llm_configured": llm_configured()}
