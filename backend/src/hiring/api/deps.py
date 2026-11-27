from __future__ import annotations

import uuid

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from hiring.container import Container, get_container
from hiring.core.config import Settings, get_settings
from hiring.core.errors import Unauthorized
from hiring.core.logging import log_context
from hiring.core.security import Principal, decode_token
from hiring.db import Database

_bearer = HTTPBearer(auto_error=False)


def container_dep() -> Container:
    return get_container()


def db_dep(container: Container = Depends(container_dep)) -> Database:
    return container.db


def settings_dep() -> Settings:
    return get_settings()


def principal_dep(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(settings_dep),
) -> Principal:
    if credentials is None:
        raise Unauthorized("missing bearer token")
    principal = decode_token(
        credentials.credentials, settings.security.jwt_secret, settings.security.jwt_algorithm
    )
    request.state.principal = principal
    return principal


def request_context(request: Request) -> str:
    trace_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    request.state.trace_id = trace_id
    with log_context(trace_id=trace_id):
        return trace_id
