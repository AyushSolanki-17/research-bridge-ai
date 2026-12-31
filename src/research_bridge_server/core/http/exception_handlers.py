"""Turns every error into the same kind of answer (RFC 9457). Routes never do this."""

import logging
from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import TypedDict

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, OperationalError
from starlette.exceptions import HTTPException

from research_bridge_server.core.exceptions import (
    AppError,
    AuthenticationError,
    ConflictError,
    ExternalServiceError,
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
)
from research_bridge_server.core.log_config import current_request_id, describe_safely
from research_bridge_server.database.exceptions import DatabaseUnavailable

logger = logging.getLogger(__name__)

PROBLEM_JSON = "application/problem+json"

_STATUS: tuple[tuple[type[AppError], int], ...] = (
    (AuthenticationError, 401),
    (PermissionDeniedError, 403),
    (NotFoundError, 404),
    (ConflictError, 409),
    (InvalidInputError, 422),
    (RateLimitError, 429),
    (ExternalServiceError, 502),
)


class FieldProblem(TypedDict):
    """One wrong field of the request, and why. Never what was sent."""

    field: str
    message: str


def error_answer(
    status: int,
    detail: str,
    *,
    code: str = "",
    errors: Sequence[FieldProblem] = (),
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Build the one error answer of the product, in the form of RFC 9457."""
    title = HTTPStatus(status).phrase
    content = {
        "type": "about:blank",
        "title": title,
        "status": status,
        "detail": detail,
        "code": code or title.lower().replace(" ", "_").replace("-", "_"),
        "request_id": current_request_id.get(),
    }
    if errors:
        content["errors"] = list(errors)
    return JSONResponse(content, status, headers, media_type=PROBLEM_JSON)


def answer_app_error(error: AppError) -> JSONResponse:
    """Build the answer for an error that the product raised on purpose."""
    status = next((code for kind, code in _STATUS if isinstance(error, kind)), 500)
    if isinstance(error, ExternalServiceError):
        status = error.status
    if status == HTTPStatus.TOO_MANY_REQUESTS:
        logger.warning("refused after too many attempts: %s", error.code)
    return error_answer(status, str(error), code=error.code)


def add_error_answers(app: FastAPI) -> None:
    """Register an answer for each kind of error. RequestGate answers the unexpected ones."""

    @app.exception_handler(AppError)
    async def refused(_: Request, error: AppError) -> JSONResponse:
        return answer_app_error(error)

    @app.exception_handler(RequestValidationError)
    async def wrong_input(_: Request, error: RequestValidationError) -> JSONResponse:
        errors = _find_wrong_fields(error)
        detail = " ".join(
            f"{item['field']}: {item['message']}" if item["field"] else item["message"]
            for item in errors
        )
        return error_answer(422, detail, code="invalid_input", errors=errors)

    @app.exception_handler(DataError)
    async def unusable_value(_: Request, error: DataError) -> JSONResponse:
        logger.warning("the database refused a value: %s", describe_safely(error))
        return error_answer(
            422, "The request has a character or number that cannot be saved.", code="invalid_input"
        )

    @app.exception_handler(DatabaseUnavailable)
    async def no_database(_: Request, error: DatabaseUnavailable) -> JSONResponse:
        logger.error("%s", error)
        return error_answer(503, str(error), code="database_unavailable")

    @app.exception_handler(OperationalError)
    async def database_stopped(_: Request, error: OperationalError) -> JSONResponse:
        logger.error("the database stopped answering: %s", describe_safely(error))
        return error_answer(
            503,
            "The database stopped answering. Nothing was saved. Try again.",
            code="database_unavailable",
        )

    @app.exception_handler(HTTPException)
    async def framework_error(_: Request, error: HTTPException) -> JSONResponse:
        return error_answer(error.status_code, str(error.detail), headers=error.headers)


def _find_wrong_fields(error: RequestValidationError) -> list[FieldProblem]:
    """Name each wrong field and why, but never repeat what the person sent."""
    problems: list[FieldProblem] = []
    for problem in error.errors():
        if problem["type"] == "extra_forbidden":
            # The name of an unknown field is itself something the person sent.
            message = "The request has a field that is not known here."
            problems.append({"field": "", "message": message})
            continue
        field = ".".join(str(part) for part in problem["loc"][1:])
        problems.append({"field": field, "message": f"{problem['msg']}."})
    return problems
