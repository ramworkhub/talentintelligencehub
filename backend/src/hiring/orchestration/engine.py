"""Durable orchestration engine. See docs/orchestration.md for the contract this implements."""

from __future__ import annotations

import hashlib
import json
import uuid
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from hiring.agents import build_agent
from hiring.core.clock import Clock
from hiring.core.config import Settings
from hiring.core.errors import ConfigurationError, InvalidTransition, NotFound, StepError
from hiring.core.flags import FlagService
from hiring.core.ids import new_id
from hiring.core.logging import get_logger, trace_id_var
from hiring.db import Database
from hiring.domain.enums import (
    ALLOWED_TRANSITIONS,
    TERMINAL_RUN_STATUSES,
    ApprovalStatus,
    RunStatus,
    StepStatus,
)
from hiring.domain.models import (
    Application,
    Approval,
    Candidate,
    CandidateSource,
    Communication,
    Interview,
    Offer,
    Requisition,
    Resume,
    SourceConnector,
    ToolInvocation,
    User,
    WorkflowEvent,
    WorkflowRun,
    WorkflowStep,
    utcnow,
)
from hiring.integrations.factory import IntegrationRegistry
from hiring.orchestration.definitions import DefinitionRegistry, Node, WorkflowDefinition, resolve_path
from hiring.orchestration.policies import PolicyEngine
from hiring.orchestration.runtime import AgentContext

logger = get_logger("hiring.engine")

APPROVAL_TO_TOOL: dict[str, str] = {
    "outreach_approval": "email.send",
    "interview_confirm": "calendar.create_event",
    "offer_approval": "offer.release",
    "shortlist_approval": "candidate.shortlist",
    "jd_approval": "requisition.approve",
}

EFFECT_TOOL: dict[str, str] = {
    "send_message": "email.send",
    "confirm_interview": "calendar.create_event",
    "release_offer": "offer.release",
}


def payload_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


@dataclass
class Instruction:
    kind: str  # "agent" | "continue"
    run_id: str = ""
    org_id: str = ""
    node_name: str = ""
    agent_key: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    step_id: str = ""
    attempt: int = 1
    idempotency_key: str = ""
    node: Node | None = None


class Orchestrator:
    def __init__(
        self,
        *,
        db: Database,
        definitions: DefinitionRegistry,
        integrations: IntegrationRegistry,
        flags: FlagService,
        policies: PolicyEngine,
        clock: Clock,
        settings: Settings,
        max_nodes_per_tick: int = 40,
    ) -> None:
        self.db = db
        self.definitions = definitions
        self.integrations = integrations
        self.flags = flags
        self.policies = policies
        self.clock = clock
        self.settings = settings
        self._max_nodes = max_nodes_per_tick

    # ------------------------------------------------------------------ lifecycle

    def start(
        self,
        *,
        org_id: str,
        definition_key: str,
        subject_type: str,
        subject_id: str,
        context: dict[str, Any] | None = None,
        budget: dict[str, Any] | None = None,
        version: int | None = None,
        parent_run_id: str | None = None,
    ) -> WorkflowRun:
        definition = self.definitions.get(definition_key, version)
        with self.db.session() as s:
            existing = s.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.org_id == org_id,
                    WorkflowRun.definition_key == definition_key,
                    WorkflowRun.subject_type == subject_type,
                    WorkflowRun.subject_id == subject_id,
                    WorkflowRun.status.notin_([s_ for s_ in TERMINAL_RUN_STATUSES]),
                )
            )
            if existing is not None:
                return existing
            run = WorkflowRun(
                id=new_id("run"),
                org_id=org_id,
                definition_key=definition.key,
                definition_version=definition.version,
                subject_type=subject_type,
                subject_id=subject_id,
                parent_run_id=parent_run_id,
                status=RunStatus.CREATED,
                current_node=definition.start,
                context=context or {},
                budget=budget
                or {
                    "max_tokens": self.settings.llm.budget_tokens_per_run,
                    "max_cost_usd": self.settings.llm.budget_usd_per_run,
                    "max_wall_seconds": 3600,
                },
                usage={"tokens": 0, "cost_usd": 0.0, "steps": 0, "retries": 0},
                next_run_at=self.clock.now(),
            )
            s.add(run)
            s.flush()
            self._emit(s, run, "run.created", {"definition": definition.key, "version": definition.version,
                                               "subject": subject_id})
            s.flush()
            return run

    def tick(self, run_id: str, owner: str | None = None) -> str:
        """Advance a run under a lease so two processes cannot execute it concurrently."""
        claimed_here = False
        lease_owner = owner
        if lease_owner is None:
            lease_owner = f"tick-{uuid.uuid4().hex[:10]}"
            now = self.clock.now()
            with self.db.session() as s:
                result = s.execute(
                    update(WorkflowRun)
                    .where(
                        WorkflowRun.id == run_id,
                        or_(
                            WorkflowRun.lock_owner.is_(None),
                            WorkflowRun.lock_expires_at.is_(None),
                            WorkflowRun.lock_expires_at < now,
                        ),
                    )
                    .values(lock_owner=lease_owner, lock_expires_at=now + timedelta(seconds=60))
                )
                claimed_here = bool(result.rowcount)
            if not claimed_here:
                return self._status(run_id)
        try:
            for _ in range(self._max_nodes):
                instruction = self._plan(run_id)
                if instruction is None:
                    break
                if instruction.kind == "agent":
                    self._execute(instruction)
            return self._status(run_id)
        finally:
            if claimed_here:
                with self.db.session() as s:
                    s.execute(
                        update(WorkflowRun)
                        .where(WorkflowRun.id == run_id, WorkflowRun.lock_owner == lease_owner)
                        .values(lock_owner=None, lock_expires_at=None)
                    )

    def run_to_completion(self, run_id: str, *, max_ticks: int = 200) -> str:
        status = self._status(run_id)
        for _ in range(max_ticks):
            status = self.tick(run_id)
            if status in TERMINAL_RUN_STATUSES or status in (
                RunStatus.WAITING_APPROVAL,
                RunStatus.WAITING_SIGNAL,
                RunStatus.WAITING_CHILDREN,
                RunStatus.PAUSED_BUDGET,
            ):
                return status
        return status

    def cancel(self, run_id: str, reason: str = "", actor: str = "system") -> WorkflowRun:
        with self.db.session() as s:
            run = s.get(WorkflowRun, run_id)
            if run is None:
                raise NotFound("run not found")
            if run.status in TERMINAL_RUN_STATUSES:
                return run
            self._transition(run, RunStatus.CANCELLED)
            run.finished_at = self.clock.now()
            self._emit(s, run, "run.cancelled", {"reason": reason}, actor=actor)
            s.flush()
            return run

    # ------------------------------------------------------------------ planning

    def _plan(self, run_id: str) -> Instruction | None:
        with self.db.session() as s:
            run = s.get(WorkflowRun, run_id)
            if run is None:
                raise NotFound("run not found")
            if run.status in TERMINAL_RUN_STATUSES:
                return None
            definition = self.definitions.get(run.definition_key, run.definition_version)
            now = self.clock.now()

            if run.status == RunStatus.WAITING_APPROVAL:
                return None
            if run.status == RunStatus.PAUSED_BUDGET:
                return None
            if run.status == RunStatus.WAITING_SIGNAL:
                if run.next_run_at and run.next_run_at <= now:
                    node = definition.nodes[run.current_node or definition.start]
                    self._advance(s, run, node.on_timeout, "signal.timeout")
                    return Instruction("continue")
                return None
            if run.status == RunStatus.WAITING_CHILDREN:
                node = definition.nodes[run.current_node or definition.start]
                pending = self._count_pending_children(s, run)
                if pending == 0:
                    self._advance(s, run, node.on_complete or node.on_timeout, "children.completed")
                    return Instruction("continue")
                if run.next_run_at and run.next_run_at <= now and node.on_timeout:
                    self._advance(s, run, node.on_timeout, "children.timeout")
                    return Instruction("continue")
                run.next_run_at = now + timedelta(seconds=3)
                return None
            if run.status == RunStatus.CREATED:
                run.status = RunStatus.RUNNING
                run.started_at = now
                self._emit(s, run, "run.started", {})

            node = definition.nodes.get(run.current_node or "")
            if node is None:
                self._fail_run(s, run, {"kind": "configuration", "message": f"node '{run.current_node}' missing"})
                return None

            if node.when is not None and not node.when.evaluate(run.context or {}):
                self._emit(s, run, "node.skipped", {"node": run.current_node, "reason": "when=false"})
                self._advance(s, run, node.next, "node.skipped")
                return Instruction("continue")

            if node.type == "end":
                self._finish(s, run, node.outcome)
                return None

            if node.type == "gate":
                return self._plan_gate(s, run, node, definition)

            if node.type == "router":
                target = self._route(node, run.context or {})
                self._emit(
                    s, run, "node.routed", {"node": run.current_node, "next": target}
                )
                self._advance(s, run, target, "router")
                return Instruction("continue")

            if node.type == "join":
                self._advance(s, run, node.on_complete, "join.start")
                return Instruction("continue")

            if node.type == "signal":
                run.status = RunStatus.WAITING_SIGNAL
                run.waiting_for = node.signal
                run.next_run_at = now + timedelta(minutes=node.timeout_minutes or 2880)
                self._emit(
                    s, run, "signal.waiting", {"signal": node.signal, "timeout_at": run.next_run_at.isoformat()}
                )
                s.flush()
                return None

            if node.type == "fanout":
                self._fanout(s, run, node, definition)
                return Instruction("continue")

            if node.type == "agent":
                return self._plan_agent(s, run, node, definition)

            raise ConfigurationError(f"unsupported node type {node.type}")

    def _plan_gate(
        self, s: Session, run: WorkflowRun, node: Node, definition: WorkflowDefinition
    ) -> Instruction | None:
        spec = node.approval
        assert spec is not None
        if spec.skip_when_flag and self.flags.is_enabled(spec.skip_when_flag, org_id=run.org_id, session=s):
            self._emit(s, run, "gate.skipped", {"node": run.current_node, "flag": spec.skip_when_flag})
            self._advance(s, run, node.on_approve, "gate.skipped")
            return Instruction("continue")

        payload = self._gate_payload(s, run, node)
        approval = Approval(
            id=new_id("apr"),
            org_id=run.org_id,
            run_id=run.id,
            kind=spec.kind,
            title=spec.title or f"{spec.kind} approval",
            required_role=spec.role,
            status=ApprovalStatus.PENDING,
            payload=payload,
            payload_hash=payload_hash(payload),
            entity_type=run.subject_type,
            entity_id=run.subject_id,
            due_at=self.clock.now() + timedelta(hours=spec.sla_hours),
        )
        s.add(approval)
        s.flush()
        visits = int(
            s.scalar(
                select(func.count())
                .select_from(WorkflowStep)
                .where(WorkflowStep.run_id == run.id, WorkflowStep.node == run.current_node)
            )
            or 0
        )
        step = WorkflowStep(
            id=new_id("stp"),
            org_id=run.org_id,
            run_id=run.id,
            seq=self._next_step_seq(s, run.id),
            node=run.current_node or "",
            node_type="gate",
            attempt=1,
            status=StepStatus.WAITING,
            idempotency_key=hashlib.sha256(
                f"{run.id}|{run.current_node}|gate|{visits}".encode()
            ).hexdigest(),
            input={"approval_kind": spec.kind},
            output={"approval_id": approval.id},
        )
        s.add(step)
        run.status = RunStatus.WAITING_APPROVAL
        run.awaiting_approval_id = approval.id
        run.next_run_at = self.clock.now() + timedelta(hours=spec.sla_hours)
        self._emit(
            s, run, "approval.requested",
            {"approval_id": approval.id, "kind": spec.kind, "role": spec.role},
        )
        s.flush()
        return None

    def _plan_agent(
        self, s: Session, run: WorkflowRun, node: Node, definition: WorkflowDefinition
    ) -> Instruction | None:
        agent_key = node.agent or ""
        if not agent_key:
            raise ConfigurationError(f"{run.current_node}: agent node without agent key")

        epoch = int((run.context or {}).get("epoch", 1))
        previous = s.scalars(
            select(WorkflowStep)
            .where(
                WorkflowStep.run_id == run.id,
                WorkflowStep.node == run.current_node,
                WorkflowStep.epoch == epoch,
            )
            .order_by(WorkflowStep.attempt.desc())
        ).first()

        if previous is not None and previous.status == StepStatus.COMMITTED:
            self._advance(s, run, node.next, "already-committed")
            return Instruction("continue")

        attempt = (previous.attempt + 1) if previous is not None else 1
        if previous is not None and previous.status == StepStatus.FAILED:
            if run.next_run_at and run.next_run_at > self.clock.now():
                return None  # backoff in progress; scheduler will come back
            if attempt > self.settings.scheduler.max_attempts:
                self._fail_run(
                    s, run,
                    {"kind": "retry_exhausted", "message": f"node {run.current_node} exhausted retries",
                     "step_id": previous.id},
                )
                return None

        if not self._budget_ok(s, run):
            run.status = RunStatus.PAUSED_BUDGET
            run.next_run_at = self.clock.now() + timedelta(minutes=5)
            self._emit(s, run, "budget.exceeded", {"usage": run.usage, "budget": run.budget})
            s.flush()
            return None

        payload = self._build_payload(s, run, node, agent_key)
        idem = hashlib.sha256(f"{run.id}|{run.current_node}|{epoch}|{attempt}".encode()).hexdigest()

        existing_step = s.scalar(select(WorkflowStep).where(WorkflowStep.idempotency_key == idem))
        if existing_step is not None:
            if existing_step.status == StepStatus.COMMITTED:
                self._advance(s, run, node.next, "already-committed")
                return Instruction("continue")
            # A previous attempt left the row behind (crash / concurrent claim): execute against it.
            self._emit(
                s, run, "step.reused",
                {"node": run.current_node, "attempt": attempt, "status": str(existing_step.status)},
            )
            return Instruction(
                kind="agent",
                run_id=run.id,
                org_id=run.org_id,
                node_name=run.current_node or "",
                agent_key=agent_key,
                payload=payload,
                step_id=existing_step.id,
                attempt=attempt,
                idempotency_key=idem,
                node=node,
            )

        step = WorkflowStep(
            id=new_id("stp"),
            org_id=run.org_id,
            run_id=run.id,
            seq=self._next_step_seq(s, run.id),
            node=run.current_node or "",
            node_type="agent",
            agent=agent_key,
            epoch=epoch,
            attempt=attempt,
            status=StepStatus.RUNNING,
            idempotency_key=idem,
            input=payload,
        )
        s.add(step)
        run.attempts = attempt
        s.flush()
        self._emit(
            s, run, "step.started", {"node": run.current_node, "agent": agent_key, "attempt": attempt}
        )
        return Instruction(
            kind="agent",
            run_id=run.id,
            org_id=run.org_id,
            node_name=run.current_node or "",
            agent_key=agent_key,
            payload=payload,
            step_id=step.id,
            attempt=attempt,
            idempotency_key=idem,
            node=node,
        )

    # ------------------------------------------------------------------ execution

    def _execute(self, instr: Instruction) -> None:
        started = self.clock.now()
        with self.db.session() as s:
            run = s.get(WorkflowRun, instr.run_id)
            if run is None or run.status != RunStatus.RUNNING:
                return
            granted = self._granted_tools(s, run)
            org_id = run.org_id

        ctx = AgentContext(
            org_id=org_id,
            run_id=instr.run_id,
            step_id=instr.step_id,
            agent_key=instr.agent_key,
            clock=self.clock,
            flags=self.flags,
            settings=self.settings,
            policy=self.policies,
            llm=self.integrations.llm,
            sources=self.integrations.available_sources(org_id=org_id),
            messaging={c: self.integrations.messaging(c) for c in ("email", "whatsapp")},
            calendar=self.integrations.calendar,
            approvals_granted=granted,
            trace_id=trace_id_var.get(),
        )
        try:
            agent = build_agent(instr.agent_key, ctx)
            result, tools = agent.run(instr.payload)
        except StepError as exc:
            self._fail_step(instr, exc)
            return
        except Exception as exc:  # noqa: BLE001
            self._fail_step(instr, StepError(f"{type(exc).__name__}: {exc}", kind="terminal"))
            return
        self._commit(instr, result, tools, started)

    def _commit(self, instr: Instruction, result: Any, tools: list[Any], started: datetime) -> None:
        with self.db.session() as s:
            run = s.get(WorkflowRun, instr.run_id)
            step = s.get(WorkflowStep, instr.step_id)
            if run is None or step is None:
                return
            if step.status == StepStatus.COMMITTED:
                return
            step.status = StepStatus.RUNNING
            definition = self.definitions.get(run.definition_key, run.definition_version)
            node = definition.nodes[instr.node_name]

            effect_results: list[tuple[str, dict[str, Any]]] = []
            try:
                for index, effect in enumerate(result.effects):
                    out = self._apply_effect(s, run, step, effect, index)
                    effect_results.append((effect.kind, out))
            except StepError as exc:
                s.rollback()
                self._fail_step(instr, exc)
                return
            except Exception as exc:  # noqa: BLE001
                s.rollback()
                self._fail_step(instr, StepError(f"effect failed: {exc}", kind="transient"))
                return

            output = result.model_dump(exclude={"effects"})
            now = self.clock.now()
            step.output = output
            step.status = StepStatus.COMMITTED
            step.finished_at = now
            step.duration_ms = int((now - started).total_seconds() * 1000)
            step.tokens = int(result.usage_tokens or 0)
            step.cost_usd = float(result.usage_cost_usd or 0.0)

            context = deepcopy(run.context or {})
            context.setdefault("steps", {})[instr.node_name] = output
            for kind, out in effect_results:
                context.setdefault("effect_results", {}).setdefault(kind, []).append(out)
            run.context = context
            run.usage = {
                "tokens": int((run.usage or {}).get("tokens", 0)) + step.tokens,
                "cost_usd": round(float((run.usage or {}).get("cost_usd", 0.0)) + step.cost_usd, 6),
                "steps": int((run.usage or {}).get("steps", 0)) + 1,
                "retries": int((run.usage or {}).get("retries", 0)),
            }
            for call_index, call in enumerate(tools):
                s.add(
                    ToolInvocation(
                        id=new_id("tool"),
                        org_id=run.org_id,
                        run_id=run.id,
                        step_id=step.id,
                        tool=call.tool,
                        agent=instr.agent_key,
                        status=call.status,
                        idempotency_key=f"{step.id}:{call.tool}:{call_index}",
                        request=call.request,
                        response=call.response,
                        cost_usd=call.cost_usd,
                    )
                )
            self._emit(
                s, run, "step.succeeded",
                {
                    "node": instr.node_name,
                    "agent": instr.agent_key,
                    "attempt": instr.attempt,
                    "duration_ms": step.duration_ms,
                    "effects": [k for k, _ in effect_results],
                },
            )
            self._advance(s, run, node.next, "step.committed")
            s.flush()

    def _fail_step(self, instr: Instruction, exc: StepError) -> None:
        with self.db.session() as s:
            run = s.get(WorkflowRun, instr.run_id)
            step = s.get(WorkflowStep, instr.step_id)
            if run is None or step is None:
                return
            now = self.clock.now()
            step.status = StepStatus.FAILED
            step.error = {"kind": exc.kind, "message": exc.message, "details": exc.details}
            step.finished_at = now
            step.duration_ms = int((now - step.started_at).total_seconds() * 1000)
            retryable = exc.retryable and instr.attempt < self.settings.scheduler.max_attempts
            if retryable:
                delay = self.settings.scheduler.backoff_base_seconds * (2 ** (instr.attempt - 1))
                run.next_run_at = now + timedelta(seconds=delay)
                run.usage = {**(run.usage or {}), "retries": int((run.usage or {}).get("retries", 0)) + 1}
                self._emit(
                    s, run, "step.retrying",
                    {"node": instr.node_name, "attempt": instr.attempt, "delay_s": delay,
                     "error": exc.message},
                )
            else:
                self._fail_run(s, run, {"kind": exc.kind, "message": exc.message, "step_id": step.id})
                self._emit(
                    s, run, "step.failed",
                    {"node": instr.node_name, "attempt": instr.attempt, "error": exc.message},
                )
            s.flush()

    # ------------------------------------------------------------------ effects

    def _apply_effect(
        self, s: Session, run: WorkflowRun, step: WorkflowStep, effect: Any, index: int
    ) -> dict[str, Any]:
        key = f"{step.id}:{index}:{effect.kind}"
        existing = s.scalar(select(ToolInvocation).where(ToolInvocation.idempotency_key == key))
        if existing is not None:
            return existing.response
        handler = getattr(self, f"_effect_{effect.kind}", None)
        if handler is None:
            raise StepError(f"unknown effect '{effect.kind}'", kind="configuration")
        tool = EFFECT_TOOL.get(effect.kind)
        if tool and step.agent:
            decision = self.policies.check(
                step.agent or "system",
                tool,
                org_id=run.org_id,
                session=s,
                approvals_granted=self._granted_tools(s, run),
            )
            if not decision.allowed:
                raise StepError(decision.reason, kind="policy")
        response = handler(s, run, effect.payload) or {}
        s.add(
            ToolInvocation(
                id=new_id("tool"),
                org_id=run.org_id,
                run_id=run.id,
                step_id=step.id,
                tool=f"effect.{effect.kind}",
                agent=step.agent or "engine",
                status="ok",
                idempotency_key=key,
                request=effect.payload,
                response=response,
            )
        )
        s.flush()
        return response

    def _effect_update_requisition(self, s: Session, run: WorkflowRun, payload: dict[str, Any]) -> dict[str, Any]:
        req = s.get(Requisition, payload["requisition_id"])
        if req is None:
            raise StepError("requisition not found", kind="validation")
        if "parsed" in payload:
            req.parsed = payload["parsed"]
            req.skills = [
                {"skill": skill, "kind": "required"} for skill in payload["parsed"].get("must_have", [])
            ] + [{"skill": skill, "kind": "preferred"} for skill in payload["parsed"].get("nice_to_have", [])]
        if "criteria" in payload:
            req.criteria = payload["criteria"]
        if "jd" in payload:
            req.jd = payload["jd"]
        return {"requisition_id": req.id}

    def _effect_source_candidate(self, s: Session, run: WorkflowRun, payload: dict[str, Any]) -> dict[str, Any]:
        from hiring.core.security import email_fingerprint

        data = payload["candidate"]
        email = (data.get("email") or "").lower().strip()
        if not email:
            raise StepError("sourced candidate without email", kind="validation")
        fingerprint = email_fingerprint(email)
        candidate = s.scalar(
            select(Candidate).where(Candidate.org_id == run.org_id, Candidate.email_hash == fingerprint)
        )
        if candidate is None:
            from hiring.core.security import FieldCipher

            cipher = FieldCipher(self.settings.security.field_key)
            candidate = Candidate(
                id=new_id("cand"),
                org_id=run.org_id,
                full_name=data.get("full_name", ""),
                email_enc=cipher.encrypt(email),
                email_hash=fingerprint,
                phone_enc=cipher.encrypt(data.get("phone") or None),
                location=data.get("location", ""),
                current_title=data.get("current_title", ""),
                current_employer=data.get("current_employer", ""),
                total_experience=float(data.get("total_experience") or 0),
                relevant_experience=float(data.get("relevant_experience") or 0),
                notice_days=int(data.get("notice_days") or 30),
                current_ctc=data.get("current_ctc"),
                expected_ctc=data.get("expected_ctc"),
                skills=list(data.get("skills") or []),
                domains=list(data.get("domains") or []),
                education=list(data.get("education") or []),
                profile={"meta": data.get("meta") or {}, "seniority": (data.get("meta") or {}).get("seniority")},
                consent=data.get("consent") or {},
                created_by="sourcing-agent",
            )
            s.add(candidate)
            s.flush()
            s.add(
                Resume(
                    id=new_id("res"),
                    org_id=run.org_id,
                    candidate_id=candidate.id,
                    filename=f"{data.get('full_name', 'resume').replace(' ', '_')}.txt",
                    mime="text/plain",
                    storage_key=f"sim/{candidate.id}.txt",
                    checksum=hashlib.sha256((data.get("resume_text") or "").encode()).hexdigest(),
                    text=data.get("resume_text") or "",
                )
            )

        existing_source = s.scalar(
            select(CandidateSource).where(
                CandidateSource.candidate_id == candidate.id,
                CandidateSource.channel == payload.get("channel", "internal"),
                CandidateSource.external_id == payload.get("external_id", ""),
            )
        )
        if existing_source is None:
            s.add(
                CandidateSource(
                    id=new_id("src"),
                    org_id=run.org_id,
                    candidate_id=candidate.id,
                    channel=payload.get("channel", "internal"),
                    external_id=payload.get("external_id", ""),
                    provenance={"retrieved_at": payload.get("retrieved_at"), "broadened": payload.get("broadened", False)},
                    cost=float(payload.get("cost_usd") or 0.0),
                )
            )
        application = s.scalar(
            select(Application).where(
                Application.requisition_id == payload["requisition_id"],
                Application.candidate_id == candidate.id,
            )
        )
        if application is None:
            application = Application(
                id=new_id("app"),
                org_id=run.org_id,
                requisition_id=payload["requisition_id"],
                candidate_id=candidate.id,
                stage="sourced",
                owner_id=None,
            )
            s.add(application)
            s.flush()

        connector = s.get(SourceConnector, (run.org_id, payload.get("channel", "internal")))
        if connector is not None:
            connector.used_today += 1
            connector.last_sync_at = self.clock.now()

        return {
            "candidate_id": candidate.id,
            "application_id": application.id,
            "external_id": payload.get("external_id", ""),
            "channel": payload.get("channel", "internal"),
        }

    def _effect_record_parse(self, s: Session, run: WorkflowRun, payload: dict[str, Any]) -> dict[str, Any]:
        application = s.get(Application, payload["application_id"])
        candidate = s.get(Candidate, payload["candidate_id"])
        if application is None or candidate is None:
            raise StepError("application/candidate missing for parse", kind="validation")
        parsed = payload["parsed"]
        application.parse = {**parsed, "confidence": payload.get("confidence", 0)}
        if application.stage == "sourced":
            application.stage = "parsed"
        candidate.skills = sorted(set(candidate.skills or []) | set(parsed.get("skills") or []))
        candidate.domains = sorted(set(candidate.domains or []) | set(parsed.get("domains") or []))
        if parsed.get("total_experience"):
            candidate.total_experience = float(parsed["total_experience"])
        return {"application_id": application.id}

    def _effect_record_match(self, s: Session, run: WorkflowRun, payload: dict[str, Any]) -> dict[str, Any]:
        application = s.get(Application, payload["application_id"])
        if application is None:
            raise StepError("application missing for match", kind="validation")
        application.match_score = float(payload["score"])
        application.match = payload
        if application.stage in ("sourced", "parsed"):
            application.stage = "matched"
        application.stage_changed_at = self.clock.now()
        return {"application_id": application.id, "score": payload["score"]}

    def _effect_record_screening(self, s: Session, run: WorkflowRun, payload: dict[str, Any]) -> dict[str, Any]:
        application = s.get(Application, payload["application_id"])
        if application is None:
            raise StepError("application missing for screening", kind="validation")
        application.screening = payload
        if payload.get("passed") and application.stage in ("matched", "parsed", "sourced"):
            application.stage = "screened"
        elif not payload.get("passed"):
            application.stage = "rejected"
            application.rejection_reason = ", ".join(payload.get("flags") or [])[:250]
        application.stage_changed_at = self.clock.now()
        return {"application_id": application.id, "passed": payload.get("passed")}

    def _effect_update_stage(self, s: Session, run: WorkflowRun, payload: dict[str, Any]) -> dict[str, Any]:
        application = s.get(Application, payload["application_id"])
        if application is None:
            raise StepError("application missing", kind="validation")
        stage = payload.get("stage")
        if stage:
            application.stage = stage
            application.stage_changed_at = self.clock.now()
        if stage == "hired":
            requisition = s.get(Requisition, application.requisition_id)
            if requisition is not None and requisition.positions:
                hired = int(
                    s.scalar(
                        select(func.count())
                        .select_from(Application)
                        .where(
                            Application.requisition_id == requisition.id,
                            Application.stage == "hired",
                        )
                    )
                    or 0
                )
                if hired >= requisition.positions:
                    requisition.status = "closed"
        if payload.get("intent"):
            application.outcome = {
                **(application.outcome or {}),
                "intent": payload["intent"],
                "notice_days": payload.get("notice_days"),
                "expected_ctc": payload.get("expected_ctc"),
            }
        return {"application_id": application.id, "stage": application.stage}

    def _effect_draft_offer(self, s: Session, run: WorkflowRun, payload: dict[str, Any]) -> dict[str, Any]:
        application = s.get(Application, payload["application_id"])
        if application is None:
            raise StepError("application missing for offer draft", kind="validation")
        offer = s.scalar(select(Offer).where(Offer.application_id == application.id))
        if offer is None:
            offer = Offer(id=new_id("off"), org_id=run.org_id, application_id=application.id)
            s.add(offer)
        offer.ctc = int(payload.get("ctc") or 0)
        offer.breakup = payload.get("breakup") or {}
        offer.letter = payload.get("letter") or ""
        offer.status = "pending_approval"
        application.stage = "offer"
        application.stage_changed_at = self.clock.now()
        s.flush()
        return {"offer_id": offer.id, "ctc": offer.ctc}

    def _effect_draft_message(self, s: Session, run: WorkflowRun, payload: dict[str, Any]) -> dict[str, Any]:
        existing = s.scalar(
            select(Communication).where(
                Communication.application_id == payload["application_id"],
                Communication.idempotency_key == f"draft:{run.id}:{payload['application_id']}",
            )
        )
        if existing is not None:
            return {"communication_id": existing.id}
        communication = Communication(
            id=new_id("com"),
            org_id=run.org_id,
            application_id=payload["application_id"],
            candidate_id=payload.get("candidate_id") or "",
            channel=payload.get("channel", "email"),
            direction="outbound",
            subject=payload.get("subject", ""),
            body=payload.get("body", ""),
            status="draft",
            idempotency_key=f"draft:{run.id}:{payload['application_id']}",
            meta={"requisition_id": payload.get("requisition_id")},
        )
        s.add(communication)
        s.flush()
        return {
            "communication_id": communication.id,
            "application_id": payload["application_id"],
            "candidate_id": communication.candidate_id,
            "channel": communication.channel,
            "subject": communication.subject,
            "body": communication.body,
        }

    def _effect_send_message(self, s: Session, run: WorkflowRun, payload: dict[str, Any]) -> dict[str, Any]:
        from hiring.core.security import FieldCipher

        application = s.get(Application, payload["application_id"])
        if application is None:
            raise StepError("application missing for send", kind="validation")
        candidate = s.get(Candidate, application.candidate_id)
        if candidate is None:
            raise StepError("candidate missing for send", kind="validation")
        email = FieldCipher(self.settings.security.field_key).decrypt(candidate.email_enc)
        if not email:
            raise StepError("candidate has no email", kind="validation")
        if (candidate.consent or {}).get("opted_out"):
            raise StepError("candidate opted out; send blocked", kind="policy")

        channel = payload.get("channel", "email")
        port = self.integrations.messaging(channel)
        key = f"{run.id}:{application.id}:{channel}"
        result = port.send(
            to=email, subject=payload.get("subject", ""), body=payload.get("body", ""),
            idempotency_key=key, meta={"run_id": run.id},
        )
        communication = s.scalar(
            select(Communication).where(
                Communication.application_id == application.id,
                Communication.status == "draft",
                Communication.idempotency_key == f"draft:{run.id}:{application.id}",
            )
        )
        if communication is None:
            communication = Communication(
                id=new_id("com"),
                org_id=run.org_id,
                application_id=application.id,
                candidate_id=candidate.id,
                channel=channel,
                direction="outbound",
                idempotency_key=f"send:{key}",
            )
            s.add(communication)
        communication.subject = payload.get("subject", "") or communication.subject
        communication.body = payload.get("body", "") or communication.body
        communication.status = "sent" if result.status == "delivered" else "failed"
        communication.provider_id = result.provider_id
        communication.sent_at = self.clock.now()
        communication.meta = {"verified": bool(result.provider_id)}
        application.stage = "contacted"
        application.stage_changed_at = self.clock.now()
        s.flush()
        return {"communication_id": communication.id, "provider_id": result.provider_id, "status": result.status}

    def _effect_schedule_interview(self, s: Session, run: WorkflowRun, payload: dict[str, Any]) -> dict[str, Any]:
        application = s.get(Application, payload["application_id"])
        if application is None:
            raise StepError("application missing for scheduling", kind="validation")
        interview = Interview(
            id=new_id("int"),
            org_id=run.org_id,
            application_id=application.id,
            round_no=1,
            mode=payload.get("mode", "video"),
            starts_at=datetime.fromisoformat(payload["starts_at"]),
            ends_at=datetime.fromisoformat(payload["ends_at"]),
            interviewer_ids=payload.get("interviewer_ids", []),
            status="proposed",
            feedback={},
        )
        s.add(interview)
        application.stage = "interview"
        application.stage_changed_at = self.clock.now()
        s.flush()
        return {"interview_id": interview.id, "starts_at": interview.starts_at.isoformat()}

    # ------------------------------------------------------------------ approvals

    def apply_decision(
        self,
        approval_id: str,
        *,
        approved: bool,
        actor_id: str,
        note: str = "",
        decision: dict[str, Any] | None = None,
    ) -> str:
        decision = decision or {}
        with self.db.session() as s:
            approval = s.get(Approval, approval_id)
            if approval is None:
                raise NotFound("approval not found")
            if approval.status not in (ApprovalStatus.PENDING, ApprovalStatus.ESCALATED):
                raise InvalidTransition(f"approval already {approval.status}")
            approval.status = ApprovalStatus.APPROVED if approved else ApprovalStatus.REJECTED
            approval.decided_by = actor_id
            approval.decided_at = self.clock.now()
            approval.decision_note = note
            approval.decision = decision
            run = s.get(WorkflowRun, approval.run_id) if approval.run_id else None
            if run is None:
                s.flush()
                return approval.status

            definition = self.definitions.get(run.definition_key, run.definition_version)
            node = definition.nodes[run.current_node or definition.start]
            gate_step = s.scalar(
                select(WorkflowStep)
                .where(
                    WorkflowStep.run_id == run.id,
                    WorkflowStep.node == run.current_node,
                    WorkflowStep.node_type == "gate",
                    WorkflowStep.status == StepStatus.WAITING,
                )
                .order_by(WorkflowStep.seq.desc())
            )
            if gate_step is not None:
                gate_step.status = StepStatus.COMMITTED if approved else StepStatus.FAILED
                gate_step.finished_at = self.clock.now()
                gate_step.output = {**gate_step.output, "approved": approved, "note": note}
            if approved:
                self._apply_approval_side_effects(s, run, node, approval, decision)
                target = node.on_approve
            else:
                self._apply_rejection_side_effects(s, run, node, approval, note)
                target = node.on_reject
                context = deepcopy(run.context or {})
                context["epoch"] = int(context.get("epoch", 1)) + 1
                run.context = context
            run.status = RunStatus.RUNNING
            run.awaiting_approval_id = None
            run.next_run_at = self.clock.now()
            self._emit(
                s, run, "approval.decided",
                {"approval_id": approval.id, "approved": approved, "actor": actor_id, "note": note},
            )
            self._advance(s, run, target, "approval.decided")
            s.flush()
        return self.tick(approval.run_id or "")

    def _apply_approval_side_effects(
        self, s: Session, run: WorkflowRun, node: Node, approval: Approval, decision: dict[str, Any]
    ) -> None:
        kind = approval.kind
        context = deepcopy(run.context or {})
        if kind == "shortlist_approval":
            shortlist = resolve_path(context, "steps.shortlist.shortlist") or []
            selected_ids = decision.get("selected") or [a["application_id"] for a in shortlist]
            selected = [a for a in shortlist if a["application_id"] in selected_ids]
            for entry in selected:
                app = s.get(Application, entry["application_id"])
                if app is not None:
                    app.shortlisted = True
                    app.stage = "approved"
                    app.stage_changed_at = self.clock.now()
            context["approved_application_ids"] = [a["application_id"] for a in selected]
            context["approved_applications"] = selected
            run.context = context
        elif kind == "interview_confirm":
            self._confirm_interview(s, run, decision)
        elif kind == "offer_approval":
            self._release_offer(s, run, decision)
        s.flush()

    def _apply_rejection_side_effects(
        self, s: Session, run: WorkflowRun, node: Node, approval: Approval, note: str
    ) -> None:
        if approval.kind == "offer_approval":
            application = s.get(Application, run.subject_id) if run.subject_type == "application" else None
            if application is not None:
                offer = s.scalar(select(Offer).where(Offer.application_id == application.id))
                if offer is not None:
                    offer.status = "withdrawn"
        self._emit(s, run, "approval.rejected", {"approval_id": approval.id, "note": note})

    def _confirm_interview(self, s: Session, run: WorkflowRun, decision: dict[str, Any]) -> None:
        from hiring.core.security import FieldCipher

        application = s.get(Application, run.subject_id) if run.subject_type == "application" else None
        if application is None:
            return
        interview = s.scalar(
            select(Interview).where(Interview.application_id == application.id).order_by(Interview.created_at.desc())
        )
        if interview is None:
            return
        starts_at = interview.starts_at
        if decision.get("starts_at"):
            starts_at = datetime.fromisoformat(decision["starts_at"])
            interview.starts_at = starts_at
            interview.ends_at = starts_at + (interview.ends_at - interview.starts_at)
        candidate = s.get(Candidate, application.candidate_id)
        email = FieldCipher(self.settings.security.field_key).decrypt(candidate.email_enc) if candidate else None
        slot = type("Slot", (), {"starts_at": interview.starts_at, "ends_at": interview.ends_at})()
        event = self.integrations.calendar.create_event(
            slot=slot,  # type: ignore[arg-type]
            title="Interview",
            attendee_emails=[email] if email else [],
            idempotency_key=f"interview:{interview.id}",
        )
        interview.status = "scheduled"
        interview.meeting_link = event.get("meeting_link", "")
        if email:
            self.integrations.messaging("email").send(
                to=email,
                subject="Interview confirmed",
                body=f"Your interview is confirmed for {interview.starts_at:%d %b %Y %H:%M} UTC.\n"
                f"Join link: {interview.meeting_link}",
                idempotency_key=f"invite:{interview.id}",
            )

    def _release_offer(self, s: Session, run: WorkflowRun, decision: dict[str, Any]) -> None:
        from hiring.core.security import FieldCipher

        application = s.get(Application, run.subject_id) if run.subject_type == "application" else None
        if application is None:
            return
        offer = s.scalar(select(Offer).where(Offer.application_id == application.id))
        if offer is None:
            return
        candidate = s.get(Candidate, application.candidate_id)
        email = FieldCipher(self.settings.security.field_key).decrypt(candidate.email_enc) if candidate else None
        if offer.status in ("draft", "pending_approval", "approved"):
            offer.status = "released"
            offer.released_at = self.clock.now()
        if email:
            self.integrations.messaging("email").send(
                to=email,
                subject="Offer of employment",
                body=decision.get("letter") or offer.letter or "Please find your offer letter attached.",
                idempotency_key=f"offer:{offer.id}",
            )

    # ------------------------------------------------------------------ signals

    def signal(self, run_id: str, *, signal: str, payload: dict[str, Any]) -> str:
        with self.db.session() as s:
            run = s.get(WorkflowRun, run_id)
            if run is None:
                raise NotFound("run not found")
            if run.status != RunStatus.WAITING_SIGNAL:
                raise InvalidTransition(f"run is {run.status}, not waiting for a signal")
            definition = self.definitions.get(run.definition_key, run.definition_version)
            node = definition.nodes[run.current_node or definition.start]
            if node.signal and node.signal != signal:
                raise InvalidTransition(f"run is waiting for '{node.signal}', got '{signal}'")
            context = deepcopy(run.context or {})
            context["signal"] = payload
            run.context = context
            run.status = RunStatus.RUNNING
            run.waiting_for = None
            run.next_run_at = self.clock.now()
            self._emit(s, run, "signal.received", {"signal": signal, "payload": payload})
            self._advance(s, run, node.on_signal, "signal.received")
            s.flush()
        return self.tick(run_id)

    # ------------------------------------------------------------------ helpers

    def _status(self, run_id: str) -> str:
        with self.db.session() as s:
            run = s.get(WorkflowRun, run_id)
            return str(run.status) if run else "missing"

    def _budget_ok(self, s: Session, run: WorkflowRun) -> bool:
        budget = run.budget or {}
        usage = run.usage or {}
        if int(usage.get("tokens", 0)) >= int(budget.get("max_tokens", 60_000)):
            return False
        if float(usage.get("cost_usd", 0.0)) >= float(budget.get("max_cost_usd", 1.0)):
            return False
        if run.started_at:
            elapsed = (self.clock.now() - run.started_at).total_seconds()
            if elapsed > float(budget.get("max_wall_seconds", 3600)):
                return False
        return True

    def _granted_tools(self, s: Session, run: WorkflowRun) -> set[str]:
        approved = s.scalars(
            select(Approval).where(
                Approval.run_id == run.id, Approval.status == ApprovalStatus.APPROVED
            )
        ).all()
        granted: set[str] = set()
        for approval in approved:
            tool = APPROVAL_TO_TOOL.get(approval.kind)
            if tool:
                granted.add(tool)
        return granted

    def _count_pending_children(self, s: Session, run: WorkflowRun) -> int:
        return int(
            s.scalar(
                select(func.count())
                .select_from(WorkflowRun)
                .where(
                    WorkflowRun.parent_run_id == run.id,
                    WorkflowRun.status.notin_(list(TERMINAL_RUN_STATUSES)),
                )
            )
            or 0
        )

    def _fanout(self, s: Session, run: WorkflowRun, node: Node, definition: WorkflowDefinition) -> None:
        items = resolve_path(run.context or {}, node.over or "") or []
        if not isinstance(items, list):
            raise ConfigurationError(f"fanout '{run.current_node}' resolved to {type(items)}")
        step = WorkflowStep(
            id=new_id("stp"),
            org_id=run.org_id,
            run_id=run.id,
            seq=self._next_step_seq(s, run.id),
            node=run.current_node or "",
            node_type="fanout",
            attempt=1,
            status=StepStatus.COMMITTED,
            idempotency_key=hashlib.sha256(
                f"{run.id}|{run.current_node}|fanout".encode()
            ).hexdigest(),
            input={"over": node.over, "items": len(items)},
            started_at=self.clock.now(),
            finished_at=self.clock.now(),
        )
        s.add(step)
        created = 0
        for item in items:
            if isinstance(item, dict):
                subject_id = str(item.get(node.child_key or "id", ""))
            else:
                subject_id = str(item)
            if not subject_id:
                continue
            context = self._child_context(s, run, subject_id)
            self._create_child(s, run, node, subject_id, context)
            created += 1
        step.output = {"children": created, "wait": node.wait}
        self._emit(s, run, "fanout.created", {"node": run.current_node, "children": created,
                                              "wait": node.wait})
        if node.wait:
            run.status = RunStatus.WAITING_CHILDREN
            run.current_node = node.next
            run.next_run_at = self.clock.now() + timedelta(seconds=3)
        else:
            self._advance(s, run, node.next, "fanout.fire_and_forget")
        s.flush()

    def _create_child(
        self,
        s: Session,
        parent: WorkflowRun,
        node: Node,
        subject_id: str,
        context: dict[str, Any],
    ) -> WorkflowRun | None:
        """Child creation inside the parent's transaction (no nested connection)."""
        child_definition = self.definitions.get(node.child_definition or "")
        existing = s.scalar(
            select(WorkflowRun).where(
                WorkflowRun.org_id == parent.org_id,
                WorkflowRun.definition_key == child_definition.key,
                WorkflowRun.subject_type == "application",
                WorkflowRun.subject_id == subject_id,
                WorkflowRun.status.notin_(list(TERMINAL_RUN_STATUSES)),
            )
        )
        if existing is not None:
            return existing
        child = WorkflowRun(
            id=new_id("run"),
            org_id=parent.org_id,
            definition_key=child_definition.key,
            definition_version=child_definition.version,
            subject_type="application",
            subject_id=subject_id,
            parent_run_id=parent.id,
            status=RunStatus.CREATED,
            current_node=child_definition.start,
            context=context,
            budget=parent.budget,
            usage={"tokens": 0, "cost_usd": 0.0, "steps": 0, "retries": 0},
            next_run_at=self.clock.now(),
        )
        s.add(child)
        s.flush()
        self._emit(
            s, child, "run.created",
            {"definition": child_definition.key, "parent": parent.id, "subject": subject_id},
        )
        return child

    def _child_context(self, s: Session, run: WorkflowRun, application_id: str) -> dict[str, Any]:
        application = s.get(Application, application_id)
        if application is None:
            raise ConfigurationError(f"fanout application {application_id} not found")
        candidate = s.get(Candidate, application.candidate_id)
        requisition = s.get(Requisition, application.requisition_id)
        resume = s.scalar(select(Resume).where(Resume.candidate_id == application.candidate_id))
        return {
            "application_id": application.id,
            "candidate_id": application.candidate_id,
            "requisition_id": application.requisition_id,
            "requisition": self._requisition_snapshot(requisition),
            "candidate": self._candidate_snapshot(candidate),
            "resume_text": resume.text if resume else "",
            "parent_run_id": run.id,
        }

    def _plan_gate_payload(self, s: Session, run: WorkflowRun, node: Node) -> dict[str, Any]:
        return self._gate_payload(s, run, node)

    def _gate_payload(self, s: Session, run: WorkflowRun, node: Node) -> dict[str, Any]:
        kind = node.approval.kind if node.approval else ""
        context = run.context or {}
        requisition = s.get(Requisition, run.subject_id) if run.subject_type == "requisition" else None
        base: dict[str, Any] = {"requisition_id": run.subject_id if requisition else None}
        if kind == "jd_approval":
            base.update(
                {
                    "title": requisition.title if requisition else "",
                    "jd": (requisition.jd if requisition else {}),
                    "criteria": (requisition.criteria if requisition else {}),
                }
            )
        elif kind == "shortlist_approval":
            base.update(
                {
                    "candidates": resolve_path(context, "steps.shortlist.shortlist") or [],
                    "require_selection": True,
                    "summary": resolve_path(context, "steps.shortlist.notes") or "",
                }
            )
        elif kind == "outreach_approval":
            base.update({"drafts": resolve_path(context, "steps.outreach_draft.drafts") or []})
        elif kind == "interview_confirm":
            application = s.get(Application, run.subject_id) if run.subject_type == "application" else None
            interview = (
                s.scalar(
                    select(Interview).where(Interview.application_id == application.id).order_by(
                        Interview.created_at.desc()
                    )
                )
                if application
                else None
            )
            base.update(
                {
                    "application_id": application.id if application else None,
                    "candidate_name": (application.candidate_id if application else ""),
                    "interview": {
                        "id": interview.id if interview else None,
                        "starts_at": interview.starts_at.isoformat() if interview else None,
                        "ends_at": interview.ends_at.isoformat() if interview else None,
                        "interviewer_ids": interview.interviewer_ids if interview else [],
                    },
                    "proposed": resolve_path(context, "steps.schedule.proposed") or [],
                }
            )
        elif kind == "hiring_decision":
            base.update(
                {
                    "application_id": run.subject_id,
                    "candidate": context.get("candidate") or {},
                    "requisition_title": (context.get("requisition") or {}).get("title", ""),
                    "feedback": resolve_path(context, "steps.summarize") or {},
                }
            )
        elif kind == "offer_approval":
            application = s.get(Application, run.subject_id) if run.subject_type == "application" else None
            offer = (
                s.scalar(select(Offer).where(Offer.application_id == application.id))
                if application
                else None
            )
            base.update(
                {
                    "application_id": application.id if application else None,
                    "offer_id": offer.id if offer else None,
                    "ctc": offer.ctc if offer else 0,
                    "breakup": offer.breakup if offer else {},
                    "letter": offer.letter if offer else "",
                }
            )
        return base

    def _route(self, node: Node, context: dict[str, Any]) -> str:
        for route in node.routes:
            if route.when.evaluate(context):
                return route.next
        if node.default:
            return node.default
        raise ConfigurationError(f"router '{node.agent or ''}' matched no route and has no default")

    def _advance(self, s: Session, run: WorkflowRun, target: str | None, reason: str) -> None:
        if target is None:
            self._finish(s, run, "completed")
            return
        run.current_node = target
        run.status = RunStatus.RUNNING
        run.next_run_at = self.clock.now()
        self._emit(s, run, "run.advanced", {"to": target, "reason": reason})

    def _finish(self, s: Session, run: WorkflowRun, outcome: str) -> None:
        run.current_node = run.current_node or ""
        run.status = RunStatus.COMPLETED if outcome == "completed" else RunStatus.CANCELLED
        run.finished_at = self.clock.now()
        run.lock_owner = None
        self._emit(s, run, "run.finished", {"outcome": outcome})
        s.flush()

    def _fail_run(self, s: Session, run: WorkflowRun, error: dict[str, Any]) -> None:
        run.status = RunStatus.FAILED
        run.error = error
        run.finished_at = self.clock.now()
        run.lock_owner = None
        self._emit(s, run, "run.failed", error)
        s.flush()

    def _transition(self, run: WorkflowRun, target: RunStatus) -> None:
        current = RunStatus(run.status)
        if target not in ALLOWED_TRANSITIONS.get(current, set()):
            raise InvalidTransition(f"{current} -> {target}")
        run.status = target

    def _next_step_seq(self, s: Session, run_id: str) -> int:
        current = s.scalar(
            select(func.max(WorkflowStep.seq)).where(WorkflowStep.run_id == run_id)
        )
        return int(current or 0) + 1

    def _emit(
        self, s: Session, run: WorkflowRun, event_type: str, payload: dict[str, Any], actor: str = "engine"
    ) -> None:
        seq = int(
            s.scalar(select(func.max(WorkflowEvent.seq)).where(WorkflowEvent.run_id == run.id)) or 0
        ) + 1
        s.add(
            WorkflowEvent(
                id=new_id("evt"),
                org_id=run.org_id,
                run_id=run.id,
                seq=seq,
                type=event_type,
                node=run.current_node,
                payload=payload,
                actor=actor,
                created_at=self.clock.now(),
            )
        )

    # ------------------------------------------------------------------ payload building

    def _build_payload(self, s: Session, run: WorkflowRun, node: Node, agent_key: str) -> dict[str, Any]:
        context = run.context or {}
        if agent_key == "requirement_intake":
            req = s.get(Requisition, run.subject_id)
            if req is None:
                raise StepError("requisition not found", kind="validation")
            return {
                "requisition_id": req.id,
                "title": req.title,
                "description": req.description,
                "location": req.location,
                "min_experience": req.min_experience,
                "max_experience": req.max_experience,
                "positions": req.positions,
                "notice_preference": req.notice_preference,
                "client": req.client,
                "skills": req.skills or [],
            }
        if agent_key == "jd_intelligence":
            req = s.get(Requisition, run.subject_id)
            if req is None:
                raise StepError("requisition not found", kind="validation")
            return {
                "requisition_id": req.id,
                "title": req.title,
                "client": req.client,
                "location": req.location,
                "description": req.description,
                "parsed": {**(req.parsed or {}), "criteria": req.criteria or {}},
            }
        if agent_key == "sourcing":
            req = s.get(Requisition, run.subject_id)
            if req is None:
                raise StepError("requisition not found", kind="validation")
            connectors = [
                key
                for key, cfg in self.settings.sourcing.connectors.items()
                if cfg.enabled
                and (
                    not self.flags.has(f"sourcing.{key}")
                    or self.flags.is_enabled(f"sourcing.{key}", org_id=run.org_id, session=s)
                )
            ]
            return {
                "requisition_id": req.id,
                "criteria": req.criteria or {},
                "parsed": req.parsed or {},
                "connectors": connectors,
                "limit": self.settings.sourcing.default_limit,
            }
        if agent_key == "resume_parsing":
            return {
                "application_id": context.get("application_id"),
                "candidate_id": context.get("candidate_id"),
                "resume_text": context.get("resume_text", ""),
                "candidate": context.get("candidate", {}),
            }
        if agent_key == "matching":
            parse = resolve_path(context, "steps.parse") or {}
            return {
                "requisition_id": context.get("requisition_id"),
                "application_id": context.get("application_id"),
                "criteria": (context.get("requisition") or {}).get("criteria", {}),
                "requisition": context.get("requisition", {}),
                "candidate": context.get("candidate", {}),
                "parsed": parse.get("parsed", {}),
                "resume_text": context.get("resume_text", ""),
                "parse_confidence": parse.get("confidence", 0),
            }
        if agent_key == "screening":
            return {
                "application_id": context.get("application_id"),
                "criteria": (context.get("requisition") or {}).get("criteria", {}),
                "match": resolve_path(context, "steps.match") or {},
                "parsed": (resolve_path(context, "steps.parse") or {}).get("parsed", {}),
                "candidate": context.get("candidate", {}),
            }
        if agent_key == "shortlist":
            req = s.get(Requisition, run.subject_id)
            applications = s.scalars(
                select(Application).where(Application.requisition_id == run.subject_id)
            ).all()
            items = []
            for application in applications:
                candidate = s.get(Candidate, application.candidate_id)
                match = application.match or {}
                items.append(
                    {
                        "application_id": application.id,
                        "candidate_id": application.candidate_id,
                        "name": candidate.full_name if candidate else "",
                        "title": candidate.current_title if candidate else "",
                        "location": candidate.location if candidate else "",
                        "notice_days": candidate.notice_days if candidate else None,
                        "score": application.match_score or 0,
                        "recommendation": match.get("recommendation"),
                        "matched_skills": match.get("matched_skills", []),
                        "gaps": match.get("gaps", []),
                        "summary": match.get("summary", ""),
                    }
                )
            return {
                "requisition_id": run.subject_id,
                "criteria": (req.criteria if req else {}) or {},
                "applications": items,
                "max_shortlist": self.settings.matching.max_shortlist,
            }
        if agent_key == "candidate_engagement":
            req = s.get(Requisition, run.subject_id) if run.subject_type == "requisition" else None
            if run.current_node != "outreach_send":
                targets = context.get("approved_applications") or [
                    {
                        "application_id": item["application_id"],
                        "candidate_id": item.get("candidate_id"),
                        "name": item.get("name", ""),
                        "matched_skills": item.get("matched_skills", []),
                    }
                    for item in (resolve_path(context, "steps.shortlist.shortlist") or [])
                ]
                return {
                    "mode": "draft",
                    "requisition": self._requisition_snapshot(req),
                    "criteria": (req.criteria if req else {}) or {},
                    "targets": targets,
                }
            return {
                "mode": "send",
                "requisition": self._requisition_snapshot(req),
                "criteria": (req.criteria if req else {}) or {},
                "drafts": resolve_path(context, "steps.outreach_draft.drafts") or [],
            }
        if agent_key == "response_classifier":
            return {
                "application_id": run.subject_id,
                "message": (context.get("signal") or {}).get("message", ""),
                "candidate": context.get("candidate", {}),
            }
        if agent_key == "interview_scheduling":
            interviewers = [
                user.id
                for user in s.scalars(select(User).where(User.org_id == run.org_id))
                if {"interviewer", "hiring_manager"} & set(user.roles or [])
            ][:3]
            return {
                "application_id": run.subject_id,
                "candidate": context.get("candidate", {}),
                "requisition": context.get("requisition", {}),
                "interviewer_ids": interviewers or ["usr_interviewer"],
                "duration_minutes": 45,
            }
        if agent_key == "interview_intelligence":
            return {
                "application_id": run.subject_id,
                "candidate": context.get("candidate", {}),
                "requisition": context.get("requisition", {}),
                "feedback": context.get("signal", {}),
            }
        if agent_key == "preboarding":
            application = s.get(Application, run.subject_id) if run.subject_type == "application" else None
            offer = (
                s.scalar(select(Offer).where(Offer.application_id == application.id))
                if application
                else None
            )
            return {
                "application_id": run.subject_id,
                "candidate": context.get("candidate", {}),
                "requisition": context.get("requisition", {}),
                "offer": {
                    "ctc": offer.ctc if offer else 0,
                    "joining_date": (offer.breakup or {}).get("joining_date") if offer else None,
                },
                "joining_date": (offer.breakup or {}).get("joining_date") if offer else None,
            }
        if agent_key == "offer_management":
            application = s.get(Application, run.subject_id) if run.subject_type == "application" else None
            candidate = s.get(Candidate, application.candidate_id) if application else None
            req = s.get(Requisition, application.requisition_id) if application else None
            return {
                "application_id": run.subject_id,
                "candidate": self._candidate_snapshot(candidate),
                "requisition": self._requisition_snapshot(req),
                "ctc": int((candidate.expected_ctc if candidate else 0) or (req.salary_max if req else 0) or 0),
            }
        raise ConfigurationError(f"no payload builder for agent '{agent_key}'")

    @staticmethod
    def _requisition_snapshot(req: Requisition | None) -> dict[str, Any]:
        if req is None:
            return {}
        return {
            "id": req.id,
            "title": req.title,
            "client": req.client,
            "location": req.location,
            "work_mode": req.work_mode,
            "description": req.description,
            "min_experience": req.min_experience,
            "max_experience": req.max_experience,
            "criteria": req.criteria or {},
            "status": req.status,
        }

    @staticmethod
    def _candidate_snapshot(candidate: Candidate | None) -> dict[str, Any]:
        if candidate is None:
            return {}
        return {
            "id": candidate.id,
            "full_name": candidate.full_name,
            "location": candidate.location,
            "current_title": candidate.current_title,
            "current_employer": candidate.current_employer,
            "total_experience": candidate.total_experience,
            "relevant_experience": candidate.relevant_experience,
            "notice_days": candidate.notice_days,
            "skills": candidate.skills or [],
            "domains": candidate.domains or [],
            "education": candidate.education or [],
            "expected_ctc": candidate.expected_ctc,
        }
