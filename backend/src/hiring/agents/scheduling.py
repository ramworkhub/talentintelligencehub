from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from hiring.agents.base import Agent, AgentResult, Effect, register_agent


class ScheduleInput(BaseModel):
    application_id: str
    candidate: dict[str, Any] = Field(default_factory=dict)
    requisition: dict[str, Any] = Field(default_factory=dict)
    interviewer_ids: list[str] = Field(default_factory=list)
    duration_minutes: int = 45
    existing_interviews: list[dict[str, Any]] = Field(default_factory=list)


class ScheduleOutput(AgentResult):
    proposed: list[dict[str, Any]] = Field(default_factory=list)
    chosen: dict[str, Any] | None = None


@register_agent
class InterviewSchedulingAgent(Agent):
    key = "interview_scheduling"
    label = "Interview Scheduling"
    input_model = ScheduleInput
    output_model = ScheduleOutput

    def execute(self, payload: ScheduleInput) -> ScheduleOutput:
        interviewers = payload.interviewer_ids or ["usr_interviewer_pool"]
        slots = self.ctx.call_tool(
            "calendar.find_slots",
            self.ctx.calendar.find_slots,
            attendee_ids=interviewers,
            duration_minutes=payload.duration_minutes,
            window_days=5,
            limit=4,
        )
        busy = {
            item.get("starts_at")
            for item in payload.existing_interviews
            if item.get("status") in ("scheduled", "proposed")
        }
        proposed = [
            {
                "starts_at": slot.starts_at.isoformat(),
                "ends_at": slot.ends_at.isoformat(),
                "interviewer_ids": slot.interviewer_ids,
            }
            for slot in slots
            if slot.starts_at.isoformat() not in busy
        ][:3]
        chosen = proposed[0] if proposed else None
        effects = []
        if chosen:
            effects.append(
                Effect(
                    kind="schedule_interview",
                    payload={
                        "application_id": payload.application_id,
                        "starts_at": chosen["starts_at"],
                        "ends_at": chosen["ends_at"],
                        "interviewer_ids": chosen["interviewer_ids"],
                        "mode": "video",
                        "alternatives": proposed[1:],
                    },
                    idempotency_hint="schedule",
                )
            )
        return ScheduleOutput(
            proposed=proposed,
            chosen=chosen,
            effects=effects,
            notes=(
                f"Proposed {len(proposed)} mutually free slots; earliest {chosen['starts_at']}"
                if chosen
                else "No mutually free slot in the next 5 business days"
            ),
            metrics={"slots": len(proposed)},
        )


class OfferInput(BaseModel):
    application_id: str
    candidate: dict[str, Any] = Field(default_factory=dict)
    requisition: dict[str, Any] = Field(default_factory=dict)
    ctc: int = 0
    breakup: dict[str, Any] = Field(default_factory=dict)
    joining_date: str | None = None


class OfferOutput(AgentResult):
    letter: str = ""
    ctc: int = 0


@register_agent
class OfferManagementAgent(Agent):
    key = "offer_management"
    label = "Offer Management"
    input_model = OfferInput
    output_model = OfferOutput

    def execute(self, payload: OfferInput) -> OfferOutput:
        name = payload.candidate.get("full_name") or "Candidate"
        title = payload.requisition.get("title") or "the role"
        location = payload.requisition.get("location") or "the office location"
        ctc = payload.ctc or int(payload.candidate.get("expected_ctc") or 0)
        breakup = payload.breakup or {
            "fixed": int(ctc * 0.85),
            "variable": int(ctc * 0.15),
            "currency": "INR",
        }
        letter = (
            f"Dear {name},\n\n"
            f"We are pleased to extend an offer for the position of {title}, based in {location}.\n\n"
            f"Annual compensation: INR {ctc:,}\n"
            f"  Fixed: INR {breakup.get('fixed', 0):,}\n"
            f"  Variable: INR {breakup.get('variable', 0):,}\n"
            f"Proposed joining date: {payload.joining_date or 'to be confirmed'}\n\n"
            "This offer is subject to standard background verification and document checks, "
            "and to the terms in the attached policy documents.\n\n"
            "We look forward to welcoming you to the team.\n\n"
            "Regards,\nTalent Acquisition Team"
        )
        return OfferOutput(
            letter=letter,
            ctc=ctc,
            effects=[
                Effect(
                    kind="draft_offer",
                    payload={
                        "application_id": payload.application_id,
                        "ctc": ctc,
                        "breakup": breakup,
                        "letter": letter,
                        "joining_date": payload.joining_date,
                    },
                    idempotency_hint="draft_offer",
                )
            ],
            notes=f"Offer draft prepared at INR {ctc:,}; requires compensation approval.",
            metrics={"ctc": ctc},
        )
