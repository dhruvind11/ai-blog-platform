"""Domain errors. Services raise these; main.py maps them to HTTP responses."""


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFound(AppError):
    status_code = 404
    code = "not_found"


class Conflict(AppError):
    status_code = 409
    code = "conflict"


class Forbidden(AppError):
    status_code = 403
    code = "forbidden"


class Unauthorized(AppError):
    status_code = 401
    code = "unauthorized"


class Unprocessable(AppError):
    status_code = 422
    code = "unprocessable"


class LLMUnavailable(AppError):
    """No configured provider could serve the request."""

    status_code = 503
    code = "llm_unavailable"


class UsageLimitReached(LLMUnavailable):
    status_code = 429
    code = "usage_limit_reached"
