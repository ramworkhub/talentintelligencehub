from __future__ import annotations

from typing import Any

from sqlalchemy import func, select

from hiring.core.config import Settings
from hiring.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from hiring.core.security import Principal
from hiring.db import Database
from hiring.domain.enums import RequisitionStatus
from hiring.domain.models import Application, Approval, Candidate, Requisition, WorkflowRun
from hiring.orchestration.engine import Orchestrator
from hiring.services import audit
from hiring.services.serializers import (
    application_out,
    approval_out,
    requisition_out,
    run_out,
)

STAGES = [
    "sourced", "parsed", "matched", "screened", "shortlisted", "approved",
    "contacted", "responded", "interview", "offer", "hired",
]

_ALLOWED_FIELDS = {
    "title", "client", "description", "location", "work_mode", "employment_type",
    "min_experience", "max_experience", "positions", "notice_preference", "salary_min",
    "salary_max", "priority", "hiring_manager_id", "recruiter_id", "skills",
}


class RequisitionService:
    def __init__(self, db: Database, orchestrator: Orchestrator, settings: Settings) -> None:
        self._db = db
        self._orchestrator = orchestrator
        self._settings = settings

    def create(self, principal: Principal, data: dict[str, Any], *, ip: str | None = None) -> dict[str, Any]:
        principal.require("requisition:create")
        payload = {k: v for k, v in data.items() if k in _ALLOWED_FIELDS and v is not None}
        if not payload.get("title"):
            raise ValidationFailed("title is required")
        if float(payload.get("min_experience", 0)) > float(payload.get("max_experience", 0) or 0) > 0:
            raise ValidationFailed("min_experience cannot exceed max_experience")
        with self._db.session() as s:
            title = str(payload.pop("title")).strip()
            skills = payload.pop("skills", []) or []
            req = Requisition(
                org_id=principal.org_id,
                created_by=principal.user_id,
                title=title,
                skills=skills,
                **payload,
            )
            s.add(req)
            s.flush()
            audit.record(
                s, org_id=principal.org_id, action="requisition.created", entity_type="requisition",
                entity_id=req.id, actor_id=principal.user_id, after={"title": req.title}, ip=ip,
            )
            return requisition_out(req)

    def update(self, principal: Principal, req_id: str, data: dict[str, Any]) -> dict[str, Any]:
        principal.require("requisition:update")
        with self._db.session() as s:
            req = s.scalar(
                select(Requisition).where(Requisition.id == req_id, Requisition.org_id == principal.org_id)
            )
            if req is None:
                raise NotFound("requisition not found")
            if req.status not in (RequisitionStatus.DRAFT, RequisitionStatus.ON_HOLD):
                raise Conflict("only draft requisitions can be edited")
            before = {"title": req.title, "status": req.status}
            for key, value in data.items():
                if key in _ALLOWED_FIELDS and value is not None:
                    setattr(req, key, value)
            audit.record(
                s, org_id=principal.org_id, action="requisition.updated", entity_type="requisition",
                entity_id=req.id, actor_id=principal.user_id, before=before,
                after={"title": req.title, "status": req.status},
            )
            return requisition_out(req)

    def launch(self, principal: Principal, req_id: str, *, ip: str | None = None) -> dict[str, Any]:
        principal.require("requisition:launch")
        with self._db.session() as s:
            req = s.scalar(
                select(Requisition).where(Requisition.id == req_id, Requisition.org_id == principal.org_id)
            )
            if req is None:
                raise NotFound("requisition not found")
            if req.status != RequisitionStatus.DRAFT:
                raise Conflict(f"requisition is {req.status}; only drafts can be launched")
            if not req.description and not req.skills:
                raise ValidationFailed("add a job description or at least one skill before launching")

            run = self._orchestrator.start(
                org_id=principal.org_id,
                definition_key="requisition_pipeline",
                subject_type="requisition",
                subject_id=req.id,
                context={"requisition_id": req.id},
                budget={
                    "max_tokens": self._settings.llm.budget_tokens_per_run,
                    "max_cost_usd": self._settings.llm.budget_usd_per_run,
                    "max_wall_seconds": 7200,
                },
            )
            req.run_id = run.id
            req.status = RequisitionStatus.PENDING_APPROVAL
            req.launched_at = self._orchestrator.clock.now()
            audit.record(
                s, org_id=principal.org_id, action="requisition.launched", entity_type="requisition",
                entity_id=req.id, actor_id=principal.user_id, after={"run_id": run.id}, ip=ip,
            )
            run_id = run.id

        status = self._orchestrator.tick(run_id)
        with self._db.session() as s:
            run = s.get(WorkflowRun, run_id)
            req = s.get(Requisition, req_id)
            return {"run": run_out(run), "requisition": requisition_out(req), "status": status}

    def list(
        self,
        principal: Principal,
        *,
        status: str | None = None,
        q: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        principal.require("requisition:read")
        with self._db.session() as s:
            stmt = select(Requisition).where(Requisition.org_id == principal.org_id)
            if status:
                stmt = stmt.where(Requisition.status == status)
            if q:
                like = f"%{q.lower()}%"
                stmt = stmt.where(func.lower(Requisition.title).like(like))
            total = s.scalar(select(func.count()).select_from(stmt.subquery())) or 0
            rows = list(
                s.scalars(stmt.order_by(Requisition.created_at.desc()).limit(min(limit, 200)).offset(offset))
            )
            req_ids = [req.id for req in rows]
            app_rows = s.execute(
                select(Application.requisition_id, Application.stage, Application.shortlisted).where(
                    Application.requisition_id.in_(req_ids or [""])
                )
            ).all()
            aggregates: dict[str, dict[str, int]] = {}
            for req_id, stage, shortlisted in app_rows:
                bucket = aggregates.setdefault(
                    req_id,
                    {"sourced": 0, "shortlisted": 0, "interview": 0, "offer": 0, "approved": 0, "rejected": 0},
                )
                bucket["sourced"] += 1
                if shortlisted:
                    bucket["shortlisted"] += 1
                if stage == "interview":
                    bucket["interview"] += 1
                if stage == "offer":
                    bucket["offer"] += 1
                if stage == "approved":
                    bucket["approved"] += 1
                if stage == "rejected":
                    bucket["rejected"] += 1
            items = [
                {
                    **requisition_out(req),
                    **(aggregates.get(req.id) or {"sourced": 0, "shortlisted": 0, "interview": 0,
                                                  "offer": 0, "approved": 0, "rejected": 0}),
                }
                for req in rows
            ]
            return {"items": items, "total": int(total), "limit": limit, "offset": offset}

    def get(self, principal: Principal, req_id: str) -> dict[str, Any]:
        principal.require("requisition:read")
        with self._db.session() as s:
            req = s.scalar(
                select(Requisition).where(Requisition.id == req_id, Requisition.org_id == principal.org_id)
            )
            if req is None:
                raise NotFound("requisition not found")
            applications = list(
                s.scalars(
                    select(Application)
                    .where(Application.requisition_id == req.id)
                    .order_by(Application.match_score.desc().nulls_last(), Application.created_at)
                )
            )
            candidates = {
                candidate.id: candidate
                for candidate in s.scalars(
                    select(Candidate).where(Candidate.id.in_([a.candidate_id for a in applications] or [""]))
                )
            }
            run = s.get(WorkflowRun, req.run_id) if req.run_id else None
            approvals = (
                list(s.scalars(select(Approval).where(Approval.run_id == run.id)))
                if run is not None
                else []
            )
            children = (
                list(s.scalars(select(WorkflowRun).where(WorkflowRun.parent_run_id == run.id)))
                if run is not None
                else []
            )
            view = {
                "requisition": requisition_out(req),
                "run": run_out(run, include_context=True) if run else None,
                "approvals": [approval_out(a) for a in approvals],
                "applications": [
                    application_out(app, candidates.get(app.candidate_id)) for app in applications
                ],
                "children": [run_out(child) for child in children],
                "funnel": self._funnel(applications),
                "sourcing": self._sourcing_summary(s, req.id),
            }
            return view

    def close(self, principal: Principal, req_id: str, reason: str = "") -> dict[str, Any]:
        principal.require("requisition:update")
        with self._db.session() as s:
            req = s.scalar(
                select(Requisition).where(Requisition.id == req_id, Requisition.org_id == principal.org_id)
            )
            if req is None:
                raise NotFound("requisition not found")
            req.status = RequisitionStatus.CLOSED
            if req.run_id:
                try:
                    self._orchestrator.cancel(req.run_id, reason or "requisition closed", actor=principal.user_id)
                except Exception:  # noqa: BLE001 - run may already be terminal
                    pass
            audit.record(
                s, org_id=principal.org_id, action="requisition.closed", entity_type="requisition",
                entity_id=req.id, actor_id=principal.user_id, meta={"reason": reason},
            )
            return requisition_out(req)

    @staticmethod
    def _funnel(applications: list[Application]) -> dict[str, int]:
        counts: dict[str, int] = {stage: 0 for stage in STAGES}
        for application in applications:
            stage = "shortlisted" if application.shortlisted and application.stage == "approved" else application.stage
            if stage in counts:
                counts[stage] += 1
        counts["rejected"] = sum(1 for a in applications if a.stage == "rejected")
        return counts

    @staticmethod
    def _sourcing_summary(session: Any, req_id: str) -> dict[str, Any]:
        from hiring.domain.models import CandidateSource

        rows = session.execute(
            select(CandidateSource.channel, func.count())
            .join(Application, Application.candidate_id == CandidateSource.candidate_id)
            .where(Application.requisition_id == req_id)
            .group_by(CandidateSource.channel)
        ).all()
        return {channel: int(count) for channel, count in rows}
