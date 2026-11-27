from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select

from hiring.core.security import Principal
from hiring.db import Database
from hiring.domain.enums import TERMINAL_RUN_STATUSES
from hiring.domain.models import (
    Application,
    Approval,
    Candidate,
    Communication,
    Interview,
    Offer,
    Requisition,
    WorkflowRun,
)
from hiring.services.serializers import (
    communication_out,
    interview_out,
    offer_out,
)


def _candidate_brief(candidate: Candidate | None) -> dict[str, Any]:
    if candidate is None:
        return {}
    return {
        "id": candidate.id,
        "name": candidate.full_name,
        "title": candidate.current_title,
        "location": candidate.location,
        "experience": candidate.total_experience,
    }


class DeliveryService:
    """Interviews, offers and communications — the delivery side of the funnel."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def interviews(
        self,
        principal: Principal,
        *,
        status: str | None = None,
        requisition_id: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        principal.require("interview:read")
        with self._db.session() as s:
            stmt = (
                select(Interview, Application, Candidate, Requisition)
                .join(Application, Application.id == Interview.application_id)
                .join(Candidate, Candidate.id == Application.candidate_id)
                .join(Requisition, Requisition.id == Application.requisition_id)
                .where(Interview.org_id == principal.org_id)
            )
            if status:
                stmt = stmt.where(Interview.status == status)
            if requisition_id:
                stmt = stmt.where(Application.requisition_id == requisition_id)
            rows = s.execute(stmt.order_by(Interview.starts_at.desc()).limit(min(limit, 300))).all()
            items = []
            for interview, application, candidate, requisition in rows:
                items.append(
                    {
                        **interview_out(interview),
                        "application_id": application.id,
                        "application_stage": application.stage,
                        "candidate": _candidate_brief(candidate),
                        "requisition": {
                            "id": requisition.id,
                            "title": requisition.title,
                            "location": requisition.location,
                        },
                        "score": application.match_score,
                    }
                )
            upcoming = sum(
                1
                for item in items
                if item["status"] in ("scheduled", "proposed") and item["starts_at"]
            )
            return {"items": items, "total": len(items), "active": upcoming}

    def offers(self, principal: Principal, *, status: str | None = None, limit: int = 100) -> dict[str, Any]:
        principal.require("offer:read")
        with self._db.session() as s:
            stmt = (
                select(Offer, Application, Candidate, Requisition)
                .join(Application, Application.id == Offer.application_id)
                .join(Candidate, Candidate.id == Application.candidate_id)
                .join(Requisition, Requisition.id == Application.requisition_id)
                .where(Offer.org_id == principal.org_id)
            )
            if status:
                stmt = stmt.where(Offer.status == status)
            rows = s.execute(stmt.order_by(Offer.created_at.desc()).limit(min(limit, 300))).all()
            items = []
            for offer, application, candidate, requisition in rows:
                approval = s.scalar(
                    select(Approval)
                    .where(
                        Approval.entity_type == "application",
                        Approval.entity_id == application.id,
                        Approval.kind == "offer_approval",
                    )
                    .order_by(Approval.created_at.desc())
                )
                items.append(
                    {
                        **offer_out(offer),
                        "candidate": _candidate_brief(candidate),
                        "requisition": {"id": requisition.id, "title": requisition.title},
                        "application_stage": application.stage,
                        "approval": (
                            {"id": approval.id, "status": approval.status}
                            if approval is not None
                            else None
                        ),
                    }
                )
            pipeline_value = sum(item["ctc"] for item in items if item["status"] in ("released", "approved", "pending_approval"))
            return {"items": items, "total": len(items), "pipeline_value": pipeline_value}

    def communications(
        self,
        principal: Principal,
        *,
        direction: str | None = None,
        channel: str | None = None,
        limit: int = 150,
    ) -> dict[str, Any]:
        principal.require("candidate:read")
        with self._db.session() as s:
            stmt = (
                select(Communication, Application, Candidate, Requisition)
                .join(Application, Application.id == Communication.application_id)
                .join(Candidate, Candidate.id == Application.candidate_id)
                .join(Requisition, Requisition.id == Application.requisition_id)
                .where(Communication.org_id == principal.org_id)
            )
            if direction:
                stmt = stmt.where(Communication.direction == direction)
            if channel:
                stmt = stmt.where(Communication.channel == channel)
            rows = s.execute(
                stmt.order_by(Communication.created_at.desc()).limit(min(limit, 400))
            ).all()
            items = [
                {
                    **communication_out(communication),
                    "candidate": _candidate_brief(candidate),
                    "requisition": {"id": requisition.id, "title": requisition.title},
                    "application_stage": application.stage,
                }
                for communication, application, candidate, requisition in rows
            ]
            inbound = sum(1 for item in items if item["direction"] == "inbound")
            return {
                "items": items,
                "total": len(items),
                "inbound": inbound,
                "outbound": len(items) - inbound,
            }

    def active_conversations(self, principal: Principal) -> dict[str, Any]:
        """Applications currently waiting on a candidate reply."""
        principal.require("candidate:read")
        with self._db.session() as s:
            rows = s.execute(
                select(Application, Candidate, Requisition, WorkflowRun)
                .join(Candidate, Candidate.id == Application.candidate_id)
                .join(Requisition, Requisition.id == Application.requisition_id)
                .join(
                    WorkflowRun,
                    (WorkflowRun.subject_id == Application.id)
                    & (WorkflowRun.definition_key == "candidate_outreach"),
                )
                .where(
                    Application.org_id == principal.org_id,
                    WorkflowRun.status == "waiting_signal",
                )
                .order_by(WorkflowRun.next_run_at)
            ).all()
            items = [
                {
                    "application_id": application.id,
                    "stage": application.stage,
                    "candidate": _candidate_brief(candidate),
                    "requisition": {"id": requisition.id, "title": requisition.title},
                    "run_id": run.id,
                    "reply_deadline": run.next_run_at.isoformat() if run.next_run_at else None,
                }
                for application, candidate, requisition, run in rows
            ]
            return {"items": items, "total": len(items)}


class SearchService:
    def __init__(self, db: Database) -> None:
        self._db = db

    def search(self, principal: Principal, q: str, limit: int = 6) -> dict[str, Any]:
        term = q.strip()
        if len(term) < 2:
            return {"requisitions": [], "candidates": [], "runs": []}
        like = f"%{term.lower()}%"
        with self._db.session() as s:
            requisitions = list(
                s.scalars(
                    select(Requisition)
                    .where(
                        Requisition.org_id == principal.org_id,
                        or_(
                            func.lower(Requisition.title).like(like),
                            func.lower(Requisition.client).like(like),
                            func.lower(Requisition.location).like(like),
                        ),
                    )
                    .limit(limit)
                )
            )
            applications = s.execute(
                select(Application, Candidate)
                .join(Candidate, Candidate.id == Application.candidate_id)
                .where(
                    Application.org_id == principal.org_id,
                    or_(
                        func.lower(Candidate.full_name).like(like),
                        func.lower(Candidate.current_title).like(like),
                        func.lower(Candidate.location).like(like),
                    ),
                )
                .limit(limit)
            ).all()
            runs = list(
                s.scalars(
                    select(WorkflowRun)
                    .where(
                        WorkflowRun.org_id == principal.org_id,
                        or_(WorkflowRun.id.like(like), WorkflowRun.subject_id.like(like)),
                    )
                    .limit(limit)
                )
            )
            return {
                "requisitions": [
                    {"id": req.id, "title": req.title, "status": req.status, "client": req.client}
                    for req in requisitions
                ],
                "candidates": [
                    {
                        "candidate_id": candidate.id,
                        "application_id": application.id,
                        "name": candidate.full_name,
                        "title": candidate.current_title,
                        "stage": application.stage,
                        "score": application.match_score,
                    }
                    for application, candidate in applications
                ],
                "runs": [
                    {
                        "id": run.id,
                        "definition": run.definition_key,
                        "status": run.status,
                        "subject_id": run.subject_id,
                    }
                    for run in runs
                ],
            }


MANUAL_STAGE_TARGETS: dict[str, set[str]] = {
    "rejected": {"sourced", "parsed", "matched", "screened", "approved", "contacted", "responded", "interview"},
    "withdrawn": {"sourced", "parsed", "matched", "screened", "approved", "contacted", "responded", "interview", "offer"},
    "hired": {"offer"},
}


def cancel_active_runs(orchestrator: Any, db: Database, org_id: str, application_id: str) -> int:
    """Used when a human closes an application; the conversation must stop."""
    cancelled = 0
    with db.session() as s:
        runs = list(
            s.scalars(
                select(WorkflowRun).where(
                    WorkflowRun.org_id == org_id,
                    WorkflowRun.subject_type == "application",
                    WorkflowRun.subject_id == application_id,
                    WorkflowRun.status.notin_(list(TERMINAL_RUN_STATUSES)),
                )
            )
        )
        run_ids = [run.id for run in runs]
    for run_id in run_ids:
        try:
            orchestrator.cancel(run_id, "application closed by recruiter")
            cancelled += 1
        except Exception:  # noqa: BLE001 - already terminal
            continue
    return cancelled


class ApplicationService:
    """Human actions on an application: close, withdraw, mark hired."""

    def __init__(self, db: Database, orchestrator: Any) -> None:
        self._db = db
        self._orchestrator = orchestrator

    def set_stage(
        self,
        principal: Principal,
        application_id: str,
        *,
        stage: str,
        reason: str = "",
        ip: str | None = None,
    ) -> dict[str, Any]:
        from hiring.core.errors import Conflict, NotFound, ValidationFailed
        from hiring.services import audit
        from hiring.services.serializers import application_out

        principal.require("shortlist:decide")
        if stage not in MANUAL_STAGE_TARGETS:
            raise ValidationFailed(f"'{stage}' is not a manual stage")
        with self._db.session() as s:
            application = s.scalar(
                select(Application).where(
                    Application.id == application_id, Application.org_id == principal.org_id
                )
            )
            if application is None:
                raise NotFound("application not found")
            if application.stage not in MANUAL_STAGE_TARGETS[stage]:
                raise Conflict(f"cannot move {application.stage} → {stage}")
            before = {"stage": application.stage, "status": application.status}
            application.stage = stage
            application.status = "active" if stage != "hired" else "closed"
            application.stage_changed_at = self._orchestrator.clock.now()
            if stage in ("rejected", "withdrawn"):
                application.rejection_reason = reason or application.rejection_reason or stage
            audit.record(
                s,
                org_id=principal.org_id,
                action=f"application.{stage}",
                entity_type="application",
                entity_id=application.id,
                actor_id=principal.user_id,
                before=before,
                after={"stage": stage, "reason": reason},
                ip=ip,
            )
            payload = application_out(application)
        if stage in ("rejected", "withdrawn"):
            cancel_active_runs(self._orchestrator, self._db, principal.org_id, application_id)
        return payload
