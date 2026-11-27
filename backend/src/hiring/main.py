from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from hiring.api.errors import install_error_handlers
from hiring.api.routes import core, hiring, ops
from hiring.container import get_container
from hiring.core.config import get_settings
from hiring.core.logging import configure_logging, get_logger, log_context
from hiring.seed import seed

logger = get_logger("hiring.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    container = get_container()
    if settings.app.env in ("dev", "test"):
        container.db.create_all()
    if settings.app.env == "dev":
        result = seed(container.db, settings)
        logger.info("seed: %s", result)
    container.scheduler.start()
    logger.info("api ready", extra={"extra_data": {"env": settings.app.env}})
    yield
    container.scheduler.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.app.env)
    app = FastAPI(
        title="Hiring Agents API",
        version="0.1.0",
        description="Agentic talent acquisition platform — simulated integrations, durable orchestration.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.app.cors_origins or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next: Any):
        trace_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        started = time.perf_counter()
        with log_context(trace_id=trace_id):
            response = await call_next(request)
        response.headers["x-trace-id"] = trace_id
        response.headers["x-response-time-ms"] = f"{(time.perf_counter() - started) * 1000:.1f}"
        return response

    install_error_handlers(app)
    prefix = settings.app.api_prefix
    app.include_router(core.router, prefix=prefix)
    app.include_router(hiring.router, prefix=prefix)
    app.include_router(ops.router, prefix=prefix)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok", "env": settings.app.env}

    @app.get("/readyz", include_in_schema=False)
    def readyz():
        container = get_container()
        try:
            container.db.ping()
        except Exception as exc:  # noqa: BLE001
            return JSONResponse(status_code=503, content={"status": "unavailable", "detail": str(exc)})
        return {"status": "ready"}

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> PlainTextResponse:
        container = get_container()
        with container.db.session() as s:
            from sqlalchemy import func, select

            from hiring.domain.models import Application, WorkflowRun

            runs = dict(
                s.execute(select(WorkflowRun.status, func.count()).group_by(WorkflowRun.status)).all()
            )
            apps = s.scalar(select(func.count()).select_from(Application)) or 0
        lines = [f"hiring_applications_total {int(apps)}"]
        for status_name, count in runs.items():
            lines.append(f'hiring_runs_total{{status="{status_name}"}} {int(count)}')
        return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    return app


app = create_app()
