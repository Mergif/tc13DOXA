import logging
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request


logger = logging.getLogger("doxa")


class LoggingMiddleware(BaseHTTPMiddleware):

    async def dispatch(self, request: Request, call_next):

        start_time = time.perf_counter()

        response = await call_next(request)

        duration = time.perf_counter() - start_time

        request_id = getattr(request.state, "request_id", "unknown")

        logger.info(
            "Request ID: %s | Method: %s | Path: %s | Status: %s | Duration: %.4fs",
            request_id,
            request.method,
            request.url.path,
            response.status_code,
            duration,
        )

        return response