from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select

from hiring.agents import registered_agents
from hiring.api.deps import container_dep, principal_dep
from hiring.container import Container
from hiring.core.errors import Forbidden, NotFound
from hiring.core.security import Principal
from hiring.domain.models import AuditLog, TenantFlag, User
from hiring.services import audit
from hiring.services.auth import AuthService

router = APIRouter()


class LoginRequest(BaseModel):
    email: str
    password: str
    org_slug: str | None = None


@router.post("/auth/login", tags=["auth"])
def login(
    payload: LoginRequest,
    request: Request,
    container: Container = Depends(container_dep),
) -> dict[str, Any]:
    service = AuthService(container.db, container.settings)
    principal, token, name = service.login(
        email=payload.email, password=payload.password, org_slug=payload.org_slug
    )
    return {
        "token": token,
        "user": {
            "id": principal.user_id,
            "org_id": principal.org_id,
            "email": principal.email,
            "name": name,
            "roles": list(principal.roles),
            "permissions": sorted(principal.permissions()),
        },
    }


@router.get("/auth/me", tags=["auth"])
def me(principal: Principal = Depends(principal_dep)) -> dict[str, Any]:
    return {
        "id": principal.user_id,
        "org_id": principal.org_id,
        "email": principal.email,
        "name": principal.name,
        "roles": list(principal.roles),
        "permissions": sorted(principal.permissions()),
    }


@router.get("/meta", tags=["meta"])
def meta(
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    workflows = [
        {
            "key": definition.key,
            "version": definition.version,
            "description": definition.description,
            "start": definition.start,
            "nodes": [
                {
                    "name": name,
                    "type": node.type,
                    "agent": node.agent,
                    "approval": node.approval.kind if node.approval else None,
                    "next": node.next,
                }
                for name, node in definition.nodes.items()
            ],
        }
        for definition in container.definitions.all()
    ]
    agents = []
    for key, cls in sorted(registered_agents().items()):
        try:
            policy = container.policies.policy(key)
        except Exception:  # noqa: BLE001
            continue
        agents.append(
            {
                "key": key,
                "label": policy.label or cls.label,
                "autonomy": str(policy.autonomy),
                "tools": policy.tools,
                "flag": policy.flag,
                "flag_enabled": container.flags.is_enabled(policy.flag) if policy.flag else True,
            }
        )
    return {
        "workflows": workflows,
        "agents": agents,
        "env": container.settings.app.env,
        "simulation": {
            "enabled": container.settings.simulation.enabled,
            "seed": container.settings.simulation.seed,
            "clock": container.settings.simulation.clock_mode,
        },
    }


@router.get("/admin/flags", tags=["admin"])
def list_flags(
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    principal.require("flag:read")
    with container.db.session() as s:
        overrides = {
            row.key: row.enabled
            for row in s.scalars(select(TenantFlag).where(TenantFlag.org_id == principal.org_id))
        }
    items = []
    for definition in container.flags.definitions():
        items.append(
            {
                "key": definition.key,
                "enabled": container.flags.is_enabled(definition.key, org_id=principal.org_id),
                "config_default": definition.enabled,
                "tenant_override": overrides.get(definition.key),
                "owner": definition.owner,
                "description": definition.description,
                "expires": definition.expires,
            }
        )
    return {"items": items}


class FlagUpdate(BaseModel):
    enabled: bool


@router.patch("/admin/flags/{key}", tags=["admin"])
def set_flag(
    key: str,
    payload: FlagUpdate,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    if "platform_admin" not in principal.roles:
        raise Forbidden("only platform_admin can override flags per tenant")
    known = {definition.key for definition in container.flags.definitions()}
    if key not in known:
        raise NotFound(f"unknown flag {key}")
    with container.db.session() as s:
        row = s.get(TenantFlag, (principal.org_id, key))
        before = row.enabled if row else None
        if row is None:
            row = TenantFlag(org_id=principal.org_id, key=key, enabled=payload.enabled,
                             updated_by=principal.user_id)
            s.add(row)
        else:
            row.enabled = payload.enabled
            row.updated_by = principal.user_id
        audit.record(
            s, org_id=principal.org_id, action="flag.updated", entity_type="flag", entity_id=key,
            actor_id=principal.user_id, before={"enabled": before},
            after={"enabled": payload.enabled}, ip=request.client.host if request.client else None,
        )
    return {"key": key, "enabled": payload.enabled}


@router.get("/admin/users", tags=["admin"])
def list_users(
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    principal.require("flag:read")
    with container.db.session() as s:
        users = list(s.scalars(select(User).where(User.org_id == principal.org_id)))
        return {
            "items": [
                {
                    "id": user.id,
                    "email": user.email,
                    "name": user.full_name,
                    "roles": user.roles,
                    "is_active": user.is_active,
                    "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
                }
                for user in users
            ]
        }


@router.get("/admin/audit", tags=["admin"])
def list_audit(
    limit: int = 100,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    principal.require("audit:read")
    with container.db.session() as s:
        rows = list(
            s.scalars(
                select(AuditLog)
                .where(AuditLog.org_id == principal.org_id)
                .order_by(AuditLog.created_at.desc())
                .limit(min(limit, 500))
            )
        )
        return {
            "items": [
                {
                    "id": row.id,
                    "action": row.action,
                    "entity_type": row.entity_type,
                    "entity_id": row.entity_id,
                    "actor_id": row.actor_id,
                    "actor_type": row.actor_type,
                    "before_hash": row.before_hash,
                    "after_hash": row.after_hash,
                    "meta": row.meta,
                    "trace_id": row.trace_id,
                    "created_at": row.created_at.isoformat(),
                }
                for row in rows
            ]
        }
