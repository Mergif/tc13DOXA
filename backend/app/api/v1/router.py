from fastapi import APIRouter

from app.api.v1 import applications, auth, candidates, screening

api_router = APIRouter()
for module in (auth, candidates, applications, screening):
    api_router.include_router(module.router)
