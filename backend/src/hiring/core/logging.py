from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="")
_request_id_var: ContextVar[str] = ContextVar("request_id", default="")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
        }
        trace_id = trace_id_var.get()
        if trace_id:
            payload["trace_id"] = trace_id
        request_id = _request_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        for key in ("run_id", "node", "agent", "attempt", "outcome", "duration_ms", "org_id"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        if record.__dict__.get("extra_data"):
            payload["data"] = record.__dict__["extra_data"]  # type: ignore[attr-defined]
        return json.dumps(payload, default=str)


def configure_logging(env: str = "dev", level: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stdout)
    if env in ("dev", "test"):
        handler.setFormatter(logging.Formatter("%(levelname)-7s %(name)-28s %(message)s"))
    else:
        handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for noisy in ("uvicorn.access", "sqlalchemy.engine.Engine", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


class log_context:
    """Binds trace metadata for the duration of a block (request or workflow step)."""

    def __init__(self, **kwargs: str) -> None:
        self._values = kwargs
        self._tokens: list[tuple[ContextVar[str], Any]] = []

    def __enter__(self) -> log_context:
        for key, var in (("trace_id", trace_id_var), ("request_id", _request_id_var)):
            if key in self._values:
                self._tokens.append((var, var.set(self._values[key])))
        return self

    def __exit__(self, *exc: object) -> None:
        for var, token in reversed(self._tokens):
            var.reset(token)
