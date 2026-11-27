"""LinkedIn adapter contract: mapping, pagination, auth, failure semantics, readiness."""

from __future__ import annotations

import json

import httpx
import pytest

from hiring.core.errors import ConfigurationError, StepError
from hiring.integrations.ports import SearchQuery
from hiring.integrations.providers.linkedin import (
    LinkedInSourceAdapter,
    LinkedInTokenProvider,
    map_linkedin_profile,
)
from hiring.integrations.providers.sandbox import LinkedInSandboxAdapter, _corpus
from hiring.services.connectors import ConnectorService


def _query(limit: int = 5) -> SearchQuery:
    return SearchQuery(
        requisition_id="req_test",
        titles=["Senior Java Engineer"],
        must_skills=["Java"],
        location="Hyderabad",
        min_experience=5,
        max_experience=8,
        limit=limit,
        boolean="Java AND Spring",
    )


def test_maps_partner_profile() -> None:
    raw = _corpus()[0]
    profile = map_linkedin_profile(raw)
    assert profile is not None
    assert profile.full_name == "Aditi Rao"
    assert "Java" in profile.skills
    assert profile.email.endswith("@example.com")
    assert profile.total_experience >= 7
    assert profile.meta["source"] == "linkedin"
    assert profile.meta["has_email"] is True
    assert "Aditi Rao" in profile.resume_text


def test_mapping_tolerates_missing_fields() -> None:
    profile = map_linkedin_profile({"id": "urn:li:member:1", "firstName": "Only", "lastName": "Name"})
    assert profile is not None
    assert profile.email == ""
    assert profile.skills == []
    assert profile.total_experience == 0.0


def test_mapping_requires_stable_id() -> None:
    assert map_linkedin_profile({"firstName": "No", "lastName": "Id"}) is None


def test_paginates_until_limit() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        start = int(request.url.params.get("start", 0))
        calls.append(start)
        elements = _corpus()[start : start + 2]
        return httpx.Response(
            200,
            json={
                "elements": elements,
                "paging": {"start": start, "count": 2, "total": len(_corpus())},
            },
        )

    adapter = LinkedInSourceAdapter(
        access_token="token-123",
        transport=httpx.MockTransport(handler),
        page_size=2,
        max_pages=5,
    )
    result = adapter.search(_query(limit=5))
    assert len(result.profiles) == 5
    assert calls == [0, 2, 4]
    assert result.meta["pages"] == 3
    assert result.meta["total_available"] == len(_corpus())


def test_rate_limit_is_transient_with_retry_after() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "30"})

    adapter = LinkedInSourceAdapter(access_token="token", transport=httpx.MockTransport(handler))
    with pytest.raises(StepError) as excinfo:
        adapter.search(_query())
    assert excinfo.value.kind == "transient"
    assert excinfo.value.details["retry_after"] == 30


def test_forbidden_is_configuration_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"message": "not enabled"})

    adapter = LinkedInSourceAdapter(access_token="token", transport=httpx.MockTransport(handler))
    with pytest.raises(ConfigurationError) as excinfo:
        adapter.search(_query())
    assert "partner agreement" in excinfo.value.message


def test_missing_credentials_fail_closed_without_network() -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover - must not run
        raise AssertionError("network must not be touched without credentials")

    adapter = LinkedInSourceAdapter(transport=httpx.MockTransport(handler))
    health = adapter.health()
    assert health["ok"] is False
    assert "client_id" in health["missing"]
    with pytest.raises(ConfigurationError):
        adapter.search(_query())


def test_refresh_token_grant_then_search() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/accessToken"):
            seen["grant"] = request.content.decode()
            return httpx.Response(200, json={"access_token": "fresh-token", "expires_in": 3600})
        seen["auth"] = request.headers.get("Authorization", "")
        seen["version"] = request.headers.get("LinkedIn-Version", "")
        return httpx.Response(200, json={"elements": _corpus()[:2], "paging": {"total": 2}})

    provider = LinkedInTokenProvider(
        client_id="client-id",
        client_secret="client-secret",
        refresh_token="refresh-token",
        transport=httpx.MockTransport(handler),
    )
    adapter = LinkedInSourceAdapter(transport=httpx.MockTransport(handler), tokens=provider)
    result = adapter.search(_query(limit=2))
    assert "grant_type=refresh_token" in seen["grant"]
    assert seen["auth"] == "Bearer fresh-token"
    assert seen["version"]
    assert len(result.profiles) == 2


def test_sandbox_adapter_is_offline_and_labelled() -> None:
    result = LinkedInSandboxAdapter(cost_per_profile=1.1).search(_query(limit=20))
    assert len(result.profiles) >= 5
    assert result.meta["sandbox"] is True
    assert result.cost_usd > 0
    assert all(profile.meta["source"] == "linkedin" for profile in result.profiles)


def test_readiness_and_masking(container) -> None:
    service = ConnectorService(container.db, container.settings, container.integrations)
    from tests.conftest import principal

    recruiter = principal("recruiter")
    view = service.configure(
        recruiter,
        "linkedin",
        mode="live",
        client_id="client-id-123",
        client_secret="super-secret-value",
        refresh_token="refresh-secret-value",
        api_version="202601",
    )
    assert view["config"]["client_id"] == "client-id-123"
    assert view["config"]["client_secret_masked"] == "****alue"
    assert "super-secret-value" not in json.dumps(view)

    ready = service.readiness(recruiter, "linkedin")
    assert ready["ready"] is True
    names = {check["name"]: check["status"] for check in ready["checks"]}
    assert names["client id"] == "pass"
    assert names["client secret"] == "pass"
    assert names["contact details"] == "warn"  # search omits email; surfaced honestly

    service.configure(recruiter, "linkedin", client_secret="another-secret-xx")
    still = service.readiness(recruiter, "linkedin")
    assert still["ready"] is True


def test_readiness_reports_missing_fields(container) -> None:
    service = ConnectorService(container.db, container.settings, container.integrations)
    from tests.conftest import principal

    recruiter = principal("recruiter")
    service.configure(recruiter, "linkedin", mode="live")
    ready = service.readiness(recruiter, "linkedin")
    assert ready["ready"] is False
    assert {"client id", "client secret"} <= set(ready["failures"])
    assert any("Provide client id" in action for action in ready["next_actions"])


def test_registry_swaps_linkedin_to_sandbox(container) -> None:
    container.integrations.configure("linkedin", mode="sandbox", config={}, enabled=True)
    adapter = container.integrations.source("linkedin")
    assert isinstance(adapter, LinkedInSandboxAdapter)
    assert container.integrations.is_configured("linkedin") is True
