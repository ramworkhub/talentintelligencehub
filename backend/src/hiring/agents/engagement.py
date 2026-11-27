from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from hiring.agents.base import Agent, AgentResult, Effect, register_agent


class OutreachInput(BaseModel):
    mode: Literal["draft", "send"] = "draft"
    requisition: dict[str, Any] = Field(default_factory=dict)
    criteria: dict[str, Any] = Field(default_factory=dict)
    targets: list[dict[str, Any]] = Field(default_factory=list)
    channel: str = "email"
    drafts: list[dict[str, Any]] = Field(default_factory=list)


class OutreachOutput(AgentResult):
    drafts: list[dict[str, Any]] = Field(default_factory=list)
    sent: int = 0


@register_agent
class CandidateEngagementAgent(Agent):
    key = "candidate_engagement"
    label = "Candidate Engagement"
    input_model = OutreachInput
    output_model = OutreachOutput

    def execute(self, payload: OutreachInput) -> OutreachOutput:
        if payload.mode == "send":
            effects = [
                Effect(
                    kind="send_message",
                    payload={
                        "application_id": draft["application_id"],
                        "channel": draft.get("channel", "email"),
                        "subject": draft.get("subject", ""),
                        "body": draft.get("body", ""),
                    },
                    idempotency_hint=f"send:{draft['application_id']}",
                )
                for draft in payload.drafts
            ]
            return OutreachOutput(
                sent=len(effects),
                effects=effects,
                notes=f"Queued {len(effects)} approved messages for delivery.",
                metrics={"sent": len(effects)},
            )

        drafts = []
        for target in payload.targets:
            subject, body = self._compose(payload.requisition, payload.criteria, target)
            drafts.append(
                {
                    "application_id": target["application_id"],
                    "candidate_id": target.get("candidate_id"),
                    "name": target.get("name", ""),
                    "channel": payload.channel,
                    "subject": subject,
                    "body": body,
                    "status": "draft",
                }
            )
        effects = [
            Effect(
                kind="draft_message",
                payload={**draft, "requisition_id": payload.requisition.get("id", "")},
                idempotency_hint=f"draft:{draft['application_id']}",
            )
            for draft in drafts
        ]
        return OutreachOutput(
            drafts=drafts,
            effects=effects,
            notes=f"Drafted {len(drafts)} personalised messages for approval.",
            metrics={"drafts": len(drafts)},
        )

    @staticmethod
    def _compose(requisition: dict[str, Any], criteria: dict[str, Any], target: dict[str, Any]) -> tuple[str, str]:
        first = (target.get("name") or "there").split()[0]
        title = requisition.get("title") or "the role"
        client = requisition.get("client") or "our client"
        location = requisition.get("location") or "flexible"
        matched = (target.get("matched_skills") or [])[:3]
        skills_line = ", ".join(matched) if matched else "your background"
        must = ", ".join(criteria.get("must_have", [])[:6])
        subject = f"{title} opportunity with {client} — {location}"
        body = (
            f"Hi {first},\n\n"
            f"I came across your profile and your work with {skills_line} looked relevant to a "
            f"{title.lower()} role we are hiring for with {client} in {location}.\n\n"
            f"Role: {title}\n"
            f"Experience: {requisition.get('min_experience', 0):g}-{requisition.get('max_experience', 0):g} years\n"
            f"Location: {location}\n"
            f"Core skills: {must or 'see attached description'}\n\n"
            "If you are open to exploring this, could you share:\n"
            "1. Current CTC\n2. Expected CTC\n3. Notice period\n4. Earliest availability for a 20-minute call\n\n"
            "If this is not the right time, a one-line reply is enough and I will not follow up.\n\n"
            "Regards,\nTalent Acquisition Team"
        )
        return subject, body
