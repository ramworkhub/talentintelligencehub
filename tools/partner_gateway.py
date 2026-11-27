"""Local partner gateway — a stand-in vendor API for exercising the live adapter.

This is NOT a scraper and NOT a vendor emulator for production use. It implements the documented
partner contract (`docs/api.md`, `integrations/live.py`) so the *live* code path — HTTP, bearer auth,
payload mapping, quota, failure handling — can be tested without a commercial agreement.

Run:
    cd backend && PYTHONPATH=src ../.venv/Scripts/python.exe ../tools/partner_gateway.py

Then in the UI: Job boards → Naukri → mode live → base URL http://127.0.0.1:8020 -> test -> activate.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel

API_KEY = os.environ.get("PARTNER_GATEWAY_KEY", "live-test-key")
app = FastAPI(title="Partner Gateway (dev)", version="0.1.0")
STATS = {"search_calls": 0, "health_calls": 0, "last_query": None, "unauthorized": 0}


def _resume(name: str, title: str, years: float, skills: list[str], city: str, notice: int) -> str:
    return f"""{name.upper()}
{title} | {city} | {years} years
Email: {name.lower().replace(' ', '.')}@partner.example | Phone: +91 9000000000

SUMMARY
{years} years building Java microservices for BFSI clients. Hands-on with {', '.join(skills[:6])}.

CORE SKILLS
{', '.join(skills)}

EXPERIENCE
{title}, Northstar Systems (2020 - Present)
- Led payments modernisation for a banking client.
- Reduced p95 latency by 35%.

Software Engineer, Orbit Labs (2017 - 2020)
- Built reconciliation services processing 1M records daily.

EDUCATION
B.Tech in Computer Science, JNTU, 2015

NOTICE PERIOD
{notice} days

PREFERRED LOCATION
{city}
"""


BASE_SKILLS = ["Java", "Spring Boot", "Microservices", "AWS", "Kafka", "SQL", "REST", "Docker"]
PROFILES = [
    {
        "external_id": f"PG-{1000 + index}",
        "full_name": name,
        "email": f"{name.lower().replace(' ', '.')}@partner.example",
        "phone": "+91 9000000000",
        "location": city,
        "current_title": title,
        "current_employer": "Northstar Systems",
        "total_experience": years,
        "relevant_experience": max(1.0, years - 0.5),
        "notice_days": notice,
        "current_ctc": int(years * 240000),
        "expected_ctc": int(years * 320000),
        "skills": BASE_SKILLS[: 5 + (index % 3)],
        "domains": ["BFSI"],
        "education": [{"degree": "B.Tech", "field": "Computer Science", "institution": "JNTU", "year": 2015}],
        "resume_text": _resume(name, title, years, BASE_SKILLS, city, notice),
        "consent": {
            "purpose": "recruitment",
            "channel": "email",
            "basis": "partner_consent",
            "granted_at": datetime.now(UTC).isoformat(),
        },
        "meta": {"partner": "gateway", "open_to_work": True},
    }
    for index, (name, title, years, city, notice) in enumerate(
        [
            ("Arjun Mehta", "Senior Java Engineer", 7.2, "Hyderabad", 30),
            ("Sneha Kulkarni", "Java Technical Lead", 8.1, "Pune", 45),
            ("Rohit Sharma", "Backend Engineer", 5.4, "Hyderabad", 30),
            ("Ananya Iyer", "Senior Software Engineer", 6.8, "Bengaluru", 60),
            ("Karthik Reddy", "Java Developer", 5.0, "Hyderabad", 30),
            ("Meera Nair", "Lead Engineer", 9.0, "Chennai", 60),
            ("Vikram Singh", "Full Stack Engineer", 6.1, "Hyderabad", 45),
            ("Divya Menon", "Senior Java Developer", 7.7, "Bengaluru", 30),
            ("Sandeep Rao", "Backend Lead", 8.4, "Pune", 90),
            ("Priya Patel", "Java Engineer", 5.6, "Hyderabad", 30),
            ("Nikhil Joshi", "Microservices Engineer", 6.3, "Hyderabad", 45),
            ("Ishita Bose", "Senior Backend Engineer", 7.0, "Kolkata", 60),
        ]
    )
]


class SearchBody(BaseModel):
    requisition_id: str = ""
    titles: list[str] = []
    must_skills: list[str] = []
    nice_skills: list[str] = []
    location: str = ""
    min_experience: float = 0
    max_experience: float = 40
    domains: list[str] = []
    limit: int = 25
    boolean: str = ""
    exclude_external_ids: list[str] = []


def _auth(authorization: str | None, partner_id: str | None) -> None:
    if not authorization or not authorization.startswith("Bearer "):
        STATS["unauthorized"] += 1
        raise HTTPException(status_code=401, detail="missing bearer token")
    if authorization.removeprefix("Bearer ").strip() != API_KEY:
        STATS["unauthorized"] += 1
        raise HTTPException(status_code=403, detail="invalid partner credentials")
    if partner_id is not None and not partner_id.strip():
        raise HTTPException(status_code=401, detail="missing partner id")


@app.get("/health")
def health(authorization: str | None = Header(default=None), x_partner_id: str | None = Header(default=None)):
    _auth(authorization, x_partner_id)
    STATS["health_calls"] += 1
    return {"ok": True, "vendor": "partner-gateway", "corpus": len(PROFILES)}


@app.post("/search")
def search(
    body: SearchBody,
    authorization: str | None = Header(default=None),
    x_partner_id: str | None = Header(default=None),
):
    _auth(authorization, x_partner_id)
    STATS["search_calls"] += 1
    STATS["last_query"] = body.model_dump()

    must = {skill.lower() for skill in body.must_skills}
    excluded = set(body.exclude_external_ids)
    scored: list[tuple[float, dict]] = []
    for profile in PROFILES:
        if profile["external_id"] in excluded:
            continue
        skills = {skill.lower() for skill in profile["skills"]}
        hits = len(must & skills)
        if must and hits < max(1, len(must) // 2):
            continue
        if body.min_experience and profile["total_experience"] < body.min_experience - 2:
            continue
        if body.max_experience and profile["total_experience"] > body.max_experience + 3:
            continue
        score = hits * 2 + (1.5 if body.location and body.location.lower() in profile["location"].lower() else 0)
        scored.append((score, profile))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["external_id"]))
    selected = [profile for _, profile in scored[: max(1, min(body.limit, 25))]]
    return {
        "profiles": selected,
        "cost_usd": round(len(selected) * 0.35, 2),
        "truncated": len(scored) > len(selected),
        "meta": {"vendor": "partner-gateway", "available": len(scored)},
    }


@app.get("/_stats")
def stats():
    return STATS


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8020, log_level="warning")
