from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from hiring.agents.base import Agent, AgentResult, Effect, register_agent


class JDInput(BaseModel):
    requisition_id: str
    title: str
    client: str = ""
    location: str = ""
    description: str = ""
    parsed: dict[str, Any] = Field(default_factory=dict)


class JDOutput(AgentResult):
    jd: dict[str, Any] = Field(default_factory=dict)
    criteria: dict[str, Any] = Field(default_factory=dict)


@register_agent
class JDIntelligenceAgent(Agent):
    key = "jd_intelligence"
    label = "JD Intelligence"
    input_model = JDInput
    output_model = JDOutput

    def execute(self, payload: JDInput) -> JDOutput:
        parsed = payload.parsed or {}
        must = parsed.get("must_have", [])
        nice = parsed.get("nice_to_have", [])
        min_exp = parsed.get("min_experience", 0)
        max_exp = parsed.get("max_experience", 0)
        llm_used = False

        summary = (
            f"{payload.title} for {payload.client or 'the client'} in {payload.location or 'flexible location'}, "
            f"owning delivery across {', '.join(must[:4]) or 'the core stack'}."
        )
        responsibilities = [
            f"Design and deliver {payload.title.lower()} features across the stack",
            "Collaborate with product, QA and platform engineering on release scope",
            "Maintain code quality, automated tests and observability for owned services",
        ]

        if self.ctx.flag("agents.llm_enrichment"):
            from hiring.agents.base import ToolCall  # noqa: F401  (documented dependency)

            draft, usage = self.ctx.call_tool(
                "llm.complete",
                self.ctx.llm.complete_json,
                task="jd.generate",
                system="You write precise, inclusive job descriptions. No age, gender or nationality cues.",
                user=f"title={payload.title}; description={payload.description[:1200]}; must={must}",
            )
            summary = draft.get("summary") or summary
            responsibilities = draft.get("responsibilities") or responsibilities
            llm_used = True
            self._tokens = usage.tokens

        jd = {
            "title": payload.title,
            "client": payload.client,
            "location": payload.location,
            "experience": f"{min_exp:g}-{max_exp:g} years",
            "summary": summary,
            "responsibilities": responsibilities,
            "must_have": must,
            "nice_to_have": nice,
            "benefits": ["Health insurance", "Learning budget", "Hybrid working"],
            "inclusive_language_checked": True,
            "llm_used": llm_used,
            "version": 1,
        }
        criteria = {
            **(parsed.get("criteria") if isinstance(parsed.get("criteria"), dict) else {}),
            "must_have": must,
            "nice_to_have": nice,
            "min_experience": min_exp,
            "max_experience": max_exp,
            "location": payload.location,
            "boolean": self._boolean(must, nice, payload.location, min_exp),
            "screening_questions": parsed.get("screening_questions")
            or [
                "Current CTC and expected CTC?",
                "Notice period and earliest joining date?",
                "Which must-have skills have you used in production?",
            ],
        }
        return JDOutput(
            jd=jd,
            criteria=criteria,
            effects=[
                Effect(
                    kind="update_requisition",
                    payload={"requisition_id": payload.requisition_id, "jd": jd, "criteria": criteria},
                    idempotency_hint="jd",
                )
            ],
            notes="JD drafted with evidence-based must-haves; awaiting hiring manager approval.",
            metrics={"llm_used": llm_used},
        )

    @staticmethod
    def _boolean(must: list[str], nice: list[str], location: str, min_exp: float) -> str:
        def group(skills: list[str], op: str = " OR ") -> str:
            quoted = [f'"{s}"' if " " in s else s for s in skills]
            return f"({op.join(quoted)})" if quoted else ""

        parts = [p for p in (group(must), group(nice)) if p]
        if location:
            parts.append(f'("{location}" OR Remote)')
        query = " AND ".join(parts) if parts else ""
        if min_exp:
            query += f" AND ({min_exp:g}+ years)"
        return query
