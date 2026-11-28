"""Manual / CSV sourcing: import, dedupe, and the adapter the pipeline consumes."""

from __future__ import annotations

import pytest

from hiring.core.errors import ValidationFailed
from hiring.integrations.ports import SearchQuery
from hiring.integrations.providers.manual import ManualPoolAdapter
from hiring.services.talent_pool import TalentPoolService


def _rows() -> list[dict[str, str]]:
    return [
        {
            "full_name": "Ishaan Verma",
            "email": "ishaan.verma@example.com",
            "phone": "+91 90000 20001",
            "location": "Hyderabad",
            "current_title": "Senior Java Engineer",
            "current_employer": "LedgerWorks",
            "total_experience": "7",
            "notice_days": "30",
            "skills": "Java;Spring Boot;AWS;Kafka",
        },
        {
            "name": "Ritika Shah",
            "email": "ritika.shah@example.com",
            "location": "Pune",
            "title": "Backend Engineer",
            "experience": "5.5",
            "skills": "Java, Microservices, SQL",
        },
        {"full_name": "No Email", "email": "not-an-email", "skills": "Java"},
    ]


def test_import_dedupes_and_reports(container) -> None:
    from tests.conftest import principal

    recruiter = principal("recruiter")
    service = TalentPoolService(container.db, container.settings)
    first = service.import_rows(recruiter, _rows())
    assert first["imported"] == 2
    assert first["skipped"] == 1
    assert first["pool_size"] == 2

    again = service.import_rows(recruiter, _rows()[:1])
    assert again["imported"] == 0
    assert again["updated"] == 1
    assert again["pool_size"] == 2

    summary = service.summary(recruiter)
    assert summary["total"] == 2
    assert {item["name"] for item in summary["items"]} == {"Ishaan Verma", "Ritika Shah"}


def test_import_rejects_empty_upload(container) -> None:
    from tests.conftest import principal

    with pytest.raises(ValidationFailed):
        TalentPoolService(container.db, container.settings).import_rows(
            principal("recruiter"), []
        )


def test_drafts_are_scoped_and_searchable(container) -> None:
    from tests.conftest import principal

    recruiter = principal("recruiter")
    service = TalentPoolService(container.db, container.settings)
    service.import_rows(recruiter, _rows())

    from hiring.domain.models import Requisition

    with container.db.session() as session:
        requisition = Requisition(
            org_id="org_acme",
            title="Manual Java Engineer",
            description="Must have: Java, Spring Boot, AWS. 5-8 years. Hyderabad.",
            location="Hyderabad",
            positions=1,
        )
        session.add(requisition)
        session.flush()
        requisition_id = requisition.id
    query = SearchQuery(
        requisition_id=requisition_id,
        titles=["Java Engineer"],
        must_skills=["Java"],
        limit=10,
    )
    drafts = service.drafts_for(query)
    assert len(drafts) == 2
    assert all(draft.email.endswith("@example.com") for draft in drafts)

    adapter = ManualPoolAdapter(loader=service.drafts_for)
    result = adapter.search(query)
    assert {profile.full_name for profile in result.profiles} == {"Ishaan Verma", "Ritika Shah"}
    assert result.meta["pool_entries"] == 2
    assert result.cost_usd == 0.0

    narrowed = adapter.search(
        SearchQuery(requisition_id=requisition_id, must_skills=["Kafka"], limit=10)
    )
    assert [profile.full_name for profile in narrowed.profiles] == ["Ishaan Verma"]


def test_registry_builds_manual_adapter(container) -> None:
    container.integrations.configure("manual", mode="simulated", config={}, enabled=True)
    adapter = container.integrations.source("manual")
    assert isinstance(adapter, ManualPoolAdapter)
    assert adapter.configured is True


def test_pool_requires_a_capable_principal(container) -> None:
    from tests.conftest import principal

    auditor = principal("auditor")
    service = TalentPoolService(container.db, container.settings)
    from hiring.core.errors import Forbidden

    with pytest.raises(Forbidden):
        service.import_rows(auditor, _rows())
