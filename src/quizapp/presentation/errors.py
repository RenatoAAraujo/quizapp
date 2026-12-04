import logging
from collections.abc import Callable

from flask import Flask, Response, jsonify
from pydantic import ValidationError
from werkzeug.exceptions import HTTPException

from quizapp.application.errors import (
    ConflictError,
    ForbiddenError,
    InvalidCredentialsError,
    InvalidPageError,
    InvalidTokenError,
    NotFoundError,
)
from quizapp.domain.errors import AttemptAlreadyCompletedError, DomainError
from quizapp.presentation.ratelimit import RateLimitExceeded

logger = logging.getLogger(__name__)

_MAPPED_ERRORS: tuple[tuple[type[Exception], int, str], ...] = (
    (InvalidTokenError, 401, "unauthorized"),
    (InvalidCredentialsError, 401, "invalid_credentials"),
    (ForbiddenError, 403, "forbidden"),
    (NotFoundError, 404, "not_found"),
    (ConflictError, 409, "conflict"),
    (AttemptAlreadyCompletedError, 409, "conflict"),
    (InvalidPageError, 422, "invalid_input"),
    (DomainError, 422, "invalid_input"),
)


def _error(status: int, code: str, message: str) -> tuple[Response, int]:
    return jsonify({"error": {"code": code, "message": message}}), status


def register_error_handlers(app: Flask) -> None:
    for exc_type, status, code in _MAPPED_ERRORS:
        app.register_error_handler(exc_type, _mapped_handler(status, code))

    @app.errorhandler(ValidationError)
    def _validation(exc: ValidationError) -> tuple[Response, int]:
        # Input values are excluded so that passwords are never echoed back.
        details = exc.errors(include_input=False, include_url=False, include_context=False)
        return (
            jsonify(
                {
                    "error": {
                        "code": "invalid_input",
                        "message": "request validation failed",
                        "details": [{"loc": [str(part) for part in d["loc"]], "type": d["type"]} for d in details],
                    }
                }
            ),
            422,
        )

    @app.errorhandler(RateLimitExceeded)
    def _rate_limited(exc: RateLimitExceeded) -> tuple[Response, int]:
        response, status = _error(429, "rate_limited", "too many requests")
        response.headers["Retry-After"] = str(exc.retry_after)
        return response, status

    @app.errorhandler(HTTPException)
    def _http(exc: HTTPException) -> tuple[Response, int]:
        code = (exc.name or "http_error").lower().replace(" ", "_")
        return _error(exc.code or 500, code, exc.description or exc.name or "request failed")

    @app.errorhandler(Exception)
    def _unexpected(exc: Exception) -> tuple[Response, int]:
        logger.exception("Unhandled error")
        return _error(500, "internal_error", "internal server error")


def _mapped_handler(status: int, code: str) -> Callable[[Exception], tuple[Response, int]]:
    def handler(exc: Exception) -> tuple[Response, int]:
        return _error(status, code, str(exc) or code.replace("_", " "))

    return handler
