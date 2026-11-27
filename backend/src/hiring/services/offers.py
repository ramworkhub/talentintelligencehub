from __future__ import annotations

from typing import Any

from sqlalchemy import select

from hiring.core.errors import Conflict, NotFound
from hiring.core.security import Principal
from hiring.db import Database
from hiring.domain.models import Application, Candidate, Requisition, WorkflowRun
from hiring.orchestration.engine import Orchestrator
from hiring.orchestration.scheduler import Scheduler
from hiring.services import audit
from hiring.services.serializers import run_out


class OfferService:
    """Human-initiated entry point into the offer workflow (never autonomous)."""

    def __init__(self, db: Database, orchestrator: Orchestrator) -> None:
        self._db = db
        self._orchestrator = orchestrator

    def start(
        self, principal: Principal, application_id: str, *, ctc: int | None = None, ip: str | None = None
    ) -> dict[str, Any]:
        principal.require("offer:approve") if "offer:approve" in principal.permissions() else principal.require(
            "shortlist:decide"
        )
        with self._db.session() as s:
            application = s.scalar(
                select(Application).where(
                    Application.id == application_id, Application.org_id == principal.org_id
                )
            )
            if application is None:
                raise NotFound("application not found")
            if application.stage not in ("interview", "responded", "contacted", "approved"):
                raise Conflict(f"application is at '{application.stage}'; interview or response required first")
            candidate = s.get(Candidate, application.candidate_id)
            requisition = s.get(Requisition, application.requisition_id)
            run = self._orchestrator.start(
                org_id=principal.org_id,
                definition_key="offer_pipeline",
                subject_type="application",
                subject_id=application.id,
                context={
                    "application_id": application.id,
                    "candidate_id": application.candidate_id,
                    "requisition_id": application.requisition_id,
                    "candidate": {
                        "id": candidate.id,
                        "full_name": candidate.full_name,
                        "expected_ctc": candidate.expected_ctc,
                        "notice_days": candidate.notice_days,
                    }
                    if candidate
                    else {},
                    "requisition": {
                        "id": requisition.id,
                        "title": requisition.title,
                        "location": requisition.location,
                        "salary_max": requisition.salary_max,
                    }
                    if requisition
                    else {},
                    "ctc": ctc or (candidate.expected_ctc if candidate else 0),
                },
            )
            audit.record(
                s, org_id=principal.org_id, action="offer.started", entity_type="application",
                entity_id=application.id, actor_id=principal.user_id, after={"run_id": run.id, "ctc": ctc},
                ip=ip,
            )
            run_id = run.id
        self._orchestrator.tick(run_id)
        with self._db.session() as s:
            run = s.get(WorkflowRun, run_id)
            return {"run": run_out(run), "status": run.status if run else "missing"}
