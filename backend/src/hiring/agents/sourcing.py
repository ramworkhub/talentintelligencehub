from __future__ import annotations

from dataclasses import asdict, replace
from typing import Any

from pydantic import BaseModel, Field

from hiring.agents.base import Agent, AgentResult, Effect, register_agent
from hiring.integrations.ports import SearchQuery


class SourcingInput(BaseModel):
    requisition_id: str
    criteria: dict[str, Any] = Field(default_factory=dict)
    parsed: dict[str, Any] = Field(default_factory=dict)
    connectors: list[str] = Field(default_factory=list)
    limit: int = 40
    exclude_external_ids: list[str] = Field(default_factory=list)


class SourcingOutput(AgentResult):
    sourced: int = 0
    per_connector: dict[str, int] = Field(default_factory=dict)
    boolean: str = ""


@register_agent
class SourcingAgent(Agent):
    key = "sourcing"
    label = "Sourcing"
    input_model = SourcingInput
    output_model = SourcingOutput

    def execute(self, payload: SourcingInput) -> SourcingOutput:
        criteria = payload.criteria or {}
        query = self._query(payload, criteria)
        connectors = payload.connectors or list(self.ctx.sources)
        per_connector: dict[str, int] = {}
        seen_emails: set[str] = set()
        effects: list[Effect] = []
        cost = 0.0
        iterations = 0

        for connector in connectors:
            if len(effects) >= payload.limit:
                break
            try:
                adapter = self.ctx.source(connector)
            except Exception:  # noqa: BLE001 - connector disabled by flag
                per_connector[connector] = 0
                continue
            remaining = payload.limit - len(effects)
            result = self.ctx.call_tool(
                "source.search",
                adapter.search,
                query=replace(query, limit=min(remaining, 25)),
            )
            added = 0
            for profile in result.profiles:
                key = profile.email.lower()
                if key in seen_emails:
                    continue
                seen_emails.add(key)
                effects.append(
                    Effect(
                        kind="source_candidate",
                        payload={
                            "requisition_id": payload.requisition_id,
                            "candidate": asdict(profile),
                            "channel": connector,
                            "external_id": profile.external_id,
                            "cost_usd": 0.0,
                            "retrieved_at": self.ctx.now().isoformat(),
                        },
                        idempotency_hint=f"{connector}:{profile.external_id}",
                    )
                )
                added += 1
            per_connector[connector] = added
            cost += result.cost_usd
            iterations += 1

        # Iterative broadening: if the pool is thin, relax nice-to-haves and widen experience.
        if len(effects) < max(5, payload.limit // 3) and self.ctx.flag("sourcing.iterative_broadening"):
            broad = replace(
                query,
                must_skills=query.must_skills[:2],
                nice_skills=[],
                min_experience=max(0.0, query.min_experience - 2),
                max_experience=query.max_experience + 2,
            )
            for connector in connectors:
                if len(effects) >= payload.limit:
                    break
                try:
                    adapter = self.ctx.source(connector)
                except Exception:  # noqa: BLE001
                    continue
                result = self.ctx.call_tool(
                    "source.search", adapter.search, query=replace(broad, limit=10)
                )
                for profile in result.profiles:
                    key = profile.email.lower()
                    if key in seen_emails:
                        continue
                    seen_emails.add(key)
                    effects.append(
                        Effect(
                            kind="source_candidate",
                            payload={
                                "requisition_id": payload.requisition_id,
                                "candidate": asdict(profile),
                                "channel": connector,
                                "external_id": profile.external_id,
                                "cost_usd": 0.0,
                                "retrieved_at": self.ctx.now().isoformat(),
                                "broadened": True,
                            },
                            idempotency_hint=f"{connector}:{profile.external_id}",
                        )
                    )
                    per_connector[connector] = per_connector.get(connector, 0) + 1

        return SourcingOutput(
            sourced=len(effects),
            per_connector=per_connector,
            boolean=query.boolean,
            effects=effects,
            notes=f"Sourced {len(effects)} profiles across {iterations} connector queries.",
            metrics={"connectors": per_connector, "cost_usd": round(cost, 4)},
            usage_cost_usd=cost,
        )

    def _query(self, payload: SourcingInput, criteria: dict[str, Any]) -> SearchQuery:
        parsed = payload.parsed or {}
        return SearchQuery(
            requisition_id=payload.requisition_id,
            titles=parsed.get("titles", [])[:6],
            must_skills=criteria.get("must_have", [])[:8],
            nice_skills=criteria.get("nice_to_have", [])[:8],
            location=criteria.get("location", "") or parsed.get("location", ""),
            min_experience=float(criteria.get("min_experience") or 0),
            max_experience=float(criteria.get("max_experience") or 30),
            domains=criteria.get("domains", [])[:3],
            limit=payload.limit,
            boolean=criteria.get("boolean", ""),
            exclude_external_ids=set(payload.exclude_external_ids),
        )
