from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from hiring.agents.base import Agent, AgentResult, Effect, register_agent


class ClassifyInput(BaseModel):
    application_id: str
    message: str = ""
    candidate: dict[str, Any] = Field(default_factory=dict)


class ClassifyOutput(AgentResult):
    intent: str = "needs_info"
    confidence: float = 0.0
    notice_days: int | None = None
    expected_ctc: int | None = None
    summary: str = ""


@register_agent
class ResponseClassifierAgent(Agent):
    key = "response_classifier"
    label = "Response Classification"
    input_model = ClassifyInput
    output_model = ClassifyOutput

    def execute(self, payload: ClassifyInput) -> ClassifyOutput:
        lowered = (payload.message or "").lower()
        if any(w in lowered for w in ("unsubscribe", "stop contacting", "remove me", "do not contact")):
            intent, confidence = "opt_out", 0.97
        elif any(w in lowered for w in ("not interested", "no thanks", "not looking", "not keen")):
            intent, confidence = "not_interested", 0.9
        elif any(w in lowered for w in ("interested", "share the jd", "tell me more", "happy to", "yes")):
            intent, confidence = "interested", 0.88
        elif any(w in lowered for w in ("next week", "next month", "busy", "later", "not available")):
            intent, confidence = "not_available", 0.72
        elif any(w in lowered for w in ("lpa", "lakh", "salary", "compensation", "ctc", "hike")):
            intent, confidence = "negotiating", 0.76
        else:
            intent, confidence = "needs_info", 0.55

        # The LLM may only refine classification; deterministic rules are the floor.
        if self.ctx.flag("agents.llm_enrichment"):
            refined, _usage = self.ctx.call_tool(
                "llm.classify",
                self.ctx.llm.complete_json,
                task="classify_response",
                system="Classify a candidate reply into one intent. Never invent facts.",
                user=payload.message[:1500],
            )
            if float(refined.get("confidence", 0)) > confidence:
                intent = str(refined.get("intent", intent))
                confidence = float(refined["confidence"])

        notice = self._number(payload.message, r"(\d{2,3})\s*day")
        lpa = self._number(payload.message, r"(\d{1,2}(?:\.\d)?)\s*(?:lpa|lakh)")
        expected = int(float(lpa) * 100000) if lpa else None

        summary = f"Candidate intent: {intent.replace('_', ' ')} (confidence {confidence:.2f})."
        return ClassifyOutput(
            intent=intent,
            confidence=confidence,
            notice_days=int(notice) if notice else None,
            expected_ctc=expected,
            summary=summary,
            effects=[
                Effect(
                    kind="update_stage",
                    payload={
                        "application_id": payload.application_id,
                        "stage": "responded",
                        "intent": intent,
                        "notice_days": int(notice) if notice else None,
                        "expected_ctc": expected,
                    },
                    idempotency_hint="classify",
                )
            ],
            notes=summary,
            metrics={"intent": intent, "confidence": confidence},
        )

    @staticmethod
    def _number(text: str, pattern: str) -> str | None:
        import re

        match = re.search(pattern, text or "", re.IGNORECASE)
        return match.group(1) if match else None
