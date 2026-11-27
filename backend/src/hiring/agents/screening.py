from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from hiring.agents.base import Agent, AgentResult, Effect, register_agent


class ShortlistInput(BaseModel):
    requisition_id: str
    criteria: dict[str, Any] = Field(default_factory=dict)
    applications: list[dict[str, Any]] = Field(default_factory=list)
    max_shortlist: int = 12


class ShortlistOutput(AgentResult):
    shortlist: list[dict[str, Any]] = Field(default_factory=list)
    total_considered: int = 0
    total_recommended: int = 0


@register_agent
class ShortlistAgent(Agent):
    key = "shortlist"
    label = "Shortlist"
    input_model = ShortlistInput
    output_model = ShortlistOutput

    def execute(self, payload: ShortlistInput) -> ShortlistOutput:
        floor = self.ctx.settings.matching.min_score_to_recommend
        ranked = sorted(payload.applications, key=lambda a: (-float(a.get("score") or 0), a["application_id"]))
        recommended = [a for a in ranked if float(a.get("score") or 0) >= floor]
        selected = recommended[: payload.max_shortlist]

        shortlist = []
        for index, app in enumerate(selected, start=1):
            shortlist.append(
                {
                    "rank": index,
                    "application_id": app["application_id"],
                    "candidate_id": app["candidate_id"],
                    "name": app.get("name", ""),
                    "title": app.get("title", ""),
                    "location": app.get("location", ""),
                    "notice_days": app.get("notice_days"),
                    "score": app.get("score"),
                    "recommendation": app.get("recommendation"),
                    "matched_skills": app.get("matched_skills", [])[:6],
                    "gaps": app.get("gaps", [])[:3],
                    "summary": app.get("summary", ""),
                }
            )

        return ShortlistOutput(
            shortlist=shortlist,
            total_considered=len(payload.applications),
            total_recommended=len(recommended),
            notes=(
                f"{len(recommended)} of {len(payload.applications)} profiles meet the evidence floor "
                f"({floor}/100); top {len(shortlist)} proposed for review."
            ),
            metrics={"considered": len(payload.applications), "recommended": len(recommended)},
        )


class ScreenInput(BaseModel):
    application_id: str
    criteria: dict[str, Any] = Field(default_factory=dict)
    match: dict[str, Any] = Field(default_factory=dict)
    parsed: dict[str, Any] = Field(default_factory=dict)
    candidate: dict[str, Any] = Field(default_factory=dict)


class ScreenOutput(AgentResult):
    passed: bool = True
    needs_review: bool = False
    flags: list[str] = Field(default_factory=list)
    missing_info: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)
    summary: str = ""


@register_agent
class ScreeningAgent(Agent):
    key = "screening"
    label = "Screening"
    input_model = ScreenInput
    output_model = ScreenOutput

    def execute(self, payload: ScreenInput) -> ScreenOutput:
        criteria = payload.criteria or {}
        match = payload.match or {}
        parsed = payload.parsed or {}
        flags: list[str] = []
        missing_info: list[str] = []

        years = float(parsed.get("total_experience") or payload.candidate.get("total_experience") or 0)
        min_exp = float(criteria.get("min_experience") or 0)
        notice = int(parsed.get("notice_days") or payload.candidate.get("notice_days") or 30)
        preference = int(criteria.get("notice_preference") or 60)

        missing_skills = match.get("missing_skills") or []
        if missing_skills:
            flags.append(f"skill_gap:{','.join(missing_skills[:4])}")
        if min_exp and years < min_exp - 1:
            flags.append("experience_below_minimum")
        if notice > preference + 30:
            flags.append(f"notice_period_{notice}_days")
        if float(match.get("confidence") or 0) < 0.6:
            flags.append("low_parse_confidence")
            missing_info.append("resume structure unclear; request updated CV")

        location = (parsed.get("location") or payload.candidate.get("location") or "").lower()
        required = (criteria.get("location") or "").lower()
        if required and location and required not in location:
            flags.append("location_mismatch")
            missing_info.append("relocation willingness unknown")

        passed = "experience_below_minimum" not in flags and not (
            len(missing_skills) >= max(2, len(criteria.get("must_have", [])) // 2 + 1)
        )
        needs_review = bool(flags) and passed
        questions = list(criteria.get("screening_questions") or [])[:4]

        summary = (
            "Passes screening on job-related criteria."
            if passed and not flags
            else ("Passes with flags requiring recruiter review: " + ", ".join(flags))
            if passed
            else "Does not meet minimum screening criteria: " + ", ".join(flags or ["unknown"])
        )
        return ScreenOutput(
            passed=passed,
            needs_review=needs_review,
            flags=flags,
            missing_info=missing_info,
            questions=questions,
            summary=summary,
            effects=[
                Effect(
                    kind="record_screening",
                    payload={
                        "application_id": payload.application_id,
                        "passed": passed,
                        "needs_review": needs_review,
                        "flags": flags,
                        "missing_info": missing_info,
                        "questions": questions,
                        "summary": summary,
                    },
                    idempotency_hint="screen",
                )
            ],
            notes=summary,
            metrics={"passed": passed, "flags": len(flags)},
        )
