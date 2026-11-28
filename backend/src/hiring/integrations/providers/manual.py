"""Manual talent pool — the no-credential sourcing channel.

Recruiters paste or upload a CSV exported from anywhere (Naukri/LinkedIn exports, referrals,
agency shortlists, spreadsheets). Rows live in `talent_pool_entries`; the `manual` adapter exposes
them to the sourcing agent, so the normal pipeline (parse -> match -> screen -> shortlist) runs
unchanged. No scraping, no vendor contract, no credentials.
"""

from __future__ import annotations

from typing import Any, Callable

from hiring.integrations.ports import ProfileDraft, SearchQuery, SearchResult

Loader = Callable[[SearchQuery], list[ProfileDraft]]


class ManualPoolAdapter:
    key = "manual"
    mode = "manual"
    configured = True
    missing: list[str] = []

    def __init__(self, *, loader: Loader | None = None, cost_per_profile: float = 0.0) -> None:
        self._loader = loader
        self.cost_per_profile = max(0.0, cost_per_profile)

    def search(self, query: SearchQuery) -> SearchResult:
        drafts = list(self._loader(query)) if self._loader else []
        must = {skill.lower() for skill in query.must_skills}
        selected: list[ProfileDraft] = []
        skipped_no_email = 0
        for draft in drafts:
            if draft.external_id in query.exclude_external_ids:
                continue
            if not draft.email:
                skipped_no_email += 1
                continue
            if must and not must & {skill.lower() for skill in draft.skills}:
                continue
            selected.append(draft)
        selected = selected[: max(1, query.limit)]
        return SearchResult(
            connector=self.key,
            profiles=selected,
            cost_usd=0.0,
            took_ms=0,
            truncated=len(selected) >= query.limit,
            meta={
                "vendor": "manual",
                "pool_entries": len(drafts),
                "skipped_no_email": skipped_no_email,
                "source": "csv / manual upload",
            },
        )

    def health(self) -> dict[str, Any]:
        return {
            "connector": self.key,
            "mode": self.mode,
            "ok": True,
            "latency_ms": 0,
            "detail": {"manual": True, "note": "rows uploaded from CSV; no network call"},
        }
