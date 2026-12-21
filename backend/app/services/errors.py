"""Errors raised by the service layer. ``app.main`` turns them into HTTP
responses ({"detail": ...}) so services stay independent of FastAPI."""


class ServiceError(Exception):
    status_code = 400

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFound(ServiceError):
    status_code = 404


class Forbidden(ServiceError):
    status_code = 403


class Conflict(ServiceError):
    """The action does not fit the current state (e.g. posting is with HR)."""

    status_code = 409


class Unprocessable(ServiceError):
    """The data needed for the action is missing or invalid."""

    status_code = 422
