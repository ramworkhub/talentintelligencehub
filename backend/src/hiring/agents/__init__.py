"""Importing this package registers every agent implementation."""

from __future__ import annotations

from hiring.agents import (  # noqa: F401
    engagement,
    intake,
    interview_intelligence,
    jd,
    matching,
    parsing,
    preboarding,
    response,
    scheduling,
    screening,
    sourcing,
)
from hiring.agents.base import (
    Agent,
    AgentResult,
    Effect,
    agent_class,
    build_agent,
    register_agent,
    registered_agents,
)

__all__ = [
    "Agent",
    "AgentResult",
    "Effect",
    "agent_class",
    "build_agent",
    "register_agent",
    "registered_agents",
]
