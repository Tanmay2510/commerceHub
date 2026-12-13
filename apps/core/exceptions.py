from typing import Any


class DomainError(Exception):
    """Base class for business-rule failures raised by services.

    Subclasses set the three class attributes. The exception handler turns the error into a response.
    """

    code = "DOMAIN_ERROR"
    message = "The request could not be completed."
    http_status = 400

    def __init__(self, message: str | None = None, details: dict[str, Any] | None = None) -> None:
        self.message = message or self.message
        self.details = details or {}
        super().__init__(self.message)


class DatabaseUnavailable(DomainError):
    code = "DATABASE_UNAVAILABLE"
    message = "The database is not reachable."
    http_status = 503
