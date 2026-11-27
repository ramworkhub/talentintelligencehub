from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select

from hiring.core.errors import Conflict, NotFound
from hiring.core.security import Principal
from hiring.db import Database
from hiring.domain.enums import TERMINAL_RUN_STATUSES
from hiring.domain.models import (
    Application,
    Candidate,
    CandidateSource,
    Communication,
    Interview,
    Offer,
    Requisition,
    Resume,
    WorkflowRun,
)
from hiring.orchestration.engine import Orchestrator
from hiring.services import audit
from hiring.services.serializers import (
    application_out,
    candidate_out,
    communication_out,
    interview_out,
    offer_out,
    requisition_out,
    run_out,
)


class CandidateService:
    def __init__(self, db: Database, orchestrator: Orchestrator) -> None:
        self._db = db
        self._orchestrator = orchestrator

    def list(
        self,
        principal: Principal,
        *,
        q: str | None = None,
        requisition_id: str | None = None,
        stage: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        principal.require("candidate:read")
        with self._db.session() as s:
            if requisition_id:
                stmt = (
                    select(Application, Candidate)
                    .join(Candidate, Candidate.id == Application.candidate_id)
                    .where(Application.requisition_id == requisition_id, Application.org_id == principal.org_id)
                )
            else:
                stmt = select(Application, Candidate).join(
                    Candidate, Candidate.id == Application.candidate_id
                ).where(Application.org_id == principal.org_id)
            if stage:
                stmt = stmt.where(Application.stage == stage)
            if q:
                like = f"%{q.lower()}%"
                stmt = stmt.where(
                    or_(
                        func.lower(Candidate.full_name).like(like),
                        func.lower(Candidate.current_title).like(like),
                        func.lower(Candidate.location).like(like),
                    )
                )
            total = s.scalar(select(func.count()).select_from(stmt.subquery())) or 0
            rows = s.execute(
                stmt.order_by(Application.match_score.desc().nulls_last(), Application.created_at.desc())
                .limit(min(limit, 200))
                .offset(offset)
            ).all()
            titles = {
                req.id: req.title
                for req in s.scalars(
                    select(Requisition).where(
                        Requisition.id.in_([app.requisition_id for app, _ in rows] or [""])
                    )
                )
            }
            items = [
                {**application_out(app, cand), "requisition_title": titles.get(app.requisition_id, "")}
                for app, cand in rows
            ]
            return {"items": items, "total": int(total), "limit": limit, "offset": offset}

    def get(self, principal: Principal, candidate_id: str, *, ip: str | None = None) -> dict[str, Any]:
        principal.require("candidate:profile_read")
        with self._db.session() as s:
            candidate = s.scalar(
                select(Candidate).where(
                    Candidate.id == candidate_id, Candidate.org_id == principal.org_id
                )
            )
            if candidate is None:
                raise NotFound("candidate not found")
            applications = list(
                s.scalars(select(Application).where(Application.candidate_id == candidate.id))
            )
            requisitions = {
                req.id: req
                for req in s.scalars(
                    select(Requisition).where(
                        Requisition.id.in_([a.requisition_id for a in applications] or [""])
                    )
                )
            }
            communications = list(
                s.scalars(
                    select(Communication)
                    .where(Communication.candidate_id == candidate.id)
                    .order_by(Communication.created_at.desc())
                    .limit(50)
                )
            )
            interviews = list(
                s.scalars(
                    select(Interview)
                    .where(Interview.application_id.in_([a.id for a in applications] or [""]))
                    .order_by(Interview.starts_at.desc())
                )
            )
            sources = list(
                s.scalars(select(CandidateSource).where(CandidateSource.candidate_id == candidate.id))
            )
            resume = s.scalar(select(Resume).where(Resume.candidate_id == candidate.id))
            audit.record(
                s, org_id=principal.org_id, action="candidate.profile_viewed", entity_type="candidate",
                entity_id=candidate.id, actor_id=principal.user_id, ip=ip,
            )
            return {
                "candidate": candidate_out(candidate, reveal=True),
                "applications": [
                    {
                        **application_out(app),
                        "requisition_title": requisitions[app.requisition_id].title
                        if app.requisition_id in requisitions
                        else "",
                    }
                    for app in applications
                ],
                "communications": [communication_out(c) for c in communications],
                "interviews": [interview_out(i) for i in interviews],
                "sources": [
                    {
                        "channel": src.channel,
                        "external_id": src.external_id,
                        "retrieved_at": src.retrieved_at.isoformat() if src.retrieved_at else None,
                        "cost": src.cost,
                    }
                    for src in sources
                ],
                "resume": {
                    "filename": resume.filename if resume else None,
                    "text": resume.text if resume else "",
                },
            }

    def get_application(
        self, principal: Principal, application_id: str, *, ip: str | None = None
    ) -> dict[str, Any]:
        principal.require("candidate:read")
        with self._db.session() as s:
            application = s.scalar(
                select(Application).where(
                    Application.id == application_id, Application.org_id == principal.org_id
                )
            )
            if application is None:
                raise NotFound("application not found")
            candidate = s.get(Candidate, application.candidate_id)
            requisition = s.get(Requisition, application.requisition_id)
            communications = list(
                s.scalars(
                    select(Communication)
                    .where(Communication.application_id == application.id)
                    .order_by(Communication.created_at.desc())
                )
            )
            interviews = list(
                s.scalars(
                    select(Interview)
                    .where(Interview.application_id == application.id)
                    .order_by(Interview.starts_at.desc())
                )
            )
            offers = list(
                s.scalars(
                    select(Offer).where(Offer.application_id == application.id).order_by(Offer.created_at.desc())
                )
            )
            run = s.scalar(
                select(WorkflowRun)
                .where(
                    WorkflowRun.subject_type == "application",
                    WorkflowRun.subject_id == application.id,
                    WorkflowRun.definition_key == "candidate_outreach",
                )
                .order_by(WorkflowRun.created_at.desc())
            )
            audit.record(
                s, org_id=principal.org_id, action="application.viewed", entity_type="application",
                entity_id=application.id, actor_id=principal.user_id, ip=ip,
            )
            return {
                "application": application_out(application, candidate, reveal=True),
                "requisition": requisition_out(requisition) if requisition else None,
                "communications": [communication_out(c) for c in communications],
                "interviews": [interview_out(i) for i in interviews],
                "offers": [offer_out(o) for o in offers],
                "run": run_out(run) if run else None,
            }

    def record_feedback(
        self,
        principal: Principal,
        application_id: str,
        *,
        outcome: str,
        scores: dict[str, Any],
        notes: str = "",
        ip: str | None = None,
    ) -> dict[str, Any]:
        from hiring.core.errors import Conflict, ValidationFailed

        principal.require("candidate:read")
        if outcome not in ("proceed", "hold", "reject"):
            raise ValidationFailed("outcome must be proceed, hold or reject")
        clean_scores = {key: int(value) for key, value in scores.items() if isinstance(value, (int, float))}
        if any(value < 1 or value > 5 for value in clean_scores.values()):
            raise ValidationFailed("scores must be between 1 and 5")

        with self._db.session() as s:
            application = s.scalar(
                select(Application).where(
                    Application.id == application_id, Application.org_id == principal.org_id
                )
            )
            if application is None:
                raise NotFound("application not found")
            interview = s.scalar(
                select(Interview)
                .where(Interview.application_id == application.id)
                .order_by(Interview.created_at.desc())
            )
            if interview is None:
                raise Conflict("no interview recorded for this application")
            interview.scorecard = {
                "outcome": outcome,
                "scores": clean_scores,
                "notes": notes,
                "recorded_by": principal.user_id,
            }
            interview.feedback = {**interview.scorecard}
            interview.status = "completed"
            run = s.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.org_id == principal.org_id,
                    WorkflowRun.subject_type == "application",
                    WorkflowRun.subject_id == application.id,
                    WorkflowRun.definition_key == "candidate_outreach",
                    WorkflowRun.status.notin_(list(TERMINAL_RUN_STATUSES)),
                    WorkflowRun.waiting_for == "interview_feedback",
                )
            )
            if run is None:
                raise Conflict("this application is not waiting for interview feedback")
            audit.record(
                s, org_id=principal.org_id, action="interview.feedback_recorded",
                entity_type="application", entity_id=application.id, actor_id=principal.user_id,
                after={"outcome": outcome, "scores": clean_scores}, ip=ip,
            )
            run_id = run.id

        status = self._orchestrator.signal(
            run_id,
            signal="interview_feedback",
            payload={"outcome": outcome, "scores": clean_scores, "notes": notes},
        )
        with self._db.session() as s:
            application = s.get(Application, application_id)
            return {"status": status, "application": application_out(application)}

    def simulate_reply(
        self, principal: Principal, application_id: str, message: str, *, ip: str | None = None
    ) -> dict[str, Any]:
        """Dev/simulation only: injects a candidate reply as an inbound signal."""
        principal.require("sim:run")
        with self._db.session() as s:
            application = s.scalar(
                select(Application).where(
                    Application.id == application_id, Application.org_id == principal.org_id
                )
            )
            if application is None:
                raise NotFound("application not found")
            run = s.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.org_id == principal.org_id,
                    WorkflowRun.subject_type == "application",
                    WorkflowRun.subject_id == application_id,
                    WorkflowRun.definition_key == "candidate_outreach",
                    WorkflowRun.status.notin_(list(TERMINAL_RUN_STATUSES)),
                )
            )
            if run is None:
                raise Conflict("no active outreach conversation for this application")
            s.add(
                Communication(
                    org_id=principal.org_id,
                    application_id=application.id,
                    candidate_id=application.candidate_id,
                    channel="email",
                    direction="inbound",
                    subject="Re: opportunity",
                    body=message,
                    status="received",
                )
            )
            audit.record(
                s, org_id=principal.org_id, action="communication.received", entity_type="application",
                entity_id=application.id, actor_id=principal.user_id, ip=ip,
            )
            run_id = run.id

        status = self._orchestrator.signal(
            run_id, signal="candidate_reply", payload={"message": message, "channel": "email"}
        )
        with self._db.session() as s:
            application = s.get(Application, application_id)
            return {"status": status, "application": application_out(application)}
