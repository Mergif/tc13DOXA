from fastapi import APIRouter

from app.api.v1 import (
    applications,
    auth,
    candidates,
    evaluations,
    interviews,
    notifications,
    screening,
)

api_router = APIRouter()
for module in (
    auth,
    candidates,
    applications,
    screening,
    interviews,
    evaluations,
    notifications,
):
    api_router.include_router(module.router)
