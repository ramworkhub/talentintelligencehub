from __future__ import annotations

import pytest

from hiring.container import Container
from hiring.core.errors import ConfigurationError
from hiring.integrations.live import LiveMessaging, LiveSourceAdapter
from hiring.integrations.ports import SearchQuery, SourceAdapter

CONNECTORS = ["naukri", "linkedin", "indeed", "internal", "referrals"]


@pytest.mark.parametrize("key", CONNECTORS)
def test_simulated_connectors_satisfy_the_port(container: Container, key: str) -> None:
    adapter = container.integrations.source(key)
    assert isinstance(adapter, SourceAdapter)
    result = adapter.search(
        SearchQuery(requisition_id="req_x", must_skills=["Java", "Spring Boot"], limit=5)
    )
    assert result.connector == key
    assert len(result.profiles) <= 5
    assert result.took_ms >= 0
    for profile in result.profiles:
        assert profile.email
        assert profile.external_id.startswith(key[:2].upper())
        assert profile.meta.get("family")
    health = adapter.health()
    assert health["ok"] is True and health["mode"] == "simulated"


def test_simulated_search_is_deterministic(container: Container) -> None:
    adapter = container.integrations.source("naukri")
    query = SearchQuery(requisition_id="req_x", must_skills=["Java"], limit=8)
    first = [p.external_id for p in adapter.search(query).profiles]
    second = [p.external_id for p in adapter.search(query).profiles]
    assert first == second


def test_messaging_is_idempotent_per_key(container: Container) -> None:
    port = container.integrations.messaging("email")
    first = port.send(to="a@b.example", subject="hi", body="x", idempotency_key="k1")
    second = port.send(to="a@b.example", subject="hi", body="x", idempotency_key="k1")
    assert first.provider_id == second.provider_id
    assert first.status == "delivered"


def test_live_adapters_fail_closed() -> None:
    with pytest.raises(ConfigurationError):
        LiveSourceAdapter("naukri").search(SearchQuery(requisition_id="r"))
    with pytest.raises(ConfigurationError):
        LiveMessaging("email").send(to="a@b.c", subject="s", body="b", idempotency_key="k")
