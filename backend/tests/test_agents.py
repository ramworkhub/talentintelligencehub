from __future__ import annotations

from typing import Any

import pytest

from hiring.agents import build_agent
from hiring.agents.matching import MatchInput
from hiring.agents.parsing import ParseInput
from hiring.agents.screening import ScreenInput
from hiring.agents.sourcing import SourcingInput
from hiring.container import Container
from hiring.orchestration.policies import PolicyEngine
from hiring.orchestration.runtime import AgentContext

RESUME = """RAVI KUMAR
Senior Software Engineer | Hyderabad | 7.4 years
Email: ravi.kumar@example.com | Phone: +91 9876543210

SUMMARY
7.4 years building Java microservices for BFSI clients using Spring Boot and AWS.

CORE SKILLS
Java, Spring Boot, Microservices, AWS, Kafka, Docker, PostgreSQL, REST

EXPERIENCE
Senior Software Engineer, Infosys (2020 - Present)
- Led payments modernisation for a banking client.
- Reduced p95 latency by 38%.

Software Engineer, TCS (2017 - 2020)
- Built reconciliation services.

EDUCATION
B.Tech in Computer Science, JNTU, 2016

NOTICE PERIOD
45 days
"""


def ctx(container: Container, agent_key: str, *, granted: set[str] | None = None) -> AgentContext:
    return AgentContext(
        org_id="org_acme",
        run_id="run_test",
        step_id="step_test",
        agent_key=agent_key,
        clock=container.clock,
        flags=container.flags,
        settings=container.settings,
        policy=container.policies,
        llm=container.integrations.llm,
        sources=container.integrations.available_sources(org_id="org_acme"),
        messaging={"email": container.integrations.messaging("email")},
        calendar=container.integrations.calendar,
        approvals_granted=granted or set(),
    )


def test_parsing_extracts_structured_profile(container: Container) -> None:
    agent = build_agent("resume_parsing", ctx(container, "resume_parsing"))
    result, _ = agent.run(
        {"application_id": "app_1", "candidate_id": "cand_1", "resume_text": RESUME, "candidate": {}}
    )
    parsed = result.parsed
    assert parsed["total_experience"] == 7.4
    assert {"Java", "Spring Boot", "AWS"} <= set(parsed["skills"])
    assert parsed["notice_days"] == 45
    assert "BFSI" in parsed["domains"] or "Banking" in parsed["domains"]
    assert result.confidence >= 0.8
    assert result.effects[0].kind == "record_parse"


def test_matching_scores_evidence_and_reports_gaps(container: Container) -> None:
    agent = build_agent("matching", ctx(container, "matching"))
    criteria = {
        "must_have": ["Java", "Spring Boot", "Microservices", "AWS"],
        "nice_to_have": ["Kafka", "Docker"],
        "min_experience": 5,
        "max_experience": 8,
        "location": "Hyderabad",
        "notice_preference": 60,
        "domains": ["BFSI"],
    }
    strong, _ = agent.run(
        {
            "requisition_id": "req_1",
            "application_id": "app_1",
            "criteria": criteria,
            "requisition": {"title": "Java Developer", "description": "Java Spring Boot microservices AWS"},
            "candidate": {"full_name": "Ravi", "skills": ["Java", "Spring Boot", "Microservices", "AWS"]},
            "parsed": {
                "full_name": "Ravi",
                "email": "ravi@example.com",
                "current_title": "Senior Engineer",
                "total_experience": 7.4,
                "skills": ["Java", "Spring Boot", "Microservices", "AWS", "Kafka"],
                "domains": ["BFSI"],
                "location": "Hyderabad",
                "notice_days": 45,
            },
            "resume_text": RESUME,
            "parse_confidence": 1.0,
        }
    )
    weak, _ = agent.run(
        {
            "requisition_id": "req_1",
            "application_id": "app_2",
            "criteria": criteria,
            "requisition": {"title": "Java Developer", "description": "Java Spring Boot microservices AWS"},
            "candidate": {"full_name": "Asha"},
            "parsed": {
                "full_name": "Asha",
                "total_experience": 2.0,
                "skills": ["HTML", "CSS"],
                "notice_days": 120,
                "location": "Kolkata",
            },
            "resume_text": "Frontend developer with HTML and CSS.",
            "parse_confidence": 0.4,
        }
    )
    assert strong.score > weak.score
    assert strong.score >= 70
    assert weak.score < 45
    assert strong.missing_skills == []
    assert weak.missing_skills
    assert "not predicted performance" in strong.summary
    assert strong.breakdown["must_have_skills"]["weight"] == pytest.approx(0.35)


def test_matching_ignores_non_job_attributes(container: Container) -> None:
    agent = build_agent("matching", ctx(container, "matching"))
    payload = {
        "requisition_id": "req_1",
        "application_id": "app_1",
        "criteria": {"must_have": ["Java"], "min_experience": 0, "max_experience": 20},
        "candidate": {},
        "parsed": {"skills": ["Java"], "total_experience": 5},
        "gender": "female",
        "age": 29,
        "photo_url": "http://example.com/x.jpg",
    }
    validated = MatchInput.model_validate(payload)
    assert not hasattr(validated, "gender")
    assert not hasattr(validated, "age")
    result, _ = agent.run(payload)
    assert result.score > 0


def test_screening_knocks_out_below_minimum(container: Container) -> None:
    agent = build_agent("screening", ctx(container, "screening"))
    result, _ = agent.run(
        {
            "application_id": "app_1",
            "criteria": {"min_experience": 6, "must_have": ["Java", "Spring Boot", "AWS"]},
            "match": {"missing_skills": ["AWS"], "confidence": 0.9},
            "parsed": {"total_experience": 2.0, "notice_days": 30, "location": "Hyderabad"},
            "candidate": {},
        }
    )
    assert result.passed is False
    assert "experience_below_minimum" in result.flags
    assert result.effects[0].payload["passed"] is False


def test_sourcing_deduplicates_across_connectors(container: Container) -> None:
    agent = build_agent("sourcing", ctx(container, "sourcing"))
    result, _ = agent.run(
        {
            "requisition_id": "req_java_bfsi",
            "criteria": {
                "must_have": ["Java", "Spring Boot", "Microservices", "AWS"],
                "nice_to_have": ["Kafka"],
                "min_experience": 5,
                "max_experience": 8,
                "location": "Hyderabad",
            },
            "parsed": {"titles": ["Java Developer"], "location": "Hyderabad"},
            "connectors": ["naukri", "linkedin", "indeed"],
            "limit": 20,
        }
    )
    assert result.sourced > 0
    emails = [effect.payload["candidate"]["email"] for effect in result.effects]
    assert len(emails) == len(set(emails))
    assert set(result.per_connector) == {"naukri", "linkedin", "indeed"}


def test_engagement_draft_includes_opt_out_and_effect(container: Container) -> None:
    agent = build_agent("candidate_engagement", ctx(container, "candidate_engagement"))
    result, _ = agent.run(
        {
            "mode": "draft",
            "requisition": {"title": "Java Developer", "client": "NorthBank", "location": "Hyderabad"},
            "criteria": {"must_have": ["Java", "Spring Boot"]},
            "targets": [{"application_id": "app_1", "name": "Ravi Kumar", "matched_skills": ["Java"]}],
        }
    )
    assert len(result.drafts) == 1
    assert "one-line reply" in result.drafts[0]["body"]
    assert result.effects[0].kind == "draft_message"


def test_policy_denies_unapproved_send_for_assisted_agent(container: Container) -> None:
    engine = PolicyEngine.load(container.flags)
    denied = engine.check("candidate_engagement", "email.send", org_id="org_acme")
    assert denied.allowed is False and denied.needs_approval is True
    allowed = engine.check(
        "candidate_engagement", "email.send", org_id="org_acme", approvals_granted={"email.send"}
    )
    assert allowed.allowed is True
    unknown = engine.check("nope", "email.send", org_id="org_acme") if False else None
    with pytest.raises(Exception):
        engine.check("not_an_agent", "email.send", org_id="org_acme")


def test_sourcing_input_requires_requisition_id(container: Container) -> None:
    with pytest.raises(Exception):
        SourcingInput.model_validate({"criteria": {}})


def test_parse_input_defaults(container: Container) -> None:
    validated = ParseInput.model_validate({"application_id": "a", "candidate_id": "c"})
    assert validated.resume_text == ""
    data: dict[str, Any] = validated.model_dump()
    assert data["candidate"] == {}
