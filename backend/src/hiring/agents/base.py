from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from hiring.core.errors import ConfigurationError, StepError
from hiring.orchestration.runtime import AgentContext, ToolCall

EffectKind = Literal[
    "source_candidate",
    "upsert_candidate",
    "create_application",
    "update_requisition",
    "record_parse",
    "record_match",
    "record_screening",
    "mark_shortlisted",
    "update_stage",
    "draft_message",
    "send_message",
    "schedule_interview",
    "confirm_interview",
    "draft_offer",
    "release_offer",
    "note",
]


class Effect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: EffectKind
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_hint: str | None = None


class AgentResult(BaseModel):
    model_config = ConfigDict(extra="allow")

    effects: list[Effect] = Field(default_factory=list)
    notes: str = ""
    metrics: dict[str, Any] = Field(default_factory=dict)
    usage_tokens: int = 0
    usage_cost_usd: float = 0.0


class Agent(ABC):
    key: ClassVar[str]
    label: ClassVar[str] = ""
    input_model: ClassVar[type[BaseModel]]
    output_model: ClassVar[type[BaseModel]] = AgentResult

    def __init__(self, ctx: AgentContext) -> None:
        self.ctx = ctx

    @abstractmethod
    def execute(self, payload: BaseModel) -> AgentResult: ...

    def run(self, raw_input: dict[str, Any]) -> tuple[AgentResult, list[ToolCall]]:
        try:
            payload = self.input_model.model_validate(raw_input)
        except ValidationError as exc:
            raise StepError(f"{self.key}: invalid input {exc.errors()[:3]}", kind="validation") from exc
        try:
            result = self.execute(payload)
        except StepError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise StepError(f"{self.key}: {type(exc).__name__}: {exc}", kind="terminal") from exc
        if not isinstance(result, AgentResult):
            raise StepError(f"{self.key}: agent returned {type(result)}", kind="validation")
        try:
            validated = self.output_model.model_validate(result.model_dump())
        except ValidationError as exc:
            raise StepError(f"{self.key}: invalid output {exc.errors()[:3]}", kind="validation") from exc
        return validated, list(self.ctx.tool_calls)  # type: ignore[return-value]


_REGISTRY: dict[str, type[Agent]] = {}


def register_agent(cls: type[Agent]) -> type[Agent]:
    if not getattr(cls, "key", None):
        raise ConfigurationError(f"{cls.__name__} missing key")
    if cls.key in _REGISTRY:
        raise ConfigurationError(f"duplicate agent key {cls.key}")
    _REGISTRY[cls.key] = cls
    return cls


def agent_class(key: str) -> type[Agent]:
    if key not in _REGISTRY:
        raise ConfigurationError(f"unknown agent '{key}'")
    return _REGISTRY[key]


def registered_agents() -> dict[str, type[Agent]]:
    return dict(_REGISTRY)


def build_agent(key: str, ctx: AgentContext) -> Agent:
    return agent_class(key)(ctx)
