from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from hiring.core.ids import new_id
from hiring.core.logging import trace_id_var
from hiring.domain.models import AuditLog


def _hash(payload: dict[str, Any] | None) -> str | None:
    if payload is None:
        return None
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def record(
    session: Session,
    *,
    org_id: str,
    action: str,
    entity_type: str = "",
    entity_id: str = "",
    actor_id: str | None = None,
    actor_type: str = "user",
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    meta: dict[str, Any] | None = None,
    ip: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        id=new_id("aud"),
        org_id=org_id,
        actor_id=actor_id,
        actor_type=actor_type,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before_hash=_hash(before),
        after_hash=_hash(after),
        meta=meta or {},
        ip=ip,
        trace_id=trace_id_var.get() or None,
    )
    session.add(entry)
    return entry
