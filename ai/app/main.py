"""Doxa AI service.   Run:  uvicorn app.main:app --reload --port 8001   then open http://localhost:8001/docs"""
from fastapi import FastAPI

from app.llm import MODEL, llm_configured
from app.posting.router import router as posting_router
from app.request_assistant.router import router as request_assistant_router

app = FastAPI(title="Doxa AI service")
app.include_router(request_assistant_router)
app.include_router(posting_router)
# Later: app.include_router(rag_router), app.include_router(assistant_router), ...


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": MODEL, "llm_configured": llm_configured()}
