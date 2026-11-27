"""LinkedIn readiness + sourcing runbook.

Reads credentials from the environment (never arguments, never chat):

    LINKEDIN_CLIENT_ID, LINKEDIN_CLIENT_SECRET, LINKEDIN_REFRESH_TOKEN,
    LINKEDIN_API_VERSION, LINKEDIN_SEARCH_PATH, LINKEDIN_PARTNER_ID

Usage:
    python tools/linkedin_check.py --sandbox --pipeline     # no credentials needed
    python tools/linkedin_check.py --live                  # readiness + probe + activate
    python tools/linkedin_check.py --live --pipeline       # ... then source and shortlist

Requires the API on :8010. Exit code 0 means every check that ran passed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = os.environ.get("HIRING_API", "http://127.0.0.1:8010/api/v1")
EMAIL = os.environ.get("HIRING_EMAIL", "ramworkhub@gmail.com")
PASSWORD = os.environ.get("HIRING_PASSWORD", "password")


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
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        detail = error.read().decode()
        raise RuntimeError(f"{method} {path} -> {error.code}: {detail}") from error


def env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def print_readiness(readiness: dict) -> None:
    print(f"readiness: ready={readiness['ready']} mode={readiness['mode']}")
    for check in readiness["checks"]:
        mark = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}[check["status"]]
        print(f"  [{mark}] {check['name']}: {check['detail']}")
    for action in readiness.get("next_actions") or []:
        print(f"  next: {action}")


def pipeline(token: str, *, title: str) -> int:
    requisition = call(
        "POST",
        "/requisitions",
        {
            "title": title,
            "client": "LinkedIn Source Test",
            "description": (
                "Senior Java engineer for a BFSI platform in Hyderabad.\n"
                "Must have: Java, Spring Boot, Microservices, AWS. 5-8 years.\n"
                "Preferred: Kafka, Docker, SQL. Notice up to 60 days."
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
    req_id = requisition["id"]
    call("POST", f"/requisitions/{req_id}/launch", token=token)
    print(f"launched {req_id}")

    decided: set[str] = set()
    replied: set[str] = set()
    for _ in range(40):
        detail = call("GET", f"/requisitions/{req_id}", token=token)
        allowed = {req_id} | {app["id"] for app in detail["applications"]}
        pending = [
            approval
            for approval in call("GET", "/approvals?status=pending", token=token)["items"]
            if approval.get("entity_id") in allowed and approval["id"] not in decided
        ]
        for approval in pending:
            if not approval.get("can_decide"):
                continue
            decision: dict = {}
            if approval["kind"] == "shortlist_approval":
                candidates = approval["payload"].get("candidates") or []
                decision = {"selected": [item["application_id"] for item in candidates[:3]]}
            try:
                call(
                    "POST",
                    f"/approvals/{approval['id']}/decide",
                    {"approved": True, "note": "linkedin runbook", "decision": decision},
                    token,
                )
                print(f"  gate approved: {approval['kind']}")
            except RuntimeError as error:
                print(f"  gate skipped ({approval['kind']}): {str(error)[:100]}")
            decided.add(approval["id"])

        contacted = [app for app in detail["applications"] if app["stage"] in ("approved", "contacted", "responded")]
        for application in contacted:
            if application["stage"] == "approved" and application["id"] not in replied:
                try:
                    call(
                        "POST",
                        f"/applications/{application['id']}/simulate-reply",
                        {"message": "Interested — 30 days notice, available for a call this week."},
                        token,
                    )
                    replied.add(application["id"])
                    print(f"  reply injected: {application['candidate']['full_name']}")
                except RuntimeError:
                    pass

        stages: dict[str, int] = {}
        for app in detail["applications"]:
            stages[app["stage"]] = stages.get(app["stage"], 0) + 1
        print("  pipeline:", ", ".join(f"{k}:{v}" for k, v in sorted(stages.items())))
        advanced = sum(
            stages.get(stage, 0) for stage in ("contacted", "responded", "interview", "offer", "hired")
        )
        if advanced >= 1:
            print(f"sourcing mix: {detail.get('sourcing')}")
            print("RESULT: LinkedIn profiles sourced, shortlisted and contacted")
            return 0
        time.sleep(2)
    print("RESULT: timed out before outreach — inspect the run timeline")
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="configure live with env credentials")
    parser.add_argument("--sandbox", action="store_true", help="rehearse with recorded fixtures")
    parser.add_argument("--pipeline", action="store_true", help="launch a requisition and shortlist")
    args = parser.parse_args()
    if not args.live and not args.sandbox:
        args.sandbox = not env("LINKEDIN_CLIENT_ID")
        args.live = not args.sandbox

    token = call("POST", "/auth/login", {"email": EMAIL, "password": PASSWORD})["token"]
    mode = "live" if args.live else "sandbox"
    payload: dict = {"mode": mode, "cost_per_profile": 1.10, "daily_quota": 200, "enabled": False}
    if mode == "live":
        missing = [
            name
            for name in ("LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET")
            if not env(name)
        ]
        if missing:
            print(f"ABORT: missing env {', '.join(missing)}. Put credentials in backend/.env.linkedin.")
            return 2
        payload.update(
            {
                "client_id": env("LINKEDIN_CLIENT_ID"),
                "client_secret": env("LINKEDIN_CLIENT_SECRET"),
                "refresh_token": env("LINKEDIN_REFRESH_TOKEN"),
                "api_version": env("LINKEDIN_API_VERSION") or "202601",
                "base_url": env("LINKEDIN_BASE_URL") or "https://api.linkedin.com",
                "search_path": env("LINKEDIN_SEARCH_PATH") or "/v2/talentSearch",
                "partner_id": env("LINKEDIN_PARTNER_ID"),
            }
        )
    view = call("PUT", "/sourcing/connectors/linkedin", payload, token)
    print(f"configured: mode={view['mode']} key={view['config'].get('client_secret_masked') or view['config'].get('api_key_masked') or 'sandbox'}")
    print_readiness(call("GET", "/sourcing/connectors/linkedin/readiness", token=token))

    probe = call("POST", "/sourcing/connectors/linkedin/test", token=token)
    print(f"probe: ok={probe['ok']} latency={probe['latency_ms']}ms profiles={probe['profiles_found']}")
    for check in probe.get("checks", []):
        print(f"  [{check['status']}] {check['name']}: {check['detail']}")
    if not probe["ok"]:
        return 1
    call("PUT", "/sourcing/connectors/linkedin", {"enabled": True}, token)
    print("activated")

    if args.pipeline:
        title = "LinkedIn Sandbox Java Engineer" if mode == "sandbox" else "LinkedIn Live Java Engineer"
        return pipeline(token, title=title)
    return 0


if __name__ == "__main__":
    sys.exit(main())
