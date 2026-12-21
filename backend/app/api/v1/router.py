from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.postings import router as postings_router
from app.api.v1.recruitment import router as recruitment_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(recruitment_router)
api_router.include_router(postings_router)
