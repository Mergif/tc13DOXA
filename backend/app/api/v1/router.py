from fastapi import APIRouter

from app.api.v1 import (
    ai,
    applications,
    auth,
    candidates,
    evaluations,
    interviews,
    jobs,
    notifications,
    postings,
    proposals,
    recruitment,
    screening,
)

api_router = APIRouter()
for module in (
    auth,
    recruitment,
    postings,
    candidates,
    applications,
    screening,
    interviews,
    proposals,
    evaluations,
    notifications,
    ai,
    jobs,
):
    api_router.include_router(module.router)
