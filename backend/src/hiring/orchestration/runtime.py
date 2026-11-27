from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, TypeVar

from hiring.core.config import Settings
from hiring.core.errors import Forbidden, StepError
from hiring.core.flags import FlagService
from hiring.core.logging import get_logger
from hiring.integrations.ports import CalendarPort, LLMProvider, MessagingPort, SourceAdapter
from hiring.orchestration.policies import PolicyEngine

logger = get_logger(__name__)

T = TypeVar("T")


@dataclass
class ToolCall:
    tool: str
    status: str
    request: dict[str, Any] = field(default_factory=dict)
    response: dict[str, Any] = field(default_factory=dict)
    cost_usd: float = 0.0
    error: str | None = None


@dataclass
class AgentContext:
    """Everything an agent may touch. Constructed per step; never persisted."""

    org_id: str
    run_id: str
    step_id: str
    agent_key: str
    clock: Any
    flags: FlagService
    settings: Settings
    policy: PolicyEngine
    llm: LLMProvider
    sources: dict[str, SourceAdapter]
    messaging: dict[str, MessagingPort]
    calendar: CalendarPort
    approvals_granted: set[str] = field(default_factory=set)
    tool_calls: list[ToolCall] = field(default_factory=list)
    trace_id: str = ""

    def now(self) -> datetime:
        return self.clock.now()

    def flag(self, key: str) -> bool:
        return self.flags.is_enabled(key, org_id=self.org_id)

    def source(self, key: str) -> SourceAdapter:
        if key not in self.sources:
            raise StepError(f"source adapter '{key}' unavailable", kind="configuration")
        return self.sources[key]

    def call_tool(self, name: str, fn: Callable[..., T], /, **kwargs: Any) -> T:
        decision = self.policy.check(
            self.agent_key, name, org_id=self.org_id, approvals_granted=self.approvals_granted
        )
        request_summary = {k: (v if isinstance(v, (str, int, float, bool)) else str(type(v))) for k, v in kwargs.items()}
        if not decision.allowed:
            self.tool_calls.append(ToolCall(name, "denied", request_summary, error=decision.reason))
            raise StepError(decision.reason, kind="policy")
        try:
            result = fn(**kwargs)
        except StepError as exc:
            self.tool_calls.append(ToolCall(name, "failed", request_summary, error=exc.message))
            raise
        except Exception as exc:  # noqa: BLE001
            self.tool_calls.append(ToolCall(name, "failed", request_summary, error=str(exc)))
            raise StepError(f"{name} failed: {exc}", kind="transient") from exc
        response = result if isinstance(result, dict) else {"ok": True}
        self.tool_calls.append(ToolCall(name, "ok", request_summary, response))
        return result

    def require_flag(self, key: str) -> None:
        if not self.flag(key):
            raise Forbidden(f"feature disabled: {key}")
