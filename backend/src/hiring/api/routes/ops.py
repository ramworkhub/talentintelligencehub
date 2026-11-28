from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from hiring.api.deps import container_dep, principal_dep
from hiring.container import Container
from hiring.core.errors import Forbidden
from hiring.core.security import Principal
from hiring.services.connectors import ConnectorService
from hiring.services.workflows import AnalyticsService, WorkflowService
from hiring.simulation import run_scenario

router = APIRouter()


def _connectors(container: Container) -> ConnectorService:
    return ConnectorService(container.db, container.settings, container.integrations)


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None



@router.get("/workflows/runs", tags=["workflows"])
def list_runs(
    status: str | None = None,
    definition: str | None = None,
    subject_id: str | None = None,
    limit: int = Query(100, ge=1, le=300),
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = WorkflowService(container.db, container.orchestrator)
    return service.list(principal, status=status, definition=definition, subject_id=subject_id, limit=limit)


@router.get("/workflows/runs/{run_id}", tags=["workflows"])
def get_run(
    run_id: str,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = WorkflowService(container.db, container.orchestrator)
    return service.get(principal, run_id)


@router.post("/workflows/runs/{run_id}/retry", tags=["workflows"])
def retry_run(
    run_id: str,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = WorkflowService(container.db, container.orchestrator)
    return service.retry(principal, run_id, ip=request.client.host if request.client else None)


@router.post("/workflows/runs/{run_id}/resume-budget", tags=["workflows"])
def resume_budget(
    run_id: str,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = WorkflowService(container.db, container.orchestrator)
    return service.resume_budget(principal, run_id)


@router.get("/analytics/summary", tags=["analytics"])
def analytics_summary(
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return AnalyticsService(container.db).summary(principal)


@router.get("/sourcing/catalog", tags=["sourcing"])
def sourcing_catalog(
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return _connectors(container).catalog(principal)


class PoolImportRequest(BaseModel):
    rows: list[dict[str, Any]] = Field(default_factory=list)
    source: str | None = Field(None, max_length=80)


@router.get("/sourcing/pool", tags=["sourcing"])
def talent_pool(
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    from hiring.services.talent_pool import TalentPoolService

    return TalentPoolService(container.db, container.settings).summary(principal)


@router.post("/sourcing/pool/import", tags=["sourcing"])
def import_talent_pool(
    payload: PoolImportRequest,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    from hiring.services.talent_pool import TalentPoolService

    rows = payload.rows
    if payload.source:
        rows = [{**row, "source": row.get("source") or payload.source} for row in rows]
    return TalentPoolService(container.db, container.settings).import_rows(
        principal, rows, ip=_ip(request)
    )


@router.get("/sourcing/connectors", tags=["sourcing"])
def list_connectors(
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return _connectors(container).list(principal)


class ConnectorConfigureRequest(BaseModel):
    mode: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    partner_id: str | None = None
    region: str | None = None
    client_id: str | None = None
    client_secret: str | None = None
    refresh_token: str | None = None
    access_token: str | None = None
    api_version: str | None = None
    token_url: str | None = None
    search_path: str | None = None
    daily_quota: int | None = Field(None, ge=0, le=1_000_000)
    cost_per_profile: float | None = Field(None, ge=0, le=10_000)
    enabled: bool | None = None
    notes: str | None = Field(None, max_length=500)


@router.put("/sourcing/connectors/{key}", tags=["sourcing"])
def configure_connector(
    key: str,
    payload: ConnectorConfigureRequest,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return _connectors(container).configure(
        principal,
        key,
        mode=payload.mode,
        base_url=payload.base_url,
        api_key=payload.api_key,
        partner_id=payload.partner_id,
        region=payload.region,
        client_id=payload.client_id,
        client_secret=payload.client_secret,
        refresh_token=payload.refresh_token,
        access_token=payload.access_token,
        api_version=payload.api_version,
        token_url=payload.token_url,
        search_path=payload.search_path,
        daily_quota=payload.daily_quota,
        cost_per_profile=payload.cost_per_profile,
        enabled=payload.enabled,
        notes=payload.notes,
        ip=_ip(request),
    )


class ConnectorToggle(BaseModel):
    enabled: bool


@router.patch("/sourcing/connectors/{key}", tags=["sourcing"])
def toggle_connector(
    key: str,
    payload: ConnectorToggle,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return _connectors(container).set_enabled(principal, key, payload.enabled, ip=_ip(request))


@router.get("/sourcing/connectors/{key}/readiness", tags=["sourcing"])
def connector_readiness(
    key: str,
    mode: str | None = Query(None, description="Evaluate readiness for an unsaved mode"),
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return _connectors(container).readiness(principal, key, mode_override=mode)


@router.post("/sourcing/connectors/{key}/test", tags=["sourcing"])
def test_connector(
    key: str,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return _connectors(container).test(principal, key, ip=_ip(request))


class ConnectorSyncRequest(BaseModel):
    requisition_id: str | None = None


@router.post("/sourcing/connectors/{key}/sync", tags=["sourcing"])
def sync_connector(
    key: str,
    request: Request,
    payload: ConnectorSyncRequest | None = None,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return _connectors(container).sync(
        principal,
        key,
        requisition_id=payload.requisition_id if payload else None,
        ip=_ip(request),
    )


class ScenarioRequest(BaseModel):
    requisition_id: str = "req_java_bfsi"
    shortlist_size: int = 3


@router.post("/sim/run", tags=["simulation"])
def simulate(
    payload: ScenarioRequest,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    principal.require("sim:run")
    if container.settings.app.env == "prod":
        raise Forbidden("simulation endpoints are disabled in production")
    return run_scenario(
        container, org_id=principal.org_id, requisition_id=payload.requisition_id,
        shortlist_size=payload.shortlist_size,
    )


@router.get("/sim/status", tags=["simulation"])
def simulation_status(
    requisition_id: str = "req_java_bfsi",
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    from hiring.simulation import status

    return status(container, principal.org_id, requisition_id)
