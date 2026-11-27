from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from hiring.agents.base import Agent, AgentResult, Effect, register_agent


class FeedbackInput(BaseModel):
    application_id: str
    candidate: dict[str, Any] = Field(default_factory=dict)
    requisition: dict[str, Any] = Field(default_factory=dict)
    feedback: dict[str, Any] = Field(default_factory=dict)


class FeedbackOutput(AgentResult):
    summary: str = ""
    score_avg: float = 0.0
    recommendation: str = "hold"
    scores: dict[str, int] = Field(default_factory=dict)
    strengths: list[str] = Field(default_factory=list)
    concerns: list[str] = Field(default_factory=list)


class InterviewIntelligenceAgent(Agent):
    key = "interview_intelligence"
    label = "Interview Intelligence"
    input_model = FeedbackInput
    output_model = FeedbackOutput

    def execute(self, payload: FeedbackInput) -> FeedbackOutput:
        feedback = payload.feedback or {}
        scores: dict[str, Any] = feedback.get("scores") or {}
        notes = str(feedback.get("notes") or "")
        declared = str(feedback.get("outcome") or "hold")
        numeric = [float(v) for v in scores.values() if isinstance(v, (int, float))]
        average = round(sum(numeric) / len(numeric), 2) if numeric else 0.0

        if declared == "reject" or (numeric and average < 3):
            recommendation = "reject"
        elif declared == "proceed" and (not numeric or average >= 3.5):
            recommendation = "proceed"
        else:
            recommendation = "hold"

        strengths = [f"{name}: {value}/5" for name, value in scores.items() if isinstance(value, (int, float)) and value >= 4]
        concerns = [f"{name}: {value}/5" for name, value in scores.items() if isinstance(value, (int, float)) and value <= 2]
        summary = (
            f"Panel average {average:.2f}/5 across {len(numeric) or 'no'} scored criteria; "
            f"interviewer outcome '{declared}'. "
            + (f"Strengths — {', '.join(strengths)}. " if strengths else "")
            + (f"Concerns — {', '.join(concerns)}. " if concerns else "")
            + (f"Notes: {notes[:400]}" if notes else "No free-text notes recorded.")
        )

        return FeedbackOutput(
            summary=summary,
            score_avg=average,
            recommendation=recommendation,
            scores={key: int(value) for key, value in scores.items() if isinstance(value, (int, float))},
            strengths=strengths,
            concerns=concerns,
            notes=summary,
            metrics={"score_avg": average, "recommendation": recommendation},
        )


register_agent(InterviewIntelligenceAgent)
