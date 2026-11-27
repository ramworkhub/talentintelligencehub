from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from hiring.agents.base import Agent, AgentResult, Effect, register_agent
from hiring.agents.taxonomy import (
    extract_domains,
    extract_skills,
    parse_experience,
    seniority_for,
)

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE = re.compile(r"(\+?\d[\d\s\-]{8,}\d)")
_EDU = re.compile(r"\b(B\.?\s?Tech|B\.?\s?E\.?|M\.?\s?Tech|MBA|MCA|B\.?Sc|M\.?Sc)\b[^\n]{0,90}")


class ParseInput(BaseModel):
    application_id: str
    candidate_id: str
    resume_text: str = ""
    candidate: dict[str, Any] = Field(default_factory=dict)


class ParseOutput(AgentResult):
    parsed: dict[str, Any] = Field(default_factory=dict)
    confidence: float = 0.0


@register_agent
class ResumeParsingAgent(Agent):
    key = "resume_parsing"
    label = "Resume Parsing"
    input_model = ParseInput
    output_model = ParseOutput

    def execute(self, payload: ParseInput) -> ParseOutput:
        text = payload.resume_text or ""
        candidate = payload.candidate or {}
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        header = lines[0] if lines else candidate.get("full_name", "")

        skills = sorted(set(extract_skills(text)) | set(candidate.get("skills", [])))
        domains = sorted(set(extract_domains(text)) | set(candidate.get("domains", [])))
        years = parse_experience(text) or float(candidate.get("total_experience") or 0)
        title = self._title(lines, candidate)
        location = candidate.get("location") or self._location(lines)
        notice = self._notice(text) or int(candidate.get("notice_days") or 30)
        education = [
            {"raw": m.group(0).strip(), "degree": m.group(1).replace(" ", "")} for m in _EDU.finditer(text)
        ] or candidate.get("education", [])
        employers = self._employers(lines)

        parsed = {
            "full_name": header.title() if header.isupper() else header or candidate.get("full_name", ""),
            "email": (candidate.get("email") or (_EMAIL.search(text).group(0) if _EMAIL.search(text) else None)),
            "phone": (candidate.get("phone") or (_PHONE.search(text).group(1) if _PHONE.search(text) else None)),
            "current_title": title,
            "current_employer": employers[0] if employers else candidate.get("current_employer", ""),
            "employers": employers,
            "total_experience": round(years, 1),
            "relevant_experience": round(max(years * 0.85, 0), 1) if years else 0,
            "seniority": seniority_for(years, title),
            "skills": skills,
            "domains": domains,
            "location": location,
            "notice_days": notice,
            "education": education,
            "sections_found": self._sections(text),
            "text_length": len(text),
        }
        # Confidence = share of critical fields actually extracted from the document.
        critical = ["full_name", "email", "current_title", "total_experience", "skills"]
        confidence = round(sum(1 for key in critical if parsed.get(key)) / len(critical), 2)

        return ParseOutput(
            parsed=parsed,
            confidence=confidence,
            effects=[
                Effect(
                    kind="record_parse",
                    payload={
                        "application_id": payload.application_id,
                        "candidate_id": payload.candidate_id,
                        "parsed": parsed,
                        "confidence": confidence,
                    },
                    idempotency_hint="parse",
                )
            ],
            notes=f"Parsed {len(skills)} skills, {years:g} years experience, confidence {confidence:.2f}.",
            metrics={"confidence": confidence, "skills": len(skills)},
        )

    @staticmethod
    def _title(lines: list[str], candidate: dict[str, Any]) -> str:
        if candidate.get("current_title"):
            return str(candidate["current_title"])
        for line in lines[:4]:
            if "|" in line:
                return line.split("|")[0].strip()
        return ""

    @staticmethod
    def _location(lines: list[str]) -> str:
        for line in lines[:4]:
            for city in ("Hyderabad", "Bengaluru", "Bangalore", "Pune", "Chennai", "Mumbai", "Noida",
                         "Gurugram", "Kolkata", "Delhi"):
                if city.lower() in line.lower():
                    return city
        return ""

    @staticmethod
    def _notice(text: str) -> int | None:
        section = re.search(r"NOTICE PERIOD\s*\n+\s*(\d{1,3})", text, re.IGNORECASE)
        if section:
            return int(section.group(1))
        match = re.search(r"notice period[^\n]{0,20}?(\d{1,3})\s*day", text, re.IGNORECASE)
        return int(match.group(1)) if match else None

    @staticmethod
    def _employers(lines: list[str]) -> list[str]:
        out: list[str] = []
        for line in lines:
            match = re.search(r",\s*([A-Z][\w&.\- ]{2,40})\s*\((?:19|20)\d{2}", line)
            if match:
                out.append(match.group(1).strip())
        return list(dict.fromkeys(out))

    @staticmethod
    def _sections(text: str) -> list[str]:
        known = ("SUMMARY", "CORE SKILLS", "SKILLS", "EXPERIENCE", "EDUCATION", "NOTICE PERIOD",
                 "CERTIFICATIONS", "PROJECTS", "PREFERRED LOCATION")
        upper = text.upper()
        return [s for s in known if s in upper]
