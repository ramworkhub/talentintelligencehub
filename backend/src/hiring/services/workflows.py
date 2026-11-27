from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from hiring.core.errors import Conflict, NotFound
from hiring.core.security import Principal
from hiring.db import Database
from hiring.domain.enums import ApprovalStatus, RunStatus, TERMINAL_RUN_STATUSES
from hiring.domain.models import (
    Approval,
    Application,
    CandidateSource,
    AuditLog,
    Candidate,
    Requisition,
    WorkflowEvent,
    WorkflowRun,
    WorkflowStep,
)
from hiring.orchestration.engine import Orchestrator
from hiring.services import audit
from hiring.services.serializers import approval_out, event_out, run_out, step_out


class WorkflowService:
    def __init__(self, db: Database, orchestrator: Orchestrator) -> None:
        self._db = db
        self._orchestrator = orchestrator

    def list(
        self,
        principal: Principal,
        *,
        status: str | None = None,
        definition: str | None = None,
        subject_id: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        with self._db.session() as s:
            stmt = select(WorkflowRun).where(WorkflowRun.org_id == principal.org_id)
            if status:
                stmt = stmt.where(WorkflowRun.status == status)
            if definition:
                stmt = stmt.where(WorkflowRun.definition_key == definition)
            if subject_id:
                stmt = stmt.where(WorkflowRun.subject_id == subject_id)
            runs = list(s.scalars(stmt.order_by(WorkflowRun.created_at.desc()).limit(min(limit, 300))))
            counts = dict(
                s.execute(
                    select(WorkflowRun.status, func.count())
                    .where(WorkflowRun.org_id == principal.org_id)
                    .group_by(WorkflowRun.status)
                ).all()
            )
            return {
                "items": [self._decorate(s, run) for run in runs],
                "counts": {str(k): int(v) for k, v in counts.items()},
                "total": len(runs),
            }

    def get(self, principal: Principal, run_id: str) -> dict[str, Any]:
        with self._db.session() as s:
            run = s.scalar(
                select(WorkflowRun).where(WorkflowRun.id == run_id, WorkflowRun.org_id == principal.org_id)
            )
            if run is None:
                raise NotFound("run not found")
            steps = list(
                s.scalars(
                    select(WorkflowStep).where(WorkflowStep.run_id == run.id).order_by(WorkflowStep.seq)
                )
            )
            events = list(
                s.scalars(
                    select(WorkflowEvent)
                    .where(WorkflowEvent.run_id == run.id)
                    .order_by(WorkflowEvent.seq)
                    .limit(500)
                )
            )
            approvals = list(s.scalars(select(Approval).where(Approval.run_id == run.id)))
            children = list(s.scalars(select(WorkflowRun).where(WorkflowRun.parent_run_id == run.id)))
            return {
                "run": run_out(run, include_context=True),
                "subject": self._subject(s, run),
                "steps": [step_out(step) for step in steps],
                "events": [event_out(event) for event in events],
                "approvals": [approval_out(a) for a in approvals],
                "children": [run_out(child) for child in children],
            }

    def retry(self, principal: Principal, run_id: str, *, ip: str | None = None) -> dict[str, Any]:
        principal.require("sim:run")
        with self._db.session() as s:
            run = s.scalar(
                select(WorkflowRun).where(WorkflowRun.id == run_id, WorkflowRun.org_id == principal.org_id)
            )
            if run is None:
                raise NotFound("run not found")
            if run.status not in (RunStatus.FAILED, RunStatus.PAUSED_BUDGET):
                raise Conflict(f"run is {run.status}; only failed or paused runs can be retried")
            run.status = RunStatus.RUNNING
            run.error = None
            run.next_run_at = self._orchestrator.clock.now()
            run.attempts = 0
            audit.record(
                s, org_id=principal.org_id, action="run.retried", entity_type="workflow_run",
                entity_id=run.id, actor_id=principal.user_id, ip=ip,
            )
        status = self._orchestrator.tick(run_id)
        with self._db.session() as s:
            return {"run": run_out(s.get(WorkflowRun, run_id)), "status": status}

    def resume_budget(self, principal: Principal, run_id: str, *, extra_usd: float = 0.5) -> dict[str, Any]:
        principal.require("sim:run")
        with self._db.session() as s:
            run = s.scalar(
                select(WorkflowRun).where(WorkflowRun.id == run_id, WorkflowRun.org_id == principal.org_id)
            )
            if run is None:
                raise NotFound("run not found")
            if run.status != RunStatus.PAUSED_BUDGET:
                raise Conflict("run is not budget-paused")
            budget = dict(run.budget or {})
            budget["max_cost_usd"] = float(budget.get("max_cost_usd", 0)) + extra_usd
            run.budget = budget
            run.status = RunStatus.RUNNING
            run.next_run_at = self._orchestrator.clock.now()
            audit.record(
                s, org_id=principal.org_id, action="run.budget_raised", entity_type="workflow_run",
                entity_id=run.id, actor_id=principal.user_id, after={"budget": budget},
            )
        return {"status": self._orchestrator.tick(run_id)}

    def _decorate(self, session: Any, run: WorkflowRun) -> dict[str, Any]:
        data = run_out(run)
        data["subject"] = self._subject(session, run)
        return data

    @staticmethod
    def _subject(session: Any, run: WorkflowRun) -> dict[str, Any]:
        if run.subject_type == "requisition":
            req = session.get(Requisition, run.subject_id)
            return {
                "type": "requisition",
                "id": run.subject_id,
                "label": f"{req.title} · {req.location}" if req else run.subject_id,
            }
        application = session.get(Application, run.subject_id)
        if application is not None:
            candidate = session.get(Candidate, application.candidate_id)
            req = session.get(Requisition, application.requisition_id)
            return {
                "type": "application",
                "id": run.subject_id,
                "label": f"{candidate.full_name if candidate else run.subject_id} · "
                f"{req.title if req else ''}",
                "candidate_id": application.candidate_id,
            }
        return {"type": run.subject_type, "id": run.subject_id, "label": run.subject_id}


class AnalyticsService:
    def __init__(self, db: Database) -> None:
        self._db = db

    def summary(self, principal: Principal) -> dict[str, Any]:
        with self._db.session() as s:
            req_counts = dict(
                s.execute(
                    select(Requisition.status, func.count())
                    .where(Requisition.org_id == principal.org_id)
                    .group_by(Requisition.status)
                ).all()
            )
            stage_counts = dict(
                s.execute(
                    select(Application.stage, func.count())
                    .where(Application.org_id == principal.org_id)
                    .group_by(Application.stage)
                ).all()
            )
            pending = int(
                s.scalar(
                    select(func.count())
                    .select_from(Approval)
                    .where(
                        Approval.org_id == principal.org_id,
                        Approval.status.in_([ApprovalStatus.PENDING, ApprovalStatus.ESCALATED]),
                    )
                )
                or 0
            )
            active_runs = int(
                s.scalar(
                    select(func.count())
                    .select_from(WorkflowRun)
                    .where(
                        WorkflowRun.org_id == principal.org_id,
                        WorkflowRun.status.notin_(list(TERMINAL_RUN_STATUSES)),
                    )
                )
                or 0
            )
            failed_runs = int(
                s.scalar(
                    select(func.count())
                    .select_from(WorkflowRun)
                    .where(WorkflowRun.org_id == principal.org_id, WorkflowRun.status == RunStatus.FAILED)
                )
                or 0
            )
            sourced = int(
                s.scalar(
                    select(func.count())
                    .select_from(Application)
                    .where(Application.org_id == principal.org_id)
                )
                or 0
            )
            recommended = int(
                s.scalar(
                    select(func.count())
                    .select_from(Application)
                    .where(
                        Application.org_id == principal.org_id,
                        Application.match_score >= 55,
                    )
                )
                or 0
            )
            shortlisted = int(
                s.scalar(
                    select(func.count())
                    .select_from(Application)
                    .where(Application.org_id == principal.org_id, Application.shortlisted.is_(True))
                )
                or 0
            )
            contacted = int(stage_counts.get("contacted", 0)) + int(stage_counts.get("responded", 0)) + int(
                stage_counts.get("interview", 0)
            )
            responded = int(stage_counts.get("responded", 0)) + int(stage_counts.get("interview", 0))
            interviews = int(stage_counts.get("interview", 0))
            offers = int(stage_counts.get("offer", 0)) + int(stage_counts.get("hired", 0))
            agents = s.execute(
                select(
                    WorkflowStep.agent,
                    func.count(),
                    func.avg(WorkflowStep.duration_ms),
                    func.sum(WorkflowStep.cost_usd),
                )
                .where(WorkflowStep.org_id == principal.org_id, WorkflowStep.agent.is_not(None))
                .group_by(WorkflowStep.agent)
            ).all()
            activity = list(
                s.scalars(
                    select(AuditLog)
                    .where(AuditLog.org_id == principal.org_id)
                    .order_by(AuditLog.created_at.desc())
                    .limit(12)
                )
            )
            time_to_shortlist = s.scalar(
                select(func.avg(func.julianday(Application.stage_changed_at) - func.julianday(Requisition.launched_at)))
                .select_from(Application)
                .join(Requisition, Requisition.id == Application.requisition_id)
                .where(
                    Application.org_id == principal.org_id,
                    Application.shortlisted.is_(True),
                    Requisition.launched_at.is_not(None),
                )
            )
            req_stage_rows = s.execute(
                select(Application.requisition_id, Application.stage, func.count())
                .where(Application.org_id == principal.org_id)
                .group_by(Application.requisition_id, Application.stage)
            ).all()
            requisitions = list(
                s.scalars(select(Requisition).where(Requisition.org_id == principal.org_id))
            )
            by_req: dict[str, dict[str, Any]] = {
                req.id: {
                    "id": req.id,
                    "title": req.title,
                    "status": req.status,
                    "sourced": 0,
                    "shortlisted": 0,
                    "interview": 0,
                    "offer": 0,
                }
                for req in requisitions
            }
            for req_id, stage, count in req_stage_rows:
                entry = by_req.get(req_id)
                if entry is None:
                    continue
                entry["sourced"] += int(count)
                if stage == "approved":
                    entry["shortlisted"] += int(count)
                if stage == "interview":
                    entry["interview"] += int(count)
                if stage == "offer":
                    entry["offer"] += int(count)

            source_rows = s.execute(
                select(CandidateSource.channel, func.count())
                .where(CandidateSource.org_id == principal.org_id)
                .group_by(CandidateSource.channel)
            ).all()
            trend_rows = s.execute(
                select(func.date(Application.created_at), func.count())
                .where(Application.org_id == principal.org_id)
                .group_by(func.date(Application.created_at))
                .order_by(func.date(Application.created_at))
            ).all()

            stage_rows = s.execute(
                select(Application.stage, Application.stage_changed_at).where(
                    Application.org_id == principal.org_id
                )
            ).all()
            buckets: dict[str, list[float]] = {}
            now_utc = datetime.now(UTC)
            for stage, changed in stage_rows:
                if changed is None:
                    continue
                buckets.setdefault(str(stage), []).append(max(0.0, (now_utc - changed).total_seconds() / 86400))
            stage_age = {
                stage: round(sum(values) / len(values), 1) for stage, values in buckets.items() if values
            }

            return {
                "requisitions": {str(k): int(v) for k, v in req_counts.items()},
                "stages": {str(k): int(v) for k, v in stage_counts.items()},
                "funnel": [
                    {"stage": "sourced", "count": sourced},
                    {"stage": "recommended", "count": recommended},
                    {"stage": "shortlisted", "count": shortlisted},
                    {"stage": "contacted", "count": contacted},
                    {"stage": "responded", "count": responded},
                    {"stage": "interview", "count": interviews},
                    {"stage": "offer", "count": offers},
                ],
                "pending_approvals": pending,
                "active_runs": active_runs,
                "failed_runs": failed_runs,
                "shortlist_rate": round(shortlisted / recommended, 3) if recommended else None,
                "time_to_shortlist_days": round(float(time_to_shortlist), 2) if time_to_shortlist else None,
                "agents": [
                    {
                        "agent": agent,
                        "steps": int(count),
                        "avg_ms": int(avg or 0),
                        "cost_usd": round(float(cost or 0), 6),
                    }
                    for agent, count, avg, cost in agents
                    if agent
                ],
                "by_requisition": sorted(by_req.values(), key=lambda row: -row["sourced"])[:8],
                "sources": {str(channel): int(count) for channel, count in source_rows},
                "trend": [{"date": str(day), "count": int(count)} for day, count in trend_rows][-14:],
                "stage_age_days": stage_age,
                "activity": [
                    {
                        "id": entry.id,
                        "action": entry.action,
                        "entity_type": entry.entity_type,
                        "entity_id": entry.entity_id,
                        "actor_id": entry.actor_id,
                        "created_at": entry.created_at.isoformat(),
                    }
                    for entry in activity
                ],
            }
