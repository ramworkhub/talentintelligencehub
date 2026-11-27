from __future__ import annotations

from sqlalchemy import func, select

from hiring.container import Container
from hiring.domain.models import Approval, AuditLog, Communication, Offer, WorkflowRun
from hiring.simulation import drain, run_scenario


def test_end_to_end_requisition_to_offer(container: Container) -> None:
    container.settings.sourcing.default_limit = 14
    summary = run_scenario(container, org_id="org_acme", shortlist_size=3)

    assert summary["applications"] >= 8
    assert summary["stages"].get("hired", 0) >= 1
    assert summary["runs_by_status"].get("failed", 0) == 0
    assert summary["steps"] >= 20

    with container.db.session() as s:
        offers = list(s.scalars(select(Offer)))
        assert offers and offers[0].status == "released"
        assert offers[0].letter.startswith("Dear")

        approvals = list(s.scalars(select(Approval)))
        assert {a.kind for a in approvals} >= {
            "jd_approval", "shortlist_approval", "outreach_approval",
            "interview_confirm", "hiring_decision", "offer_approval",
        }
        assert all(a.decided_by for a in approvals)

        communications = list(s.scalars(select(Communication)))
        sent = [c for c in communications if c.status == "sent"]
        outreach = [c for c in sent if c.subject.startswith("Senior Java")]
        assert len(outreach) == 3  # shortlist size, drafts reused rather than duplicated
        assert len({c.application_id for c in outreach}) == 3
        assert all(c.provider_id for c in sent)

        audits = s.scalar(select(func.count()).select_from(AuditLog)) or 0
        assert audits > 10

        runs = list(s.scalars(select(WorkflowRun)))
        assert all(run.status in ("completed", "cancelled") for run in runs)
        assert sum(1 for run in runs if run.definition_key == "candidate_outreach") == 3


def test_drain_is_idempotent(container: Container) -> None:
    container.settings.sourcing.default_limit = 8
    run_scenario(container, org_id="org_acme")
    with container.db.session() as s:
        before = s.scalar(select(func.count()).select_from(Communication)) or 0
    drain(container, "org_acme", max_rounds=6)
    with container.db.session() as s:
        after = s.scalar(select(func.count()).select_from(Communication)) or 0
    assert before == after
