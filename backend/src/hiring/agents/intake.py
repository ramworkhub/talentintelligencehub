from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from hiring.agents.base import Agent, AgentResult, Effect, register_agent
from hiring.agents.taxonomy import extract_domains, extract_skills, seniority_for


class IntakeInput(BaseModel):
    requisition_id: str
    title: str
    description: str = ""
    location: str = ""
    min_experience: float = 0
    max_experience: float = 0
    positions: int = 1
    notice_preference: int = 60
    client: str = ""
    skills: list[dict[str, Any]] = Field(default_factory=list)


class IntakeOutput(AgentResult):
    parsed: dict[str, Any] = Field(default_factory=dict)


_REQUIRED_MARKERS = ("must have", "must-have", "required", "mandatory", "essential")
_NICE_MARKERS = ("preferred", "nice to have", "good to have", "plus", "desirable")


@register_agent
class RequirementIntakeAgent(Agent):
    key = "requirement_intake"
    label = "Requirement Intake"
    input_model = IntakeInput
    output_model = IntakeOutput

    def execute(self, payload: IntakeInput) -> IntakeOutput:
        text = " ".join(
            [payload.title, payload.description, " ".join(s.get("skill", "") for s in payload.skills)]
        )
        detected = extract_skills(text)
        must, nice = self._split(payload, detected)
        domains = extract_domains(text)
        seniority = seniority_for(payload.min_experience or 0, payload.title)
        titles = self._titles(payload.title, seniority)
        max_exp = payload.max_experience or (payload.min_experience + 6 if payload.min_experience else 12)

        parsed: dict[str, Any] = {
            "titles": titles,
            "must_have": must,
            "nice_to_have": nice,
            "domains": domains,
            "location": payload.location,
            "min_experience": payload.min_experience,
            "max_experience": max_exp,
            "seniority": seniority,
            "positions": payload.positions,
            "notice_preference": payload.notice_preference,
            "client": payload.client,
            "skills_detected": detected,
        }
        criteria: dict[str, Any] = {
            "must_have": must,
            "nice_to_have": nice,
            "domains": domains,
            "min_experience": parsed["min_experience"],
            "max_experience": parsed["max_experience"],
            "location": payload.location,
            "notice_preference": payload.notice_preference,
            "knockouts": [
                f"Relevant experience below {max(0.0, payload.min_experience - 2)} years",
                "No must-have skill evidence in resume",
                f"Notice period beyond {payload.notice_preference + 30} days without negotiation",
            ],
            "screening_questions": [
                "Current CTC and expected CTC?",
                "Notice period and earliest joining date?",
                "Current location and willingness to relocate?",
                "Which of the must-have skills have you used in production, and where?",
            ],
        }
        return IntakeOutput(
            parsed=parsed,
            effects=[
                Effect(
                    kind="update_requisition",
                    payload={"requisition_id": payload.requisition_id, "parsed": parsed, "criteria": criteria},
                    idempotency_hint="intake",
                )
            ],
            notes=f"Extracted {len(must)} must-have and {len(nice)} nice-to-have skills.",
            metrics={"skills_detected": len(detected)},
        )

    @staticmethod
    def _split(payload: IntakeInput, detected: list[str]) -> tuple[list[str], list[str]]:
        provided_must = [s["skill"] for s in payload.skills if s.get("kind") == "required"]
        provided_nice = [s["skill"] for s in payload.skills if s.get("kind") == "preferred"]
        if provided_must:
            must = list(dict.fromkeys(provided_must))
            nice = list(dict.fromkeys(provided_nice + [s for s in detected if s not in must]))
            return must, nice[:8]

        lines = [line.strip(" -•\t") for line in payload.description.splitlines() if line.strip()]
        section: str | None = None
        must, nice = [], []
        for line in lines:
            lowered = line.lower()
            if any(marker in lowered for marker in _REQUIRED_MARKERS) and ":" in lowered:
                section = "must"
                continue
            if any(marker in lowered for marker in _NICE_MARKERS) and ":" in lowered:
                section = "nice"
                continue
            hits = [skill for skill in detected if skill.lower() in lowered]
            if not hits:
                continue
            if section == "must":
                must.extend(hits)
            elif section == "nice":
                nice.extend(hits)
            else:
                # No explicit section: attribute by sentence-level markers.
                if any(marker in lowered for marker in _REQUIRED_MARKERS):
                    must.extend(hits)
                elif any(marker in lowered for marker in _NICE_MARKERS):
                    nice.extend(hits)
        if not must:
            must = detected[:4]
        must = list(dict.fromkeys(must))
        nice = list(dict.fromkeys([s for s in nice + detected if s not in must]))[:8]
        return must, nice

    @staticmethod
    def _titles(title: str, seniority: str) -> list[str]:
        base = title.strip()
        variants = {base}
        for word in ("Senior", "Lead", "Principal", "Junior"):
            variants.add(f"{word} {base}")
        variants.add(base.replace("Developer", "Engineer"))
        variants.add(base.replace("Engineer", "Developer"))
        return sorted(v for v in variants if v)
