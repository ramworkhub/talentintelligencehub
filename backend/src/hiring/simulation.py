"""Deterministic end-to-end scenario used by the demo, the CLI and the e2e test.

Every step goes through the same public services the UI uses — no shortcuts, no direct writes.
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import select

from hiring.container import Container
from hiring.core.security import Principal
from hiring.domain.enums import ApprovalStatus, RunStatus, TERMINAL_RUN_STATUSES
from hiring.domain.models import Approval, Application, Requisition, User, WorkflowRun
from hiring.services.approvals import ApprovalService
from hiring.services.candidates import CandidateService
from hiring.services.offers import OfferService
from hiring.services.requisitions import RequisitionService

INTERESTED_REPLY = (
    "Thanks, I am interested. I can join in 30 days, current CTC is 22 LPA and I am looking "
    "for 28 LPA. Happy to speak this week."
)
NOT_INTERESTED_REPLY = "Thanks for reaching out, but I am not looking for a change right now."
NEGOTIATING_REPLY = "Interested. My notice period is 60 days and I would need 34 LPA to make the move."


def principal_for(container: Container, org_id: str, role: str) -> Principal:
    with container.db.session() as s:
        user = s.scalar(
            select(User)
            .where(User.org_id == org_id, User.is_active.is_(True))
            .order_by(User.created_at)
        )
        candidates = [u for u in s.scalars(select(User).where(User.org_id == org_id)) if role in (u.roles or [])]
        chosen = candidates[0] if candidates else user
        if chosen is None:
            raise RuntimeError(f"no user for role {role} in {org_id}")
        return Principal(
            user_id=chosen.id,
            org_id=org_id,
            email=chosen.email,
            roles=tuple(chosen.roles or []),
            name=chosen.full_name,
        )


def _active_runs(container: Container, org_id: str) -> list[WorkflowRun]:
    with container.db.session() as s:
        return list(
            s.scalars(
                select(WorkflowRun).where(
                    WorkflowRun.org_id == org_id,
                    WorkflowRun.status.notin_(list(TERMINAL_RUN_STATUSES)),
                )
            )
        )


def _pending_approvals(container: Container, org_id: str) -> list[Approval]:
    with container.db.session() as s:
        return list(
            s.scalars(
                select(Approval).where(
                    Approval.org_id == org_id,
                    Approval.status.in_([ApprovalStatus.PENDING, ApprovalStatus.ESCALATED]),
                )
            )
        )


def drain(container: Container, org_id: str, *, max_rounds: int = 40, auto_approve: bool = True) -> None:
    """Tick every active run and (optionally) approve every gate as the right role."""
    approvals = ApprovalService(container.db, container.orchestrator)
    for _ in range(max_rounds):
        progressed = False
        if auto_approve:
            for approval in _pending_approvals(container, org_id):
                principal = principal_for(container, org_id, approval.required_role)
                decision: dict[str, Any] = {}
                if approval.kind == "shortlist_approval":
                    shortlist = (approval.payload or {}).get("candidates", [])
                    decision = {"selected": [c["application_id"] for c in shortlist[:3]]}
                approvals.decide(principal, approval.id, approved=True, note="auto-approved by scenario",
                                 decision=decision)
                progressed = True
        for run in _active_runs(container, org_id):
            container.orchestrator.tick(run.id)
            progressed = True
        if not progressed:
            return
        if not _pending_approvals(container, org_id):
            # Real clock: let retry backoff elapse instead of hot-looping.
            time.sleep(0.05)


def run_scenario(
    container: Container,
    *,
    org_id: str = "org_acme",
    requisition_id: str = "req_java_bfsi",
    shortlist_size: int = 3,
) -> dict[str, Any]:
    req_service = RequisitionService(container.db, container.orchestrator, container.settings)
    candidate_service = CandidateService(container.db, container.orchestrator)
    offer_service = OfferService(container.db, container.orchestrator)
    recruiter = principal_for(container, org_id, "recruiter")

    with container.db.session() as s:
        req = s.get(Requisition, requisition_id)
        if req is None:
            raise RuntimeError("seed data missing; run `hiring seed` first")
        if req.status == "draft":
            req_service.launch(recruiter, requisition_id)

    # intake -> jd -> gate_jd; auto-approve -> sourcing -> children -> join -> shortlist
    drain(container, org_id, max_rounds=12)

    with container.db.session() as s:
        apps = list(
            s.scalars(
                select(Application)
                .where(Application.requisition_id == requisition_id)
                .order_by(Application.match_score.desc().nulls_last())
            )
        )
        approved = [app.id for app in apps if app.shortlisted][:shortlist_size]
        contacted = [
            app.id for app in apps if app.stage in ("contacted", "responded", "interview")
        ]
        top = next((app.id for app in apps if app.stage == "approved"), None)
    if not approved and top:
        approved = [top]

    # Simulate candidate replies: first interested, second not interested, third negotiating.
    replies = [INTERESTED_REPLY, NOT_INTERESTED_REPLY, NEGOTIATING_REPLY]
    for index, application_id in enumerate(contacted):
        message = replies[index % len(replies)]
        try:
            candidate_service.simulate_reply(recruiter, application_id, message)
        except Exception:  # noqa: BLE001 - conversation may not be waiting yet
            pass
    drain(container, org_id, max_rounds=20)

    # Record interview feedback for confirmed interviews; the lifecycle now carries the run
    # through decision -> offer -> preboarding without a manual trigger.
    with container.db.session() as s:
        interviews = list(
            s.scalars(
                select(Application).where(
                    Application.requisition_id == requisition_id,
                    Application.stage == "interview",
                )
            )
        )
        interview_apps = [app.id for app in interviews]
    for index, application_id in enumerate(interview_apps):
        scores = (
            {"technical": 4, "communication": 4, "domain": 5}
            if index == 0
            else {"technical": 3, "communication": 3, "domain": 3}
        )
        try:
            candidate_service.record_feedback(
                recruiter,
                application_id,
                outcome="proceed" if index == 0 else "hold",
                scores=scores,
                notes="Panel: strong on delivery, confirm client-facing communication." if index == 0 else "Panel: mixed signals, hold.",
            )
        except Exception:  # noqa: BLE001 - run may not be waiting yet
            pass
    drain(container, org_id, max_rounds=20)

    return status(container, org_id, requisition_id)


def status(container: Container, org_id: str, requisition_id: str) -> dict[str, Any]:
    with container.db.session() as s:
        req = s.get(Requisition, requisition_id)
        apps = list(s.scalars(select(Application).where(Application.requisition_id == requisition_id)))
        runs = list(s.scalars(select(WorkflowRun).where(WorkflowRun.org_id == org_id)))
        stages: dict[str, int] = {}
        for app in apps:
            stages[app.stage] = stages.get(app.stage, 0) + 1
        return {
            "requisition": {
                "id": requisition_id,
                "status": req.status if req else None,
                "title": req.title if req else None,
                "run_id": req.run_id if req else None,
            },
            "applications": len(apps),
            "stages": stages,
            "runs": len(runs),
            "runs_by_status": {run.status: sum(1 for r in runs if r.status == run.status) for run in runs},
            "steps": sum(int((run.usage or {}).get("steps", 0)) for run in runs),
            "cost_usd": round(sum(float((run.usage or {}).get("cost_usd", 0)) for run in runs), 4),
        }
