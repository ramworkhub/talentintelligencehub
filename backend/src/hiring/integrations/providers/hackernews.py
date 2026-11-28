"""Hacker News “Who wants to be hired?” adapter — free, public, no credentials.

The monthly thread is a public list of people explicitly looking for work, posted in a stable
template (Location / Remote / Technologies / Résumé / Email). This adapter reads it through the
public Algolia HN API — no scraping of job boards, no login, no paywall, no candidate database.

Only top-level comments that carry an email are imported, and every profile records
`consent.basis = public_post` with the thread URL for provenance.
"""

from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx

from hiring.agents.taxonomy import extract_skills
from hiring.core.errors import StepError
from hiring.integrations.ports import ProfileDraft, SearchQuery, SearchResult

API = "https://hn.algolia.com/api/v1"
THREAD_QUERY = "Who wants to be hired"
EMAIL = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
YEARS = re.compile(r"(\d{1,2})\+?\s*(?:years|yrs)", re.IGNORECASE)
BLOCKED_DOMAINS = {"example.com", "example.org", "example.net", "fbi.gov", "cia.gov"}
BLOCKED_LOCAL = {"tips", "abuse", "postmaster", "noreply", "no-reply"}
FIELDS = (
    "location",
    "remote",
    "willing to relocate",
    "technologies",
    "résumé/cv",
    "resume/cv",
    "resume",
    "email",
    "looking for",
    "linkedin",
    "github",
    "portfolio",
    "website",
)


@dataclass(slots=True)
class Story:
    id: str
    title: str
    created_at: str
    url: str


def _text(raw: str | None) -> str:
    """HN comment HTML → plain text, preserving line structure."""
    if not raw:
        return ""
    plain = re.sub(r"<p>", "\n\n", raw)
    plain = re.sub(r"<[^>]+>", "", plain)
    return html.unescape(plain).replace("\xa0", " ").strip()


def _field_map(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    current: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        lowered = stripped.lower()
        matched = next(
            (field for field in FIELDS if lowered.startswith(f"{field}:")), None
        )
        if matched:
            current = matched
            out[current] = stripped.split(":", 1)[1].strip()
        elif current and stripped:
            out[current] = f"{out[current]} {stripped}".strip()
        elif not stripped:
            current = None
    return out


def map_comment(hit: dict[str, Any], story: Story) -> ProfileDraft | None:
    text = _text(hit.get("comment_text"))
    if not text:
        return None
    fields = _field_map(text)
    email_match = EMAIL.search(fields.get("email", "")) or EMAIL.search(text)
    if not email_match:
        return None
    # Require the hiring template: posts without a location are replies or chatter.
    if not fields.get("location") and not fields.get("technologies"):
        return None

    email = email_match.group(0).strip().lower()
    local, _, domain = email.partition("@")
    if domain in BLOCKED_DOMAINS or local in BLOCKED_LOCAL:
        return None
    skills = extract_skills(text)
    location = fields.get("location", "").strip()
    if fields.get("remote", "").lower().startswith("yes") and location:
        location = f"{location} (remote)"
    years = [int(value) for value in YEARS.findall(text)]
    experience = float(max(years)) if years else 5.0

    headline = "Software professional"
    for line in text.splitlines():
        candidate = line.strip()
        if (
            candidate
            and len(candidate) < 90
            and ":" not in candidate
            and not candidate.lower().startswith(("http", "www", "@"))
        ):
            headline = candidate
            break

    object_id = str(hit.get("objectID") or hit.get("id") or "")
    if not object_id:
        return None
    author = str(hit.get("author") or "hn")
    return ProfileDraft(
        external_id=f"hn_{object_id}",
        full_name=author,
        email=email,
        phone="",
        location=location,
        current_title=headline,
        current_employer="",
        total_experience=min(experience, 40.0),
        relevant_experience=min(experience, 40.0),
        notice_days=30,
        skills=skills,
        domains=[],
        education=[],
        resume_text=text,
        consent={
            "purpose": "recruitment",
            "channel": "hackernews",
            "basis": "public_post",
            "source_url": f"https://news.ycombinator.com/item?id={object_id}",
            "thread_url": story.url,
        },
        meta={
            "source": "hackernews",
            "object_id": object_id,
            "author": author,
            "thread_id": story.id,
            "resume_url": fields.get("résumé/cv") or fields.get("resume/cv") or fields.get("resume", ""),
            "remote": fields.get("remote", ""),
            "relocate": fields.get("willing to relocate", ""),
        },
    )


class HackerNewsSourceAdapter:
    """SourceAdapter over the public HN hiring threads."""

    key = "hn"
    configured = True
    missing: list[str] = []
    mode = "live"

    def __init__(
        self,
        *,
        base_url: str = API,
        timeout_s: float = 12.0,
        max_pages: int = 5,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self.max_pages = max(1, max_pages)
        self._transport = transport
        self._story: Story | None = None
        self._story_at = 0.0

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=self.timeout_s, transport=self._transport) as client:
                response = client.get(f"{self.base_url}{path}", params=params)
        except httpx.TimeoutException as exc:
            raise StepError("hn: request timed out", kind="transient") from exc
        except httpx.HTTPError as exc:
            raise StepError(f"hn: transport error: {type(exc).__name__}", kind="transient") from exc
        if response.status_code == 429 or response.status_code >= 500:
            raise StepError(
                f"hn: upstream unavailable (HTTP {response.status_code})", kind="transient"
            )
        if response.status_code >= 400:
            raise StepError(
                f"hn: request rejected (HTTP {response.status_code})", kind="terminal"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise StepError("hn: invalid JSON from Algolia", kind="terminal") from exc
        if not isinstance(payload, dict):
            raise StepError("hn: unexpected payload", kind="terminal")
        return payload

    def latest_story(self) -> Story:
        if self._story and time.monotonic() - self._story_at < 3600:
            return self._story
        data = self._get(
            "/search_by_date",
            {"query": THREAD_QUERY, "tags": "story", "hitsPerPage": 20},
        )
        candidates = [
            hit
            for hit in data.get("hits", [])
            if isinstance(hit, dict)
            and str(hit.get("title", "")).lower().startswith("ask hn: who wants to be hired")
        ]
        if not candidates:
            raise StepError("hn: no 'Who wants to be hired' thread found", kind="transient")
        hit = max(candidates, key=lambda item: int(item.get("created_at_i") or 0))
        story = Story(
            id=str(hit.get("objectID") or ""),
            title=str(hit.get("title") or ""),
            created_at=str(hit.get("created_at") or ""),
            url=f"https://news.ycombinator.com/item?id={hit.get('objectID')}",
        )
        self._story = story
        self._story_at = time.monotonic()
        return story

    def _comments(self, story_id: str, page: int) -> list[dict[str, Any]]:
        data = self._get(
            "/search",
            {"tags": f"comment,story_{story_id}", "hitsPerPage": 100, "page": page},
        )
        return [hit for hit in data.get("hits", []) if isinstance(hit, dict)]

    def search(self, query: SearchQuery) -> SearchResult:
        started = time.perf_counter()
        story = self.latest_story()
        must = {skill.lower() for skill in query.must_skills}
        profiles: list[ProfileDraft] = []
        seen: set[str] = set()
        scanned = 0
        skipped_no_email = 0
        pages = 0
        for page in range(self.max_pages):
            hits = self._comments(story.id, page)
            if not hits:
                break
            pages += 1
            for hit in hits:
                if str(hit.get("parent_id") or "") != story.id:
                    continue  # replies, not candidate posts
                scanned += 1
                profile = map_comment(hit, story)
                if profile is None:
                    skipped_no_email += 1
                    continue
                if profile.external_id in seen or profile.external_id in query.exclude_external_ids:
                    continue
                seen.add(profile.external_id)
                if must and not must & {skill.lower() for skill in profile.skills}:
                    continue
                profiles.append(profile)
                if len(profiles) >= query.limit:
                    break
            if len(profiles) >= query.limit:
                break
        return SearchResult(
            connector=self.key,
            profiles=profiles[: query.limit],
            cost_usd=0.0,
            took_ms=int((time.perf_counter() - started) * 1000),
            truncated=len(profiles) >= query.limit,
            meta={
                "vendor": "hackernews",
                "thread_id": story.id,
                "thread_title": story.title,
                "thread_url": story.url,
                "scanned": scanned,
                "pages": pages,
                "skipped_no_email": skipped_no_email,
                "live": True,
            },
        )

    def health(self) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            story = self.latest_story()
        except StepError as exc:
            return {"connector": self.key, "mode": self.mode, "ok": False, "reason": exc.message}
        return {
            "connector": self.key,
            "mode": self.mode,
            "ok": True,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "detail": {
                "thread": story.title,
                "thread_url": story.url,
                "note": "public HN thread via Algolia; no credentials",
            },
        }
