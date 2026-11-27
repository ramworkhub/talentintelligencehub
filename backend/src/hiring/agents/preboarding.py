from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from hiring.agents.base import Agent, AgentResult, Effect, register_agent


class PreboardInput(BaseModel):
    application_id: str
    candidate: dict[str, Any] = Field(default_factory=dict)
    requisition: dict[str, Any] = Field(default_factory=dict)
    offer: dict[str, Any] = Field(default_factory=dict)
    joining_date: str | None = None


class PreboardOutput(AgentResult):
    message: str = ""


class PreboardingAgent(Agent):
    key = "preboarding"
    label = "Preboarding"
    input_model = PreboardInput
    output_model = PreboardOutput

    def execute(self, payload: PreboardInput) -> PreboardOutput:
        name = payload.candidate.get("full_name") or "there"
        first = name.split()[0]
        title = payload.requisition.get("title") or "your new role"
        joining = payload.joining_date or payload.offer.get("joining_date") or "your agreed start date"
        subject = f"Welcome aboard — next steps for {title}"
        body = (
            f"Hi {first},\n\n"
            f"We are delighted you accepted the {title} offer. Your start date is {joining}.\n\n"
            "Before day one, please keep an eye out for:\n"
            "1. Background verification link\n"
            "2. Document checklist (ID, education, previous employment)\n"
            "3. Laptop and access form\n"
            "4. Day-one onboarding agenda from your manager\n\n"
            "Reply to this email if anything is unclear — we will route it to the right team.\n\n"
            "Welcome to the team,\nTalent Acquisition"
        )
        return PreboardOutput(
            message=body,
            effects=[
                Effect(
                    kind="send_message",
                    payload={
                        "application_id": payload.application_id,
                        "channel": "email",
                        "subject": subject,
                        "body": body,
                    },
                    idempotency_hint="preboard",
                ),
                Effect(
                    kind="update_stage",
                    payload={"application_id": payload.application_id, "stage": "hired"},
                    idempotency_hint="preboard-stage",
                ),
            ],
            notes=f"Preboarding pack sent to {name}.",
        )


register_agent(PreboardingAgent)
