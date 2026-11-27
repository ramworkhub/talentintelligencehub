"""Workflow definitions: declarative, versioned, validated at load time."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from hiring.core.config import CONFIG_DIR
from hiring.core.errors import ConfigurationError


def resolve_path(data: dict[str, Any], path: str) -> Any:
    current: Any = data
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


class When(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    op: Literal["eq", "ne", "in", "nin", "gte", "lte", "truthy", "exists", "contains"] = "truthy"
    value: Any = None

    def evaluate(self, context: dict[str, Any]) -> bool:
        left = resolve_path(context, self.path)
        right = self.value
        match self.op:
            case "eq":
                return left == right
            case "ne":
                return left != right
            case "in":
                return left in (right or [])
            case "nin":
                return left not in (right or [])
            case "gte":
                return left is not None and left >= right
            case "lte":
                return left is not None and left <= right
            case "exists":
                return left is not None
            case "contains":
                return left is not None and right in left
            case _:
                return bool(left)


class ApprovalSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    role: str = "recruiter"
    sla_hours: int = 24
    title: str = ""
    require_selection: bool = False
    skip_when_flag: str | None = None


class Route(BaseModel):
    model_config = ConfigDict(extra="forbid")

    when: When
    next: str


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["agent", "gate", "fanout", "join", "signal", "router", "end"]
    agent: str | None = None
    next: str | None = None
    approval: ApprovalSpec | None = None
    on_approve: str | None = None
    on_reject: str | None = None
    over: str | None = None
    child_definition: str | None = None
    child_key: str | None = None
    wait: bool = True
    signal: str | None = None
    on_signal: str | None = None
    timeout_minutes: int | None = None
    on_timeout: str | None = None
    on_complete: str | None = None
    routes: list[Route] = Field(default_factory=list)
    default: str | None = None
    outcome: str = "completed"
    when: When | None = None
    description: str = ""

    def edges(self) -> set[str]:
        out = {
            e
            for e in (
                self.next,
                self.on_approve,
                self.on_reject,
                self.default,
                self.on_timeout,
                self.on_complete,
                self.on_signal,
            )
            if e
        }
        out |= {r.next for r in self.routes}
        return out


class WorkflowDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    version: int = 1
    description: str = ""
    start: str
    nodes: dict[str, Node]

    @model_validator(mode="after")
    def _validate(self) -> WorkflowDefinition:
        if self.start not in self.nodes:
            raise ValueError(f"{self.key}: start node '{self.start}' not defined")
        for name, node in self.nodes.items():
            for edge in node.edges():
                if edge not in self.nodes:
                    raise ValueError(f"{self.key}.{name}: edge '{edge}' not defined")
            if node.type == "agent" and not node.agent:
                raise ValueError(f"{self.key}.{name}: agent node requires 'agent'")
            if node.type == "gate" and not node.approval:
                raise ValueError(f"{self.key}.{name}: gate requires approval spec")
            if node.type == "fanout" and not (node.over and node.child_definition and node.child_key):
                raise ValueError(f"{self.key}.{name}: fanout requires over/child_definition/child_key")
            if node.type == "signal" and not (node.signal and node.on_timeout):
                raise ValueError(f"{self.key}.{name}: signal requires 'signal' and 'on_timeout'")
            if node.type in ("agent", "fanout", "join", "router") and not (
                node.next or node.routes or node.on_complete
            ):
                raise ValueError(f"{self.key}.{name}: node has no outgoing edge")
            if node.type == "end" and node.edges():
                raise ValueError(f"{self.key}.{name}: end node cannot have edges")
        # every non-start node must be reachable
        seen: set[str] = set()
        stack = [self.start]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            stack.extend(self.nodes[cur].edges())
        unreachable = set(self.nodes) - seen
        if unreachable:
            raise ValueError(f"{self.key}: unreachable nodes {sorted(unreachable)}")
        return self


class DefinitionRegistry:
    def __init__(self, directory: Path | None = None) -> None:
        self._dir = directory or (CONFIG_DIR / "workflows")
        self._defs: dict[tuple[str, int], WorkflowDefinition] = {}
        self.load()

    def load(self) -> None:
        defs: dict[tuple[str, int], WorkflowDefinition] = {}
        for path in sorted(self._dir.glob("*.yaml")):
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
            try:
                definition = WorkflowDefinition.model_validate(raw)
            except Exception as exc:  # noqa: BLE001 - re-raised as configuration error
                raise ConfigurationError(f"invalid workflow {path.name}: {exc}") from exc
            defs[(definition.key, definition.version)] = definition
        if not defs:
            raise ConfigurationError(f"no workflow definitions found in {self._dir}")
        self._defs = defs

    def get(self, key: str, version: int | None = None) -> WorkflowDefinition:
        if version is not None:
            if (key, version) not in self._defs:
                raise ConfigurationError(f"workflow {key} v{version} not found")
            return self._defs[(key, version)]
        versions = [v for (k, v) in self._defs if k == key]
        if not versions:
            raise ConfigurationError(f"workflow {key} not found")
        return self._defs[(key, max(versions))]

    def all(self) -> list[WorkflowDefinition]:
        return sorted(self._defs.values(), key=lambda d: (d.key, d.version))
