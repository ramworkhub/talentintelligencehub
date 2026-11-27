from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from hiring.api.deps import container_dep, principal_dep
from hiring.container import Container
from hiring.core.errors import Forbidden
from hiring.core.security import Principal
from hiring.services.connectors import ConnectorService
from hiring.services.workflows import AnalyticsService, WorkflowService
from hiring.simulation import run_scenario

router = APIRouter()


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


@router.get("/sourcing/connectors", tags=["sourcing"])
def list_connectors(
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return ConnectorService(container.db, container.settings).list(principal)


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
    return ConnectorService(container.db, container.settings).set_enabled(
        principal, key, payload.enabled, ip=request.client.host if request.client else None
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
