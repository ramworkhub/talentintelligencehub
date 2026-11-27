from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from hiring.api.deps import container_dep, principal_dep
from hiring.container import Container
from hiring.core.security import Principal
from hiring.services.approvals import ApprovalService
from hiring.services.candidates import CandidateService
from hiring.services.delivery import ApplicationService, DeliveryService, SearchService
from hiring.services.offers import OfferService
from hiring.services.requisitions import RequisitionService

router = APIRouter()


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


class RequisitionCreate(BaseModel):
    title: str
    description: str = ""
    client: str = ""
    location: str = ""
    work_mode: str = "hybrid"
    employment_type: str = "full_time"
    min_experience: float = 0
    max_experience: float = 0
    positions: int = 1
    notice_preference: int = 60
    salary_min: int | None = None
    salary_max: int | None = None
    priority: str = "normal"
    hiring_manager_id: str | None = None
    recruiter_id: str | None = None
    skills: list[dict[str, Any]] = Field(default_factory=list)


class RequisitionUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    client: str | None = None
    location: str | None = None
    min_experience: float | None = None
    max_experience: float | None = None
    positions: int | None = None
    notice_preference: int | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    priority: str | None = None
    hiring_manager_id: str | None = None
    recruiter_id: str | None = None


@router.get("/requisitions", tags=["requisitions"])
def list_requisitions(
    status: str | None = None,
    q: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = RequisitionService(container.db, container.orchestrator, container.settings)
    return service.list(principal, status=status, q=q, limit=limit, offset=offset)


@router.post("/requisitions", status_code=201, tags=["requisitions"])
def create_requisition(
    payload: RequisitionCreate,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = RequisitionService(container.db, container.orchestrator, container.settings)
    return service.create(principal, payload.model_dump(exclude_none=True), ip=_ip(request))


@router.get("/requisitions/{requisition_id}", tags=["requisitions"])
def get_requisition(
    requisition_id: str,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = RequisitionService(container.db, container.orchestrator, container.settings)
    return service.get(principal, requisition_id)


@router.patch("/requisitions/{requisition_id}", tags=["requisitions"])
def update_requisition(
    requisition_id: str,
    payload: RequisitionUpdate,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = RequisitionService(container.db, container.orchestrator, container.settings)
    return service.update(principal, requisition_id, payload.model_dump(exclude_none=True))


@router.post("/requisitions/{requisition_id}/launch", tags=["requisitions"])
def launch_requisition(
    requisition_id: str,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = RequisitionService(container.db, container.orchestrator, container.settings)
    return service.launch(principal, requisition_id, ip=_ip(request))


@router.post("/requisitions/{requisition_id}/close", tags=["requisitions"])
def close_requisition(
    requisition_id: str,
    reason: str = "",
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = RequisitionService(container.db, container.orchestrator, container.settings)
    return service.close(principal, requisition_id, reason)


@router.get("/candidates", tags=["candidates"])
def list_candidates(
    q: str | None = None,
    requisition_id: str | None = None,
    stage: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = CandidateService(container.db, container.orchestrator)
    return service.list(
        principal, q=q, requisition_id=requisition_id, stage=stage, limit=limit, offset=offset
    )


@router.get("/candidates/{candidate_id}", tags=["candidates"])
def get_candidate(
    candidate_id: str,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = CandidateService(container.db, container.orchestrator)
    return service.get(principal, candidate_id, ip=_ip(request))


@router.get("/applications/{application_id}", tags=["applications"])
def get_application(
    application_id: str,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = CandidateService(container.db, container.orchestrator)
    return service.get_application(principal, application_id, ip=_ip(request))


class ReplyRequest(BaseModel):
    message: str = Field(min_length=3, max_length=4000)


@router.post("/applications/{application_id}/simulate-reply", tags=["simulation"])
def simulate_reply(
    application_id: str,
    payload: ReplyRequest,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = CandidateService(container.db, container.orchestrator)
    return service.simulate_reply(principal, application_id, payload.message, ip=_ip(request))


class FeedbackRequest(BaseModel):
    outcome: str = "proceed"
    scores: dict[str, int] = Field(default_factory=dict)
    notes: str = ""


@router.post("/applications/{application_id}/feedback", tags=["interviews"])
def record_feedback(
    application_id: str,
    payload: FeedbackRequest,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = CandidateService(container.db, container.orchestrator)
    return service.record_feedback(
        principal,
        application_id,
        outcome=payload.outcome,
        scores=payload.scores,
        notes=payload.notes,
        ip=_ip(request),
    )


class OfferRequest(BaseModel):
    ctc: int | None = None


@router.post("/applications/{application_id}/offer", tags=["offers"])
def start_offer(
    application_id: str,
    payload: OfferRequest,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = OfferService(container.db, container.orchestrator)
    return service.start(principal, application_id, ctc=payload.ctc, ip=_ip(request))


@router.get("/approvals", tags=["approvals"])
def list_approvals(
    status: str = "pending",
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = ApprovalService(container.db, container.orchestrator)
    return service.list(principal, status=status)


@router.get("/approvals/{approval_id}", tags=["approvals"])
def get_approval(
    approval_id: str,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = ApprovalService(container.db, container.orchestrator)
    return service.get(principal, approval_id)


class DecisionRequest(BaseModel):
    approved: bool
    note: str = ""
    decision: dict[str, Any] = Field(default_factory=dict)


@router.post("/approvals/{approval_id}/decide", tags=["approvals"])
def decide_approval(
    approval_id: str,
    payload: DecisionRequest,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = ApprovalService(container.db, container.orchestrator)
    return service.decide(
        principal,
        approval_id,
        approved=payload.approved,
        note=payload.note,
        decision=payload.decision,
        ip=_ip(request),
    )


@router.get("/interviews", tags=["interviews"])
def list_interviews(
    status: str | None = None,
    requisition_id: str | None = None,
    limit: int = Query(100, ge=1, le=300),
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return DeliveryService(container.db).interviews(
        principal, status=status, requisition_id=requisition_id, limit=limit
    )


@router.get("/offers", tags=["offers"])
def list_offers(
    status: str | None = None,
    limit: int = Query(100, ge=1, le=300),
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return DeliveryService(container.db).offers(principal, status=status, limit=limit)


@router.get("/communications", tags=["communications"])
def list_communications(
    direction: str | None = None,
    channel: str | None = None,
    limit: int = Query(150, ge=1, le=400),
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return DeliveryService(container.db).communications(
        principal, direction=direction, channel=channel, limit=limit
    )


@router.get("/conversations", tags=["communications"])
def list_conversations(
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return DeliveryService(container.db).active_conversations(principal)


@router.get("/search", tags=["search"])
def global_search(
    q: str = Query("", min_length=0, max_length=120),
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    return SearchService(container.db).search(principal, q)


class StageRequest(BaseModel):
    stage: str
    reason: str = ""


@router.patch("/applications/{application_id}/stage", tags=["applications"])
def set_application_stage(
    application_id: str,
    payload: StageRequest,
    request: Request,
    container: Container = Depends(container_dep),
    principal: Principal = Depends(principal_dep),
) -> dict[str, Any]:
    service = ApplicationService(container.db, container.orchestrator)
    return service.set_stage(
        principal, application_id, stage=payload.stage, reason=payload.reason, ip=_ip(request)
    )
