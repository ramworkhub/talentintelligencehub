from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from hiring.container import Container
from hiring.core.errors import StepError
from hiring.domain.enums import ApprovalStatus, RunStatus, StepStatus
from hiring.domain.models import (
    Application,
    Approval,
    Communication,
    WorkflowEvent,
    WorkflowRun,
    WorkflowStep,
)
from hiring.services.approvals import ApprovalService
from hiring.services.requisitions import RequisitionService
from tests.conftest import principal


def launch(container: Container, requisition_id: str = "req_java_bfsi") -> str:
    service = RequisitionService(container.db, container.orchestrator, container.settings)
    result = service.launch(principal("recruiter"), requisition_id)
    return result["run"]["id"]


def pending(container: Container, kind: str | None = None) -> list[Approval]:
    with container.db.session() as s:
        stmt = select(Approval).where(Approval.status == ApprovalStatus.PENDING)
        if kind:
            stmt = stmt.where(Approval.kind == kind)
        return list(s.scalars(stmt))


def approve(container: Container, approval: Approval, role: str, decision: dict | None = None) -> str:
    service = ApprovalService(container.db, container.orchestrator)
    result = service.decide(
        principal(role), approval.id, approved=True, note="test", decision=decision or {}
    )
    return result["run_status"]


def test_launch_blocks_at_jd_gate(container: Container) -> None:
    run_id = launch(container)
    with container.db.session() as s:
        run = s.get(WorkflowRun, run_id)
        assert run.status == RunStatus.WAITING_APPROVAL
        assert run.current_node == "gate_jd"
        assert run.awaiting_approval_id
        approval = s.get(Approval, run.awaiting_approval_id)
        assert approval.kind == "jd_approval"
        assert len(approval.payload_hash) == 64
        assert approval.payload["jd"]["must_have"]
        assert s.scalar(select(Application).where(Application.requisition_id == "req_java_bfsi")) is None


def test_approval_then_sourcing_creates_candidates(container: Container) -> None:
    container.settings.sourcing.default_limit = 12
    run_id = launch(container)
    approval = pending(container, "jd_approval")[0]
    status = approve(container, approval, "hiring_manager")
    assert status in (RunStatus.WAITING_CHILDREN, RunStatus.RUNNING, RunStatus.WAITING_APPROVAL)
    with container.db.session() as s:
        apps = list(s.scalars(select(Application).where(Application.requisition_id == "req_java_bfsi")))
        assert 5 <= len(apps) <= 12
        run = s.get(WorkflowRun, run_id)
        steps = list(s.scalars(select(WorkflowStep).where(WorkflowStep.run_id == run_id)))
        assert any(step.node == "source" and step.status == StepStatus.COMMITTED for step in steps)
        assert any(step.node == "fanout_candidates" for step in steps)
        assert run.context["effect_results"]["source_candidate"]


def test_each_node_commits_once_per_attempt(container: Container) -> None:
    container.settings.sourcing.default_limit = 6
    run_id = launch(container)
    approve(container, pending(container, "jd_approval")[0], "hiring_manager")
    for _ in range(5):
        container.orchestrator.tick(run_id)
    with container.db.session() as s:
        steps = list(s.scalars(select(WorkflowStep).where(WorkflowStep.run_id == run_id)))
        committed = [step for step in steps if step.status == StepStatus.COMMITTED]
        keys = {(step.node, step.attempt) for step in committed}
        assert len(keys) == len(committed), "a node committed twice for the same attempt"


def test_jd_rejection_routes_back_to_intake(container: Container) -> None:
    run_id = launch(container)
    approval = pending(container, "jd_approval")[0]
    service = ApprovalService(container.db, container.orchestrator)
    service.decide(principal("hiring_manager"), approval.id, approved=False, note="tighten must-haves")
    with container.db.session() as s:
        run = s.get(WorkflowRun, run_id)
        # rejection re-drafts: the run re-enters intake -> jd -> gate and blocks again
        assert run.status == RunStatus.WAITING_APPROVAL
        assert run.current_node == "gate_jd"
        jd_approvals = list(s.scalars(select(Approval).where(Approval.kind == "jd_approval")))
        assert len(jd_approvals) == 2
        assert {a.status for a in jd_approvals} == {"rejected", "pending"}
        intake_steps = list(
            s.scalars(
                select(WorkflowStep).where(WorkflowStep.run_id == run_id, WorkflowStep.node == "intake")
            )
        )
        assert len(intake_steps) >= 2


class _FlakyAdapter:
    key = "internal"

    def __init__(self) -> None:
        self.calls = 0

    def search(self, query):  # noqa: ANN001
        self.calls += 1
        raise StepError("upstream 503", kind="transient")

    def health(self) -> dict:
        return {"ok": False}


def test_transient_failure_retries_with_backoff_then_fails(container: Container) -> None:
    container.settings.sourcing.default_limit = 4
    flaky = _FlakyAdapter()
    container.integrations._sources["internal"] = flaky  # type: ignore[attr-defined]
    run_id = launch(container)
    approve(container, pending(container, "jd_approval")[0], "hiring_manager")
    for _ in range(30):
        container.orchestrator.tick(run_id)
        with container.db.session() as s:
            run = s.get(WorkflowRun, run_id)
            if run.status == RunStatus.FAILED:
                break
    with container.db.session() as s:
        run = s.get(WorkflowRun, run_id)
        steps = list(
            s.scalars(
                select(WorkflowStep).where(WorkflowStep.run_id == run_id, WorkflowStep.node == "source")
            )
        )
        events = list(
            s.scalars(
                select(WorkflowEvent).where(
                    WorkflowEvent.run_id == run_id, WorkflowEvent.type == "step.retrying"
                )
            )
        )
        assert flaky.calls >= 2
        assert len(steps) >= 2
        assert run.status == RunStatus.FAILED
        assert run.error and run.error["kind"] == "transient"
        assert len(events) >= 1


def test_budget_exhaustion_pauses_run(container: Container) -> None:
    container.settings.sourcing.default_limit = 4
    service = RequisitionService(container.db, container.orchestrator, container.settings)
    with container.db.session() as s:
        from hiring.domain.models import Requisition

        req = s.get(Requisition, "req_java_bfsi")
        req.status = "draft"
        run = container.orchestrator.start(
            org_id="org_acme",
            definition_key="requisition_pipeline",
            subject_type="requisition",
            subject_id=req.id,
            context={"requisition_id": req.id},
            budget={"max_tokens": 1, "max_cost_usd": 0.0, "max_wall_seconds": 3600},
        )
        req.run_id = run.id
    status = container.orchestrator.tick(run.id)
    # first agent may run before metering; the run must stop before a second step
    assert status in (RunStatus.COMPLETED, RunStatus.PAUSED_BUDGET, RunStatus.RUNNING)
    with container.db.session() as s:
        run = s.get(WorkflowRun, run.id)
        if run.usage.get("steps", 0) >= 1:
            run.usage = {**run.usage, "tokens": 10_000}
        status = container.orchestrator.tick(run.id)
        assert status == RunStatus.PAUSED_BUDGET


def test_signal_timeout_cancels_outreach_run(container: Container) -> None:
    from hiring.core.clock import FrozenClock

    frozen = FrozenClock(container.orchestrator.clock.now())
    container.orchestrator.clock = frozen
    run = container.orchestrator.start(
        org_id="org_acme",
        definition_key="candidate_outreach",
        subject_type="application",
        subject_id="app_test",
        context={"application_id": "app_test", "candidate": {}, "requisition": {}},
    )
    container.orchestrator.tick(run.id)
    with container.db.session() as s:
        assert s.get(WorkflowRun, run.id).status == RunStatus.WAITING_SIGNAL
    frozen.advance(timedelta(days=4))
    status = container.orchestrator.tick(run.id)
    assert status == RunStatus.CANCELLED


def test_event_log_is_monotonic_and_replayable(container: Container) -> None:
    container.settings.sourcing.default_limit = 6
    run_id = launch(container)
    approve(container, pending(container, "jd_approval")[0], "hiring_manager")
    for _ in range(10):
        container.orchestrator.tick(run_id)
    with container.db.session() as s:
        events = list(
            s.scalars(select(WorkflowEvent).where(WorkflowEvent.run_id == run_id).order_by(WorkflowEvent.seq))
        )
        seqs = [event.seq for event in events]
        assert seqs == list(range(1, len(seqs) + 1))
        types = [event.type for event in events]
        for expected in ("run.started", "step.started", "step.succeeded", "approval.requested",
                         "approval.decided", "fanout.created"):
            assert expected in types
        # replay: folded context equals persisted context for committed steps
        run = s.get(WorkflowRun, run_id)
        committed = {
            step.node
            for step in s.scalars(
                select(WorkflowStep).where(
                    WorkflowStep.run_id == run_id,
                    WorkflowStep.status == StepStatus.COMMITTED,
                    WorkflowStep.node_type == "agent",
                )
            )
        }
        assert committed == set((run.context.get("steps") or {}).keys())


def test_duplicate_launch_is_rejected(container: Container) -> None:
    first = launch(container)
    with pytest.raises(Exception):
        launch(container)
    assert first
    with container.db.session() as s:
        runs = list(
            s.scalars(
                select(WorkflowRun).where(WorkflowRun.subject_id == "req_java_bfsi")
            )
        )
        assert len(runs) == 1
