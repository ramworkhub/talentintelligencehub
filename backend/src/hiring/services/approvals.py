from __future__ import annotations

from typing import Any

from datetime import UTC, datetime

from sqlalchemy import func, select

from hiring.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from hiring.core.security import APPROVAL_ROLES, Principal
from hiring.db import Database
from hiring.domain.enums import ApprovalStatus, RequisitionStatus
from hiring.domain.models import (
    Application,
    Approval,
    Candidate,
    Offer,
    Requisition,
    WorkflowRun,
)
from hiring.orchestration.engine import Orchestrator, payload_hash
from hiring.services import audit
from hiring.services.serializers import approval_out


class ApprovalService:
    def __init__(self, db: Database, orchestrator: Orchestrator) -> None:
        self._db = db
        self._orchestrator = orchestrator

    def list(
        self, principal: Principal, *, status: str = "pending", limit: int = 100
    ) -> dict[str, Any]:
        with self._db.session() as s:
            stmt = select(Approval).where(Approval.org_id == principal.org_id)
            if status and status != "all":
                stmt = stmt.where(Approval.status == status)
            approvals = list(
                s.scalars(stmt.order_by(Approval.due_at.asc().nulls_last()).limit(min(limit, 200)))
            )
            items = [self._enrich(s, principal, approval) for approval in approvals]
            return {"items": items, "total": len(items)}

    def get(self, principal: Principal, approval_id: str) -> dict[str, Any]:
        with self._db.session() as s:
            approval = s.scalar(
                select(Approval).where(
                    Approval.id == approval_id, Approval.org_id == principal.org_id
                )
            )
            if approval is None:
                raise NotFound("approval not found")
            return self._enrich(s, principal, approval)

    def decide(
        self,
        principal: Principal,
        approval_id: str,
        *,
        approved: bool,
        note: str = "",
        decision: dict[str, Any] | None = None,
        ip: str | None = None,
    ) -> dict[str, Any]:
        decision = decision or {}
        with self._db.session() as s:
            approval = s.scalar(
                select(Approval).where(
                    Approval.id == approval_id, Approval.org_id == principal.org_id
                )
            )
            if approval is None:
                raise NotFound("approval not found")
            if approval.status not in (ApprovalStatus.PENDING, ApprovalStatus.ESCALATED):
                raise Conflict(f"approval already {approval.status}")
            allowed_roles = APPROVAL_ROLES.get(approval.kind, set())
            if "platform_admin" not in principal.roles and not allowed_roles & set(principal.roles):
                raise Forbidden(f"role cannot decide {approval.kind}: {sorted(allowed_roles)}")
            if payload_hash(approval.payload or {}) != approval.payload_hash:
                raise Conflict("approval payload changed since it was raised; re-request approval")

            if approval.kind == "offer_approval" and approved:
                application = s.get(Application, approval.entity_id)
                requisition = s.get(Requisition, application.requisition_id) if application else None
                if requisition is not None:
                    released = s.scalar(
                        select(func.count())
                        .select_from(Offer)
                        .join(Application, Offer.application_id == Application.id)
                        .where(
                            Application.requisition_id == requisition.id,
                            Offer.status == "released",
                        )
                    ) or 0
                    if released >= max(1, requisition.positions):
                        raise Conflict("headcount filled — no positions remain to release this offer")

            if approval.kind == "shortlist_approval" and approved:
                valid = {c["application_id"] for c in (approval.payload or {}).get("candidates", [])}
                selected = decision.get("selected") or []
                if not isinstance(selected, list) or not selected:
                    raise ValidationFailed("select at least one candidate to approve")
                if not set(selected) <= valid:
                    raise ValidationFailed("selected candidates are not part of this shortlist")
                decision["selected"] = selected

            if approval.kind == "interview_confirm" and approved and decision.get("starts_at"):
                pass

            audit.record(
                s, org_id=principal.org_id,
                action="approval.approved" if approved else "approval.rejected",
                entity_type="approval", entity_id=approval.id, actor_id=principal.user_id,
                before={"status": approval.status},
                after={"approved": approved, "note": note, "decision": decision},
                ip=ip,
            )
            subject = (approval.entity_type, approval.entity_id, approval.kind)

        status = self._orchestrator.apply_decision(
            approval_id,
            approved=approved,
            actor_id=principal.user_id,
            note=note,
            decision=decision,
        )
        if approval.kind == "offer_approval" and approved:
            self._enforce_headcount(principal.org_id, approval.entity_id)

        self._sync_requisition_status(subject, approved=approved, decision=decision)
        with self._db.session() as s:
            approval = s.get(Approval, approval_id)
            return {"approval": approval_out(approval), "run_status": status}

    def _sync_requisition_status(
        self, subject: tuple[str, str, str], *, approved: bool, decision: dict[str, Any]
    ) -> None:
        entity_type, entity_id, kind = subject
        with self._db.session() as s:
            if entity_type == "requisition":
                req = s.get(Requisition, entity_id)
            else:
                application = s.get(Application, entity_id)
                req = s.get(Requisition, application.requisition_id) if application else None
            if req is None or not approved:
                return
            if kind == "jd_approval":
                req.status = RequisitionStatus.SOURCING
            elif kind == "shortlist_approval":
                req.status = RequisitionStatus.OUTREACH
            elif kind == "offer_approval":
                req.status = RequisitionStatus.OUTREACH

    def _enforce_headcount(self, org_id: str, application_id: str) -> None:
        """Close the requisition once every position is filled and withdraw the rest.

        Offers are drafted in parallel, so several can be released before anyone notices the seat
        count. Releasing the offer that fills the last seat must end the remaining runs rather
        than hire beyond the approved headcount.
        """
        cancel_ids: list[str] = []
        with self._db.session() as s:
            application = s.get(Application, application_id)
            if application is None:
                return
            requisition = s.get(Requisition, application.requisition_id)
            if requisition is None:
                return
            hired = s.scalar(
                select(func.count())
                .select_from(Application)
                .where(
                    Application.requisition_id == requisition.id,
                    Application.stage == "hired",
                    Application.org_id == org_id,
                )
            ) or 0
            if hired < max(1, requisition.positions) or requisition.status == RequisitionStatus.CLOSED:
                return
            requisition.status = RequisitionStatus.CLOSED
            requisition.closed_at = datetime.now(UTC)
            stale = list(
                s.scalars(
                    select(Application).where(
                        Application.requisition_id == requisition.id,
                        Application.stage.notin_(("hired", "rejected")),
                    )
                )
            )
            for other in stale:
                other.stage = "rejected"
                other.outcome = "headcount_filled"
            stale_ids = [other.id for other in stale]
            if stale_ids:
                cancel_ids = [
                    run.id
                    for run in s.scalars(
                        select(WorkflowRun).where(
                            WorkflowRun.subject_type == "application",
                            WorkflowRun.subject_id.in_(stale_ids),
                            WorkflowRun.status.in_(
                                ("queued", "running", "waiting_approval", "waiting_signal", "paused_budget")
                            ),
                        )
                    )
                ]
        for run_id in cancel_ids:
            try:
                self._orchestrator.cancel(run_id, reason="headcount filled")
            except Exception:  # noqa: BLE001 - enforcement must not fail the approval
                pass

    def _enrich(self, session: Any, principal: Principal, approval: Approval) -> dict[str, Any]:
        data = approval_out(approval)
        subject_label = ""
        run = session.get(WorkflowRun, approval.run_id) if approval.run_id else None
        if approval.entity_type == "requisition":
            req = session.get(Requisition, approval.entity_id)
            if req is not None:
                subject_label = f"{req.title} · {req.location}"
                data["subject"] = {"type": "requisition", "id": req.id, "title": req.title,
                                   "location": req.location, "client": req.client}
        elif approval.entity_type == "application":
            application = session.get(Application, approval.entity_id)
            if application is not None:
                candidate = session.get(Candidate, application.candidate_id)
                req = session.get(Requisition, application.requisition_id)
                subject_label = f"{candidate.full_name if candidate else ''} · {req.title if req else ''}"
                data["subject"] = {
                    "type": "application",
                    "id": application.id,
                    "candidate_id": application.candidate_id,
                    "candidate_name": candidate.full_name if candidate else "",
                    "requisition_title": req.title if req else "",
                }
        data["subject_label"] = subject_label
        data["run"] = (
            {"id": run.id, "status": run.status, "current_node": run.current_node,
             "definition_key": run.definition_key}
            if run
            else None
        )
        allowed = APPROVAL_ROLES.get(approval.kind, set())
        data["can_decide"] = (
            "platform_admin" in principal.roles or bool(allowed & set(principal.roles))
        ) and approval.status in (ApprovalStatus.PENDING, ApprovalStatus.ESCALATED)
        return data
