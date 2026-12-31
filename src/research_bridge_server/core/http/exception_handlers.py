"""Turns every error into the same answer: `{detail, request_id}`. Routes never do this."""

import logging
from collections.abc import Mapping

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, OperationalError
from starlette.exceptions import HTTPException

from research_bridge_server.core.exceptions import (
    Forbidden,
    InputInvalid,
    NotFound,
    ProductError,
    RefusedByRule,
    TooManyAttempts,
    Unauthorized,
)
from research_bridge_server.core.log_config import current_request_id, describe_safely
from research_bridge_server.database.exceptions import DatabaseUnavailable

logger = logging.getLogger(__name__)

_STATUS = {
    Unauthorized: 401,
    Forbidden: 403,
    NotFound: 404,
    RefusedByRule: 409,
    InputInvalid: 422,
    TooManyAttempts: 429,
}


def error_answer(
    status: int, detail: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    """Build the one error answer of the product."""
    content = {"detail": detail, "request_id": current_request_id.get()}
    return JSONResponse(content, status, headers)


def add_error_answers(app: FastAPI) -> None:
    """Register an answer for each kind of error. RequestGate answers the unexpected ones."""

    @app.exception_handler(ProductError)
    async def refused(_: Request, error: ProductError) -> JSONResponse:
        status = next(code for kind, code in _STATUS.items() if isinstance(error, kind))
        return error_answer(status, str(error))

    @app.exception_handler(RequestValidationError)
    async def wrong_input(_: Request, error: RequestValidationError) -> JSONResponse:
        return error_answer(422, _describe_wrong_input(error))

    @app.exception_handler(DataError)
    async def unusable_value(_: Request, error: DataError) -> JSONResponse:
        logger.warning("the database refused a value: %s", describe_safely(error))
        return error_answer(422, "The request has a character or number that cannot be saved.")

    @app.exception_handler(DatabaseUnavailable)
    async def no_database(_: Request, error: DatabaseUnavailable) -> JSONResponse:
        logger.error("%s", error)
        return error_answer(503, str(error))

    @app.exception_handler(OperationalError)
    async def database_stopped(_: Request, error: OperationalError) -> JSONResponse:
        logger.error("the database stopped answering: %s", describe_safely(error))
        return error_answer(503, "The database stopped answering. Nothing was saved. Try again.")

    @app.exception_handler(HTTPException)
    async def framework_error(_: Request, error: HTTPException) -> JSONResponse:
        return error_answer(error.status_code, str(error.detail), error.headers)


def _describe_wrong_input(error: RequestValidationError) -> str:
    """Name each wrong field and why, but never repeat what the person sent."""
    problems = []
    for problem in error.errors():
        if problem["type"] == "extra_forbidden":
            # The name of an unknown field is itself something the person sent.
            problems.append("The request has a field that is not known here.")
            continue
        field = ".".join(str(part) for part in problem["loc"][1:])
        problems.append(f"{field}: {problem['msg']}." if field else f"{problem['msg']}.")
    return " ".join(problems)
