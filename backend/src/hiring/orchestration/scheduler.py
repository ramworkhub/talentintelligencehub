from __future__ import annotations

import threading
import uuid
from datetime import timedelta

from sqlalchemy import func, or_, select, update

from hiring.core.clock import Clock
from hiring.core.config import Settings
from hiring.core.logging import get_logger
from hiring.db import Database
from hiring.domain.enums import ApprovalStatus, RunStatus
from hiring.domain.models import Approval, WorkflowEvent, WorkflowRun
from hiring.orchestration.engine import Orchestrator

logger = get_logger("hiring.scheduler")

SCHEDULABLE = [
    RunStatus.CREATED,
    RunStatus.RUNNING,
    RunStatus.WAITING_CHILDREN,
    RunStatus.WAITING_SIGNAL,
]


class Scheduler:
    """Claims due runs from the database and advances them. Safe to run N processes/threads."""

    def __init__(self, orchestrator: Orchestrator, db: Database, settings: Settings, clock: Clock) -> None:
        self._orchestrator = orchestrator
        self._db = db
        self._settings = settings
        self._clock = clock
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    # -- lifecycle --------------------------------------------------------------
    def start(self) -> None:
        if not self._settings.scheduler.enabled:
            logger.info("scheduler disabled by configuration")
            return
        for index in range(max(1, self._settings.scheduler.threads)):
            thread = threading.Thread(
                target=self._loop, name=f"scheduler-{index}", daemon=True
            )
            thread.start()
            self._threads.append(thread)
        logger.info("scheduler started", extra={"extra_data": {"threads": len(self._threads)}})

    def stop(self) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=3)
        self._threads.clear()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick_once()
            except Exception as exc:  # noqa: BLE001 - scheduler must never die
                logger.exception("scheduler tick failed: %s", exc)
            self._stop.wait(self._settings.scheduler.tick_seconds)

    # -- one pass ---------------------------------------------------------------
    def tick_once(self) -> list[str]:
        owner = f"{uuid.uuid4().hex[:8]}"
        now = self._clock.now()
        lease = now + timedelta(seconds=self._settings.scheduler.lock_seconds)
        claimed: list[str] = []

        with self._db.session() as s:
            due = (
                select(WorkflowRun.id)
                .where(
                    WorkflowRun.status.in_(SCHEDULABLE),
                    WorkflowRun.next_run_at <= now,
                    or_(WorkflowRun.lock_owner.is_(None), WorkflowRun.lock_expires_at < now),
                )
                .order_by(WorkflowRun.next_run_at)
                .limit(self._settings.scheduler.batch_size)
                .scalar_subquery()
            )
            s.execute(
                update(WorkflowRun)
                .where(WorkflowRun.id.in_(due))
                .values(lock_owner=owner, lock_expires_at=lease)
            )
            claimed = list(
                s.scalars(
                    select(WorkflowRun.id).where(
                        WorkflowRun.lock_owner == owner,
                        WorkflowRun.lock_expires_at == lease,
                    )
                )
            )

        for run_id in claimed:
            try:
                status = self._orchestrator.tick(run_id, owner=owner)
                logger.info(
                    "run advanced",
                    extra={"run_id": run_id, "outcome": status, "duration_ms": 0},
                )
            except Exception as exc:  # noqa: BLE001
                logger.exception("run %s tick failed: %s", run_id, exc)
            finally:
                with self._db.session() as s:
                    run = s.get(WorkflowRun, run_id)
                    if run is not None and run.lock_owner == owner:
                        run.lock_owner = None
                        run.lock_expires_at = None

        self._escalate_approvals()
        return claimed

    def _escalate_approvals(self) -> None:
        now = self._clock.now()
        with self._db.session() as s:
            overdue = list(
                s.scalars(
                    select(Approval).where(
                        Approval.status == ApprovalStatus.PENDING,
                        Approval.due_at.is_not(None),
                        Approval.due_at < now,
                    )
                )
            )
            for approval in overdue:
                approval.status = ApprovalStatus.ESCALATED
                approval.escalated_at = now
                if approval.run_id:
                    run = s.get(WorkflowRun, approval.run_id)
                    if run is not None:
                        seq = int(
                            s.scalar(
                                select(func.max(WorkflowEvent.seq)).where(
                                    WorkflowEvent.run_id == run.id
                                )
                            )
                            or 0
                        ) + 1
                        s.add(
                            WorkflowEvent(
                                id=f"evt_{uuid.uuid4().hex[:20]}",
                                org_id=approval.org_id,
                                run_id=run.id,
                                seq=seq,
                                type="approval.escalated",
                                node=run.current_node,
                                payload={"approval_id": approval.id},
                                actor="scheduler",
                                created_at=now,
                            )
                        )
                logger.warning("approval escalated", extra={"extra_data": {"approval_id": approval.id}})
