"""LinkedIn sandbox adapter — the real mapping over recorded partner-shaped fixtures.

Lets the pipeline rehearse LinkedIn end to end (sourcing -> parsing -> matching -> shortlist)
before any commercial credential exists. It never touches the network and is explicitly labelled
as sandbox data in `SearchResult.meta` and in the connector UI.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from hiring.integrations.ports import ProfileDraft, SearchQuery, SearchResult
from hiring.integrations.providers.linkedin import map_linkedin_profile

_FIXTURE = Path(__file__).with_name("fixtures") / "linkedin_profiles.json"


@lru_cache(maxsize=1)
def _corpus() -> list[dict[str, Any]]:
    with _FIXTURE.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    return [item for item in payload if isinstance(item, dict)]


class LinkedInSandboxAdapter:
    key = "linkedin"
    mode = "sandbox"
    configured = True
    missing: list[str] = []

    def __init__(self, *, cost_per_profile: float = 0.0, require_email: bool = True) -> None:
        self.cost_per_profile = max(0.0, cost_per_profile)
        self.require_email = require_email

    def search(self, query: SearchQuery) -> SearchResult:
        must = {skill.lower() for skill in query.must_skills}
        selected: list[ProfileDraft] = []
        for raw in _corpus():
            profile = map_linkedin_profile(raw)
            if profile is None or profile.external_id in query.exclude_external_ids:
                continue
            if must and not must & {skill.lower() for skill in profile.skills}:
                continue
            if self.require_email and not profile.email:
                continue
            selected.append(profile)
        selected = selected[: max(1, query.limit)]
        return SearchResult(
            connector=self.key,
            profiles=selected,
            cost_usd=round(len(selected) * self.cost_per_profile, 4),
            took_ms=0,
            truncated=len(selected) >= query.limit,
            meta={
                "vendor": "linkedin",
                "sandbox": True,
                "source": "recorded fixtures",
                "total_available": len(_corpus()),
                "with_email": sum(1 for profile in selected if profile.email),
            },
        )

    def health(self) -> dict[str, Any]:
        return {
            "connector": self.key,
            "mode": self.mode,
            "ok": True,
            "latency_ms": 0,
            "detail": {
                "sandbox": True,
                "profiles": len(_corpus()),
                "note": "recorded LinkedIn-shaped fixtures; no network call",
            },
        }
