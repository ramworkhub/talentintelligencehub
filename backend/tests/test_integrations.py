from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import hiring.main as main_module
from hiring.api.deps import container_dep, principal_dep
from hiring.container import Container
from hiring.core.errors import ConfigurationError
from hiring.domain.models import SourceConnector
from hiring.integrations.catalog import known_keys
from hiring.integrations.live import HttpSourceAdapter
from hiring.integrations.sim.adapters import SimulatedSourceAdapter
from tests.conftest import principal

RAW_KEY = "naukri-partner-secret-7f3c"


@pytest.fixture()
def client(container: Container, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(main_module, "get_container", lambda: container)
    app = main_module.create_app()
    app.dependency_overrides[container_dep] = lambda: container
    app.dependency_overrides[principal_dep] = lambda: principal("recruiter")
    with TestClient(app) as test_client:
        yield test_client


def _put(client: TestClient, key: str, **payload: object) -> dict:
    response = client.put(f"/api/v1/sourcing/connectors/{key}", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _list(client: TestClient, key: str) -> dict:
    items = client.get("/api/v1/sourcing/connectors").json()["items"]
    return next(item for item in items if item["key"] == key)


def _stored(container: Container, key: str, org_id: str = "org_acme") -> SourceConnector:
    with container.db.session() as session:
        record = session.scalar(
            select(SourceConnector).where(
                SourceConnector.org_id == org_id, SourceConnector.key == key
            )
        )
        assert record is not None
        return record


def test_catalog_shape_is_documented_and_honest(client: TestClient) -> None:
    response = client.get("/api/v1/sourcing/catalog")
    assert response.status_code == 200, response.text
    items = {item["key"]: item for item in response.json()["items"]}

    assert set(items) == set(known_keys())
    assert set(items) == {"naukri", "linkedin", "indeed", "internal", "referrals", "manual", "hn"}

    for item in items.values():
        assert item["display_name"] and item["vendor"]
        assert item["access"] in {"partner", "public", "internal"}
        assert item["capabilities"] and isinstance(item["capabilities"], list)
        assert item["modes"]
        assert isinstance(item["notes"], str) and item["notes"]
        assert "docs_url" in item
        for field in item["requires"]:
            assert field["name"] and field["label"] and field["help"]
            assert field["type"] in {"text", "password", "url", "select"}
            assert isinstance(field["required"], bool)
            if field["type"] == "select":
                assert field["options"]

    for key in ("naukri", "linkedin", "indeed"):
        assert items[key]["access"] == "partner"
        notes = items[key]["notes"].lower()
        assert "fail-closed" in notes
        assert "partner" in notes or "commercial agreement" in notes
    assert items["internal"]["access"] == "internal"
    assert items["referrals"]["modes"] == ["simulated"]


def test_configure_simulated_persists_quota_cost_and_masks_the_key(client: TestClient, container: Container) -> None:
    body = _put(
        client,
        "naukri",
        mode="simulated",
        base_url="https://partner.example.test/v1",
        api_key=RAW_KEY,
        partner_id="contract-42",
        region="in",
        daily_quota=77,
        cost_per_profile=0.42,
        enabled=True,
        notes="sandbox credentials",
    )

    assert body["quota_per_day"] == 77
    assert body["cost_per_profile"] == 0.42
    assert body["enabled"] is True
    assert body["configured"] is True
    assert body["config"]["base_url"] == "https://partner.example.test/v1"
    assert body["config"]["partner_id"] == "contract-42"
    assert body["config"]["region"] == "in"
    assert body["config"]["notes"] == "sandbox credentials"
    assert body["config"]["api_key_masked"] == f"****{RAW_KEY[-4:]}"
    assert body["last_test_status"] == "untested"
    assert RAW_KEY not in str(body)

    listed = _list(client, "naukri")
    assert listed["quota_per_day"] == 77
    assert listed["cost_per_profile"] == 0.42
    assert listed["config"]["api_key_masked"] == f"****{RAW_KEY[-4:]}"

    stored = _stored(container, "naukri")
    assert stored.config["api_key_enc"].startswith("enc1:")
    assert stored.config["api_key_enc"] != RAW_KEY
    assert RAW_KEY not in stored.config["api_key_enc"]
    assert stored.config["api_key_last4"] == RAW_KEY[-4:]


def test_simulated_connector_test_returns_checks_and_sample_profiles(client: TestClient) -> None:
    _put(client, "naukri", mode="simulated", enabled=True, api_key=RAW_KEY, daily_quota=50)

    response = client.post("/api/v1/sourcing/connectors/naukri/test")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["ok"] is True
    assert body["profiles_found"] >= 1
    assert body["latency_ms"] >= 0
    assert "error" not in body
    assert body["sample"], "simulated test must show sample profiles"
    assert {"name", "title", "location"} <= set(body["sample"][0])

    statuses = {check["name"]: check["status"] for check in body["checks"]}
    assert statuses["reachable"] == "pass"
    assert statuses["schema"] == "pass"
    assert statuses["profiles"] == "pass"
    assert all(check["detail"] for check in body["checks"])

    listed = _list(client, "naukri")
    assert listed["last_test_status"] == "passed"
    assert listed["last_test_at"]
    assert listed["last_error"] is None


def test_live_without_credentials_fails_closed(client: TestClient, container: Container) -> None:
    _put(client, "naukri", mode="live", enabled=True)

    response = client.post("/api/v1/sourcing/connectors/naukri/test")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["ok"] is False
    assert body["profiles_found"] == 0
    assert body["sample"] == []
    assert "configuration" in body["error"].lower()
    assert any(check["status"] == "fail" for check in body["checks"])

    adapter = container.integrations.source("naukri")
    assert isinstance(adapter, HttpSourceAdapter)
    assert adapter.configured is False
    assert adapter.health()["ok"] is False
    # fail closed: unconfigured live connectors never reach an agent run
    assert "naukri" not in container.integrations.available_sources(org_id="org_acme")

    listed = _list(client, "naukri")
    assert listed["last_test_status"] == "failed"
    assert listed["configured"] is False
    assert "configuration" in (listed["last_error"] or "").lower()


def test_sync_runs_a_real_search_and_counts_usage(client: TestClient) -> None:
    _put(client, "naukri", mode="simulated", enabled=True, daily_quota=40)

    response = client.post("/api/v1/sourcing/connectors/naukri/sync", json={})
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["ok"] is True
    assert body["profiles_found"] >= 1
    assert body["took_ms"] >= 0
    assert "Pulled" in body["message"]

    listed = _list(client, "naukri")
    assert listed["used_today"] == body["profiles_found"]
    assert listed["last_sync_at"]
    assert listed["last_error"] is None


def test_sync_with_requisition_context_and_unknown_requisition(client: TestClient) -> None:
    _put(client, "naukri", mode="simulated", enabled=True, daily_quota=40)

    response = client.post(
        "/api/v1/sourcing/connectors/naukri/sync", json={"requisition_id": "req_java_bfsi"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert "req_java_bfsi" in body["message"]

    missing = client.post(
        "/api/v1/sourcing/connectors/naukri/sync", json={"requisition_id": "req_does_not_exist"}
    )
    assert missing.status_code == 404


def test_raw_api_key_never_appears_in_any_response(client: TestClient) -> None:
    responses = [
        client.get("/api/v1/sourcing/catalog"),
        client.put(
            "/api/v1/sourcing/connectors/linkedin",
            json={
                "mode": "sandbox",
                "base_url": "https://partner.example.test/v1",
                "api_key": RAW_KEY,
                "partner_id": "contract-42",
                "region": "in",
                "daily_quota": 10,
                "cost_per_profile": 1.1,
                "enabled": True,
                "notes": "trial",
            },
        ),
        client.get("/api/v1/sourcing/connectors"),
        client.post("/api/v1/sourcing/connectors/linkedin/test"),
        client.post("/api/v1/sourcing/connectors/linkedin/sync", json={}),
    ]
    for response in responses:
        assert response.status_code < 500, response.text
        assert RAW_KEY not in response.text
        assert "api_key_enc" not in response.text


def test_configuration_swap_reaches_the_sourcing_agent(client: TestClient, container: Container) -> None:
    assert isinstance(container.integrations.source("naukri"), SimulatedSourceAdapter)

    _put(
        client,
        "naukri",
        mode="sandbox",
        base_url="https://partner.example.test/v1",
        api_key=RAW_KEY,
        enabled=True,
    )

    adapter = container.integrations.source("naukri")
    assert isinstance(adapter, HttpSourceAdapter)
    assert adapter.configured is True
    assert adapter.mode == "sandbox"
    assert "naukri" in container.integrations.available_sources(org_id="org_acme")


def test_disabled_connector_fails_closed(client: TestClient, container: Container) -> None:
    _put(client, "naukri", mode="simulated", enabled=False)

    with pytest.raises(ConfigurationError):
        container.integrations.source("naukri")
    assert "naukri" not in container.integrations.available_sources(org_id="org_acme")

    sync = client.post("/api/v1/sourcing/connectors/naukri/sync", json={})
    assert sync.status_code == 200, sync.text
    assert sync.json()["ok"] is False
    assert "disabled" in sync.json()["message"].lower()

    # Testing is side-effect free: a disabled connector can be probed before activation.
    test = client.post("/api/v1/sourcing/connectors/naukri/test").json()
    assert test["ok"] is True
    assert test["profiles_found"] >= 1
    # Probing does not enable it: the sourcing registry still refuses the connector.
    with pytest.raises(ConfigurationError):
        container.integrations.source("naukri")


def test_unknown_connector_and_unsupported_mode_are_rejected(client: TestClient) -> None:
    unknown = client.put("/api/v1/sourcing/connectors/monster", json={"mode": "simulated"})
    assert unknown.status_code == 404
    assert client.post("/api/v1/sourcing/connectors/monster/test").status_code == 404

    referrals = client.put("/api/v1/sourcing/connectors/referrals", json={"mode": "live"})
    assert referrals.status_code == 422
    assert "not available" in referrals.json()["detail"]

    bad_mode = client.put("/api/v1/sourcing/connectors/naukri", json={"mode": "telepathy"})
    assert bad_mode.status_code == 422

    negative = client.put("/api/v1/sourcing/connectors/naukri", json={"daily_quota": -5})
    assert negative.status_code == 422
