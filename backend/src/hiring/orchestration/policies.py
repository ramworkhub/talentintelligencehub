"""Policy engine: what an agent may do, and when a human must approve it.

Encoded once here, consulted at every tool boundary (docs/orchestration.md G7).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from hiring.core.config import CONFIG_DIR
from hiring.core.errors import ConfigurationError
from hiring.core.flags import FlagService
from hiring.domain.enums import AutonomyMode

# Tools that change the world outside our database. These can never be executed by an
# `assisted` agent without a recorded human approval.
SIDE_EFFECT_TOOLS = {
    "email.send",
    "whatsapp.send",
    "sms.send",
    "calendar.create_event",
    "offer.release",
    "candidate.reject",
    "storage.write_external",
}


class AgentPolicy(BaseModel):
    label: str = ""
    autonomy: AutonomyMode = AutonomyMode.CONTROLLED
    tools: list[str] = Field(default_factory=list)
    flag: str | None = None
    max_tokens: int = 4000


class PolicyConfig(BaseModel):
    agents: dict[str, AgentPolicy] = Field(default_factory=dict)
    requires_human_approval: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str = ""
    needs_approval: bool = False

    @classmethod
    def allow(cls) -> Decision:
        return cls(True, "allowed")

    @classmethod
    def deny(cls, reason: str, *, needs_approval: bool = False) -> Decision:
        return cls(False, reason, needs_approval)


class PolicyEngine:
    def __init__(self, config: PolicyConfig, flags: FlagService) -> None:
        self._config = config
        self._flags = flags

    @classmethod
    def load(cls, flags: FlagService, path: Path | None = None) -> PolicyEngine:
        path = path or (CONFIG_DIR / "agents.yaml")
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        try:
            config = PolicyConfig.model_validate(raw)
        except Exception as exc:  # noqa: BLE001
            raise ConfigurationError(f"invalid agents.yaml: {exc}") from exc
        return cls(config, flags)

    def policy(self, agent_key: str) -> AgentPolicy:
        policy = self._config.agents.get(agent_key)
        if policy is None:
            raise ConfigurationError(f"no policy for agent '{agent_key}'")
        return policy

    def requires_human(self, tool: str) -> bool:
        return tool in self._config.requires_human_approval

    def check(
        self,
        agent_key: str,
        tool: str,
        *,
        org_id: str,
        session: Any = None,
        approvals_granted: set[str] | None = None,
    ) -> Decision:
        policy = self.policy(agent_key)
        approvals_granted = approvals_granted or set()
        if tool not in policy.tools:
            return Decision.deny(f"tool '{tool}' not granted to agent '{agent_key}'")
        if self.requires_human(tool) and tool not in approvals_granted:
            return Decision.deny(f"'{tool}' requires human approval", needs_approval=True)
        if tool in SIDE_EFFECT_TOOLS and policy.autonomy == AutonomyMode.ASSISTED:
            if tool not in approvals_granted:
                return Decision.deny(
                    f"agent '{agent_key}' is assisted-mode; '{tool}' needs recorded approval",
                    needs_approval=True,
                )
        if policy.flag and tool in SIDE_EFFECT_TOOLS:
            if not self._flags.is_enabled(policy.flag, org_id=org_id, session=session):
                if tool not in approvals_granted:
                    return Decision.deny(
                        f"flag '{policy.flag}' is off; '{tool}' needs recorded approval",
                        needs_approval=True,
                    )
        return Decision.allow()

    def autonomy(self, agent_key: str) -> AutonomyMode:
        return self.policy(agent_key).autonomy
