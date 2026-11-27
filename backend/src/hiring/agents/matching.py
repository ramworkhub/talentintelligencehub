from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from hiring.agents.base import Agent, AgentResult, Effect, register_agent
from hiring.agents.taxonomy import keywords, normalize_skill, overlap_ratio


class MatchInput(BaseModel):
    """Only job-relevant fields are declared. Anything else in the payload is ignored (ADR-0006)."""

    requisition_id: str
    application_id: str
    criteria: dict[str, Any] = Field(default_factory=dict)
    requisition: dict[str, Any] = Field(default_factory=dict)
    candidate: dict[str, Any] = Field(default_factory=dict)
    parsed: dict[str, Any] = Field(default_factory=dict)
    resume_text: str = ""
    parse_confidence: float = 1.0


class MatchOutput(AgentResult):
    score: float = 0.0
    breakdown: dict[str, Any] = Field(default_factory=dict)
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    recommendation: str = "hold"
    summary: str = ""
    confidence: float = 0.0


@register_agent
class MatchingAgent(Agent):
    key = "matching"
    label = "Matching"
    input_model = MatchInput
    output_model = MatchOutput

    def execute(self, payload: MatchInput) -> MatchOutput:
        weights = self.ctx.settings.matching.weights
        criteria = payload.criteria or {}
        parsed = payload.parsed or {}
        profile = payload.candidate or {}

        must = [normalize_skill(s) for s in criteria.get("must_have", [])]
        nice = [normalize_skill(s) for s in criteria.get("nice_to_have", [])]
        raw_skills = set(parsed.get("skills") or []) | set(profile.get("skills") or [])
        skills = {normalize_skill(s) for s in raw_skills}

        matched = sorted({s for s in must if s in skills})
        missing = sorted({s for s in must if s not in skills})
        nice_hits = sorted({s for s in nice if s in skills})

        years = float(parsed.get("total_experience") or profile.get("total_experience") or 0)
        min_exp = float(criteria.get("min_experience") or 0)
        max_exp = float(criteria.get("max_experience") or 30)
        target_exp = self._experience_fit(years, min_exp, max_exp)

        required_domains = [d.lower() for d in criteria.get("domains", [])]
        domains = {d.lower() for d in (parsed.get("domains") or []) + (profile.get("domains") or [])}
        domain_score = (
            len([d for d in required_domains if d in domains]) / len(required_domains)
            if required_domains
            else 0.85
        )

        resume_text = payload.resume_text or ""
        jd_text = " ".join(
            [
                payload.requisition.get("description", ""),
                " ".join(criteria.get("screening_questions", [])),
            ]
        )
        responsibility_score = self._responsibility_fit(jd_text, resume_text, skills)

        location_score = self._location_fit(criteria.get("location", ""), parsed.get("location", ""),
                                           payload.requisition.get("work_mode", "hybrid"))
        notice_score = self._notice_fit(
            int(parsed.get("notice_days") or profile.get("notice_days") or 30),
            int(criteria.get("notice_preference") or 60),
        )

        parts = {
            "must_have_skills": (self._skill_coverage(len(must), len(matched)), weights.must_have_skills),
            "relevant_experience": (target_exp, weights.relevant_experience),
            "domain": (domain_score, weights.domain),
            "responsibilities": (responsibility_score, weights.responsibilities),
            "location": (location_score, weights.location),
            "notice_period": (notice_score, weights.notice_period),
        }
        score = round(sum(value * weight for value, weight in parts.values()) * 100, 1)

        breakdown = {
            name: {
                "score": round(value * 100, 1),
                "weight": weight,
                "weighted": round(value * weight * 100, 1),
                "evidence": self._evidence(name, payload, matched, missing, years, domains),
            }
            for name, (value, weight) in parts.items()
        }

        gaps = []
        if missing:
            gaps.append(f"No evidence for must-have skills: {', '.join(missing)}")
        if years < min_exp:
            gaps.append(f"Experience {years:g}y is below the {min_exp:g}y minimum")
        if required_domains and not domains & set(required_domains):
            gaps.append("No stated domain experience in " + ", ".join(required_domains))
        if notice_score < 0.6:
            gaps.append("Notice period exceeds preference; confirm negotiability")

        recommendation = self._recommend(score)
        summary = self._summary(score, matched, nice_hits, missing, years, recommendation)
        completeness = round(
            sum(
                1
                for value in (parsed.get("full_name"), parsed.get("email"), years, skills,
                              parsed.get("current_title"))
                if value
            )
            / 5,
            2,
        )
        return MatchOutput(
            score=score,
            breakdown=breakdown,
            matched_skills=matched,
            missing_skills=missing,
            gaps=gaps,
            recommendation=recommendation,
            summary=summary,
            confidence=round(min(1.0, (payload.parse_confidence + completeness) / 2), 2),
            effects=[
                Effect(
                    kind="record_match",
                    payload={
                        "application_id": payload.application_id,
                        "score": score,
                        "recommendation": recommendation,
                        "breakdown": breakdown,
                        "matched_skills": matched,
                        "missing_skills": missing,
                        "gaps": gaps,
                        "summary": summary,
                        "confidence": round(min(1.0, (payload.parse_confidence + completeness) / 2), 2),
                    },
                    idempotency_hint="match",
                )
            ],
            notes=summary,
            metrics={"score": score, "recommendation": recommendation},
        )

    # -- scoring helpers --------------------------------------------------------
    @staticmethod
    def _experience_fit(years: float, min_exp: float, max_exp: float) -> float:
        if years <= 0:
            return 0.0
        if min_exp <= years <= max_exp:
            return 1.0
        if years < min_exp:
            return max(0.0, (years / min_exp) ** 1.5) if min_exp else 0.8
        return max(0.6, 1 - min(0.35, (years - max_exp) / 25))

    @staticmethod
    def _skill_coverage(required: int, matched: int) -> float:
        if required == 0:
            return 0.85
        return matched / required

    @staticmethod
    def _responsibility_fit(jd_text: str, resume_text: str, skills: set[str]) -> float:
        jd_keywords = keywords(jd_text)
        resume_keywords = keywords(resume_text) | {s.lower() for s in skills}
        if not jd_keywords:
            return 0.8
        return min(1.0, overlap_ratio(jd_keywords, resume_keywords) * 1.25)

    @staticmethod
    def _location_fit(required: str, actual: str, work_mode: str) -> float:
        if not required or not actual:
            return 0.85
        req, act = required.lower(), actual.lower()
        if req in act or act in req:
            return 1.0
        if work_mode.lower() in ("remote", "hybrid"):
            return 0.8
        return 0.55

    @staticmethod
    def _notice_fit(notice: int, preference: int) -> float:
        if notice <= preference:
            return 1.0
        return max(0.3, 1 - (notice - preference) / 120)

    def _recommend(self, score: float) -> str:
        floor = self.ctx.settings.matching.min_score_to_recommend
        if score >= floor + 20:
            return "strong_match"
        if score >= floor:
            return "match"
        return "hold"

    @staticmethod
    def _summary(
        score: float, matched: list[str], nice_hits: list[str], missing: list[str], years: float, rec: str
    ) -> str:
        lead = {
            "strong_match": "Strong evidence coverage",
            "match": "Reasonable evidence coverage",
            "hold": "Insufficient evidence coverage",
        }[rec]
        text = f"{lead} ({score:.0f}/100). Resume supports {years:g} years"
        if matched:
            text += f"; matched must-haves: {', '.join(matched[:5])}"
        if nice_hits:
            text += f"; also has {', '.join(nice_hits[:3])}"
        if missing:
            text += f". Not evidenced: {', '.join(missing[:4])}"
        text += ". Score reflects job-relevant evidence only, not predicted performance."
        return text

    @staticmethod
    def _evidence(
        name: str,
        payload: MatchInput,
        matched: list[str],
        missing: list[str],
        years: float,
        domains: set[str],
    ) -> list[str]:
        if name == "must_have_skills":
            return [f"matched: {s}" for s in matched[:6]] + [f"missing: {s}" for s in missing[:6]]
        if name == "relevant_experience":
            return [f"{years:g} years total experience parsed from resume"]
        if name == "domain":
            return [f"domains: {', '.join(sorted(domains)[:4])}"] if domains else ["no domain evidence"]
        if name == "responsibilities":
            return ["keyword overlap between JD responsibilities and resume body"]
        if name == "location":
            return [f"candidate location: {payload.parsed.get('location', 'unknown')}"]
        if name == "notice_period":
            return [f"notice: {payload.parsed.get('notice_days', 'unknown')} days"]
        return []
