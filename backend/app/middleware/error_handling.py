import logging

from fastapi import Request
from fastapi.responses import JSONResponse


logger = logging.getLogger("doxa")


async def global_exception_handler(
    request: Request,
    exc: Exception
):
    request_id = getattr(request.state, "request_id", "unknown")

    logger.exception(
        "Unhandled exception | Request ID: %s | Path: %s",
        request_id,
        request.url.path,
    )

    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal Server Error",
            "message": "An unexpected error occurred.",
            "request_id": request_id,
        },
    )