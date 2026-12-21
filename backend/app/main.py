import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.middleware.request_id import RequestIDMiddleware
from app.middleware.logging import LoggingMiddleware
from app.integrations.ai_client import AIServiceError
from app.middleware.error_handling import (
    ai_service_exception_handler,
    global_exception_handler,
    service_exception_handler,
)
from app.services.errors import ServiceError

from app.api.v1.router import api_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

# Tables are created and changed only by Alembic migrations (never create_all at startup).
app = FastAPI(
    title=settings.PROJECT_NAME,
    debug=settings.DEBUG,
)
app.include_router(api_router, prefix=settings.API_V1_PREFIX)


# Global error handling
app.add_exception_handler(Exception, global_exception_handler)
app.add_exception_handler(AIServiceError, ai_service_exception_handler)
app.add_exception_handler(ServiceError, service_exception_handler)


# CORS configuration
origins = [
    origin.strip()
    for origin in settings.FRONTEND_ORIGINS.split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Custom middleware
app.add_middleware(LoggingMiddleware)
app.add_middleware(RequestIDMiddleware)


@app.get("/")
def root():
    return {
        "message": "Welcome to Doxa API"
    }

@app.get("/test-error")
def test_error():
    raise RuntimeError("This is a test error")
@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }