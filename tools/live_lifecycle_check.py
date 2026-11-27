"""End-to-end lifecycle check over HTTP: live connector -> requisition -> hire.

Assumes the API is running on :8010 and the partner gateway on :8020. Uses only public endpoints.
Run:
    .venv/Scripts/python.exe tools/live_lifecycle_check.py
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

API = "http://127.0.0.1:8010/api/v1"
GATEWAY = "http://127.0.0.1:8020"
EMAIL = "ramworkhub@gmail.com"
PASSWORD = "password"


def call(method: str, path: str, body: dict | None = None, token: str | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        detail = error.read().decode()
        raise RuntimeError(f"{method} {path} -> {error.code}: {detail}") from error


def gateway_stats() -> dict:
    with urllib.request.urlopen(GATEWAY + "/_stats", timeout=5) as response:
        return json.loads(response.read())


def main() -> int:
    token = call("POST", "/auth/login", {"email": EMAIL, "password": PASSWORD})["token"]
    who = call("GET", "/auth/me", token=token)
    print(f"identity: {who['name']} · {who['designation']}")

    connector = call(
        "PUT",
        "/sourcing/connectors/naukri",
        {
            "mode": "live",
            "base_url": GATEWAY,
            "api_key": "live-test-key",
            "partner_id": "gateway-demo",
            "enabled": True,
            "daily_quota": 500,
            "cost_per_profile": 0.35,
            "notes": "local partner gateway",
        },
        token,
    )
    print(f"connector: mode={connector['mode']} configured={connector['configured']} key={connector['config']['api_key_masked']}")

    probe = call("POST", "/sourcing/connectors/naukri/test", token=token)
    print(f"probe: ok={probe['ok']} latency={probe['latency_ms']}ms profiles={probe['profiles_found']}")
    for check in probe["checks"]:
        print(f"  [{check['status']}] {check['name']}: {check['detail']}")
    if probe.get("sample"):
        print(f"  sample: {', '.join(item['name'] for item in probe['sample'][:3])}")
    if not probe["ok"]:
        print("ABORT: connection test failed")
        return 1

    requisition = call(
        "POST",
        "/requisitions",
        {
            "title": "Live Partner Java Engineer",
            "client": "Gateway Client",
            "description": (
                "We need a Senior Java engineer for a BFSI platform in Hyderabad.\n"
                "Required (must have):\n- Java, Spring Boot, Microservices, AWS\n"
                "- 5-8 years experience\nPreferred: Kafka, Docker, SQL.\nNotice up to 60 days."
            ),
            "location": "Hyderabad",
            "work_mode": "hybrid",
            "min_experience": 5,
            "max_experience": 8,
            "positions": 2,
            "notice_preference": 60,
        },
        token,
    )
    requisition_id = requisition["id"]
    launched = call("POST", f"/requisitions/{requisition_id}/launch", token=token)
    print(f"launched: {requisition_id} -> {launched['status']}")

    decided: set[str] = set()
    replied: set[str] = set()
    fed: set[str] = set()
    hired = 0
    last_stage = ""
    for _ in range(90):
        detail = call("GET", f"/requisitions/{requisition_id}", token=token)
        pending_all = call("GET", "/approvals?status=pending", token=token)["items"]
        # Only act on gates raised by this requisition or its applications.
        allowed_entities = {requisition_id} | {app["id"] for app in detail["applications"]}
        pending = [
            approval
            for approval in pending_all
            if approval.get("entity_id") in allowed_entities
            or approval.get("subject", {}).get("id") in allowed_entities
        ]
        for approval in pending:
            if approval["id"] in decided:
                continue
            decision: dict = {}
            if approval["kind"] == "shortlist_approval":
                candidates = approval["payload"].get("candidates") or []
                decision = {"selected": [item["application_id"] for item in candidates[:3]]}
            if not approval.get("can_decide"):
                continue
            try:
                call("POST", f"/approvals/{approval['id']}/decide", {"approved": True, "note": "live lifecycle check", "decision": decision}, token)
                decided.add(approval["id"])
                print(f"  gate approved: {approval['kind']}")
            except RuntimeError as error:
                decided.add(approval["id"])
                print(f"  gate skipped ({approval['kind']}): {str(error)[:90]}")

        for application in detail["applications"]:
            if application["stage"] == "contacted" and application["id"] not in replied:
                try:
                    call(
                        "POST",
                        f"/applications/{application['id']}/simulate-reply",
                        {
                            "message": "Interested — 30 days notice, 24 LPA current, looking for 30 LPA. Happy to talk.",
                        },
                        token,
                    )
                    replied.add(application["id"])
                    print(f"  reply injected: {application['candidate']['full_name']}")
                except RuntimeError:
                    pass
            if application["stage"] == "interview" and application["id"] not in fed:
                try:
                    call(
                        "POST",
                        f"/applications/{application['id']}/feedback",
                        {
                            "outcome": "proceed",
                            "scores": {"technical": 4, "communication": 4, "domain": 5},
                            "notes": "Strong microservices depth; confirm client communication.",
                        },
                        token,
                    )
                    fed.add(application["id"])
                    print(f"  scorecard recorded: {application['candidate']['full_name']}")
                except RuntimeError:
                    pass

        stages = {app["stage"]: 0 for app in detail["applications"]}
        for app in detail["applications"]:
            stages[app["stage"]] = stages.get(app["stage"], 0) + 1
        label = ", ".join(f"{stage}:{count}" for stage, count in sorted(stages.items()))
        if label != last_stage:
            print(f"  pipeline: {label}")
            last_stage = label
        hired = stages.get("hired", 0)
        if hired >= 2 and not pending:
            break
        time.sleep(2)

    final = call("GET", f"/requisitions/{requisition_id}", token=token)
    runs = call("GET", f"/workflows/runs?subject_id={requisition_id}", token=token)
    apps = final["applications"]
    print("\n=== RESULT ===")
    print(f"requisition: {final['requisition']['status']}")
    print(f"applications: {len(apps)} · hired: {sum(1 for a in apps if a['stage'] == 'hired')}")
    print(f"sourcing mix: {final['sourcing']}")
    print(f"runs: {runs['total']} · statuses: {runs['counts']}")
    print(f"gateway: {gateway_stats()}")
    for app in apps:
        if app["stage"] == "hired":
            print(f"hired: {app['candidate']['full_name']} · score {round(app['match_score'] or 0)}")
    return 0 if any(a["stage"] == "hired" for a in apps) else 1


if __name__ == "__main__":
    sys.exit(main())
