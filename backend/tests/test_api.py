from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import hiring.main as main_module
from hiring.container import Container
from hiring.seed import DEMO_PASSWORD


@pytest.fixture()
def client(container: Container, monkeypatch: pytest.MonkeyPatch):
    from hiring.api.deps import container_dep

    monkeypatch.setattr(main_module, "get_container", lambda: container)
    app = main_module.create_app()
    app.dependency_overrides[container_dep] = lambda: container
    with TestClient(app) as test_client:
        yield test_client


def _login(client: TestClient, email: str = "ramworkhub@gmail.com") -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": DEMO_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_health_and_readiness(client: TestClient) -> None:
    assert client.get("/healthz").json()["status"] == "ok"
    assert client.get("/readyz").json()["status"] == "ready"


def test_login_returns_token_and_permissions(client: TestClient) -> None:
    headers = _login(client)
    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert me["email"] == "ramworkhub@gmail.com"
    assert me["name"] == "Ramkee Pothula"
    assert "requisition:launch" in me["permissions"]


def test_login_rejects_bad_password(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login", json={"email": "ramworkhub@gmail.com", "password": "wrong"}
    )
    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/problem+json")


def test_requisition_flow_through_http(client: TestClient) -> None:
    headers = _login(client)
    created = client.post(
        "/api/v1/requisitions",
        headers=headers,
        json={
            "title": "Python Backend Engineer",
            "description": "Must have Python, FastAPI, PostgreSQL and AWS. 4-7 years.",
            "location": "Pune",
            "min_experience": 4,
            "max_experience": 7,
            "positions": 2,
        },
    )
    assert created.status_code == 201, created.text
    req_id = created.json()["id"]

    listing = client.get("/api/v1/requisitions", headers=headers).json()
    assert listing["total"] >= 3

    launched = client.post(f"/api/v1/requisitions/{req_id}/launch", headers=headers)
    assert launched.status_code == 200, launched.text
    assert launched.json()["status"] == "waiting_approval"

    approvals = client.get("/api/v1/approvals", headers=headers).json()["items"]
    jd = next(a for a in approvals if a["kind"] == "jd_approval" and a["entity_id"] == req_id)
    assert jd["required_role"] == "hiring_manager"

    manager_headers = _login(client)
    decided = client.post(
        f"/api/v1/approvals/{jd['id']}/decide",
        headers=manager_headers,
        json={"approved": True, "note": "looks good"},
    )
    assert decided.status_code == 200, decided.text

    detail = client.get(f"/api/v1/requisitions/{req_id}", headers=headers).json()
    assert detail["requisition"]["status"] in ("sourcing", "shortlisting")
    assert detail["run"]["definition_key"] == "requisition_pipeline"


def test_shortlist_requires_selection(client: TestClient, container: Container) -> None:
    from hiring.services.approvals import ApprovalService
    from hiring.services.requisitions import RequisitionService
    from tests.conftest import principal

    container.settings.sourcing.default_limit = 8
    service = RequisitionService(container.db, container.orchestrator, container.settings)
    service.launch(principal("recruiter"), "req_java_bfsi")
    approvals = ApprovalService(container.db, container.orchestrator)
    jd = [a for a in approvals.list(principal("hiring_manager"))["items"] if a["kind"] == "jd_approval"][0]
    approvals.decide(principal("hiring_manager"), jd["id"], approved=True)
    for _ in range(6):
        from hiring.simulation import drain

        drain(container, "org_acme", auto_approve=False, max_rounds=2)

    headers = _login(client)
    shortlist = [a for a in client.get("/api/v1/approvals", headers=headers).json()["items"]
                 if a["kind"] == "shortlist_approval"]
    if shortlist:
        response = client.post(
            f"/api/v1/approvals/{shortlist[0]['id']}/decide",
            headers=headers,
            json={"approved": True, "decision": {"selected": []}},
        )
        assert response.status_code == 422


def test_analytics_summary(client: TestClient) -> None:
    headers = _login(client)
    data = client.get("/api/v1/analytics/summary", headers=headers).json()
    assert "funnel" in data and "agents" in data
    assert data["pending_approvals"] >= 0


def test_flags_are_admin_only(client: TestClient) -> None:
    admin = _login(client)
    created = client.post(
        "/api/v1/admin/users",
        headers=admin,
        json={"email": "limited.recruiter@acme.example", "full_name": "Limited Recruiter", "roles": ["recruiter"]},
    )
    assert created.status_code == 201
    temporary = created.json()["temporary_password"]
    token = client.post(
        "/api/v1/auth/login",
        json={"email": "limited.recruiter@acme.example", "password": temporary},
    ).json()["token"]
    limited = {"Authorization": f"Bearer {token}"}
    response = client.patch(
        "/api/v1/admin/flags/agents.auto_outreach", headers=limited, json={"enabled": True}
    )
    assert response.status_code == 403
    ok = client.patch(
        "/api/v1/admin/flags/agents.auto_outreach", headers=admin, json={"enabled": True}
    )
    assert ok.status_code == 200 and ok.json()["enabled"] is True


def test_meta_exposes_workflows_and_agents(client: TestClient) -> None:
    headers = _login(client)
    meta = client.get("/api/v1/meta", headers=headers).json()
    keys = {workflow["key"] for workflow in meta["workflows"]}
    assert {"requisition_pipeline", "candidate_screening", "candidate_outreach", "offer_pipeline"} <= keys
    agent_keys = {agent["key"] for agent in meta["agents"]}
    assert {"sourcing", "matching", "response_classifier"} <= agent_keys


def test_delivery_search_and_analytics_surfaces(client: TestClient, container: Container) -> None:
    from hiring.simulation import run_scenario

    container.settings.sourcing.default_limit = 6
    run_scenario(container, org_id="org_acme")
    headers = _login(client)

    interviews = client.get("/api/v1/interviews", headers=headers).json()
    assert "items" in interviews and "active" in interviews
    offers = client.get("/api/v1/offers", headers=headers).json()
    assert offers["items"] and offers["items"][0]["candidate"]["name"]
    assert offers["pipeline_value"] >= 0

    comms = client.get("/api/v1/communications", headers=headers).json()
    assert comms["outbound"] >= 1
    assert comms["items"][0]["requisition"]["title"]

    search = client.get("/api/v1/search?q=Java", headers=headers).json()
    assert search["requisitions"]
    assert "candidates" in search and "runs" in search

    summary = client.get("/api/v1/analytics/summary", headers=headers).json()
    assert summary["by_requisition"] and summary["trend"]
    assert summary["sources"]
    assert isinstance(summary["stage_age_days"], dict)


def test_manual_stage_override_is_audited(client: TestClient, container: Container) -> None:
    from hiring.simulation import run_scenario

    container.settings.sourcing.default_limit = 6
    run_scenario(container, org_id="org_acme")
    headers = _login(client)
    candidates = client.get("/api/v1/candidates?stage=screened", headers=headers).json()["items"]
    target = candidates[0]["id"]
    response = client.patch(
        f"/api/v1/applications/{target}/stage",
        headers=headers,
        json={"stage": "rejected", "reason": "candidate withdrew"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["stage"] == "rejected"
    audit = client.get("/api/v1/admin/audit", headers=_login(client)).json()["items"]
    assert any(entry["action"] == "application.rejected" for entry in audit)


def test_user_administration_flow(client: TestClient) -> None:
    admin = _login(client)
    created = client.post(
        "/api/v1/admin/users",
        headers=admin,
        json={"email": "new.recruiter@acme.example", "full_name": "New Recruiter", "roles": ["recruiter"]},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["temporary_password"]

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "new.recruiter@acme.example", "password": body["temporary_password"]},
    )
    assert login.status_code == 200
    limited_headers = {"Authorization": f"Bearer {login.json()['token']}"}

    updated = client.patch(
        f"/api/v1/admin/users/{body['id']}", headers=admin, json={"roles": ["recruiter", "ta_lead"]}
    )
    assert updated.status_code == 200 and "ta_lead" in updated.json()["roles"]

    denied = client.post(
        "/api/v1/admin/users",
        headers=limited_headers,
        json={"email": "x@acme.example", "full_name": "X", "roles": ["recruiter"]},
    )
    assert denied.status_code == 403

    bad_role = client.patch(
        f"/api/v1/admin/users/{body['id']}", headers=admin, json={"roles": ["god_mode"]}
    )
    assert bad_role.status_code == 422
