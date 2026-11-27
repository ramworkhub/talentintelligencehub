from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from hiring.core.errors import DomainError
from hiring.core.logging import get_logger, trace_id_var

logger = get_logger("hiring.api")


def _problem(
    *, status: int, title: str, detail: str, code: str, instance: str, extra: dict[str, Any] | None = None
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": "about:blank",
        "title": title,
        "status": status,
        "code": code,
        "detail": detail,
        "instance": instance,
        "trace_id": trace_id_var.get() or None,
    }
    if extra:
        body.update(extra)
    return JSONResponse(status_code=status, content=body, media_type="application/problem+json")


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return _problem(
            status=exc.status,
            title=exc.code.replace("_", " ").title(),
            detail=exc.message,
            code=exc.code,
            instance=str(request.url.path),
            extra={"errors": exc.details} if exc.details else None,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return _problem(
            status=422,
            title="Validation failed",
            detail="Request body or query parameters are invalid",
            code="validation_failed",
            instance=str(request.url.path),
            extra={"errors": exc.errors()[:10]},
        )

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, exc: IntegrityError) -> JSONResponse:
        logger.warning("integrity error: %s", exc.orig)
        return _problem(
            status=409,
            title="Conflict",
            detail="The operation conflicts with existing data",
            code="conflict",
            instance=str(request.url.path),
        )

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled error on %s", request.url.path)
        return _problem(
            status=500,
            title="Internal error",
            detail="An unexpected error occurred; the incident has been logged with a trace id.",
            code="internal_error",
            instance=str(request.url.path),
        )
