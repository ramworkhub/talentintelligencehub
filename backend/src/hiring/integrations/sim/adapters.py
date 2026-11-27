from __future__ import annotations

import hashlib
import random
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from hiring.core.config import SimulationSettings
from hiring.core.errors import StepError
from hiring.integrations.ports import (
    DeliveryResult,
    ProfileDraft,
    SearchQuery,
    SearchResult,
    TimeSlot,
)
from hiring.integrations.sim.corpus import SyntheticProfile, build_corpus

# --------------------------------------------------------------------------- helpers


class SimulatedTransport:
    """Latency + deterministic failure injection shared by all simulated adapters."""

    def __init__(self, cfg: SimulationSettings, *, seed_offset: int = 0) -> None:
        self.cfg = cfg
        self._seed = cfg.seed + seed_offset

    def _rng(self, salt: str) -> random.Random:
        digest = hashlib.sha256(f"{self._seed}:{salt}".encode()).hexdigest()
        return random.Random(int(digest[:12], 16))

    def simulate(self, salt: str) -> None:
        if not self.cfg.enabled:
            return
        rng = self._rng(salt)
        low, high = self.cfg.latency_ms
        delay_ms = rng.uniform(low, high)
        if delay_ms > 0:
            time.sleep(min(delay_ms, 400) / 1000.0)
        if self.cfg.failure_rate > 0 and rng.random() < self.cfg.failure_rate:
            raise StepError(f"simulated transport failure ({salt})", kind="transient")


# --------------------------------------------------------------------------- sourcing


def _to_draft(p: SyntheticProfile) -> ProfileDraft:
    return ProfileDraft(
        external_id=p.external_id,
        full_name=p.full_name,
        email=p.email,
        phone=p.phone,
        location=p.location,
        current_title=p.current_title,
        current_employer=p.current_employer,
        total_experience=p.total_experience,
        relevant_experience=p.relevant_experience,
        notice_days=p.notice_days,
        current_ctc=p.current_ctc,
        expected_ctc=p.expected_ctc,
        skills=p.skills,
        domains=p.domains,
        education=p.education,
        resume_text=p.resume_text,
        consent={
            "purpose": "recruitment",
            "channel": "email",
            "basis": "legitimate_use",
            "granted_at": "2026-01-05T00:00:00Z",
            "expires_in_days": 365,
            "source": p.connector,
        },
        meta={"last_active_days": p.meta.get("last_active_days"), "family": p.family,
              "seniority": p.seniority, "open_to_work": p.meta.get("open_to_work")},
    )


class SimulatedSourceAdapter:
    """Searches the synthetic corpus the way a portal API would: filter, rank, page."""

    def __init__(self, key: str, cfg: SimulationSettings, *, coverage: float = 1.0) -> None:
        self.key = key
        self._transport = SimulatedTransport(cfg, seed_offset=sum(map(ord, key)))
        self._coverage = coverage
        self._corpus = [p for p in build_corpus(cfg.seed) if p.connector == key]

    # -- SourceAdapter protocol -------------------------------------------------
    def search(self, query: SearchQuery) -> SearchResult:
        started = time.perf_counter()
        self._transport.simulate(f"search:{query.requisition_id}:{query.limit}")
        must = {s.lower() for s in query.must_skills}
        nice = {s.lower() for s in query.nice_skills}
        titles = [t.lower() for t in query.titles]
        domains = {d.lower() for d in query.domains}

        scored: list[tuple[float, SyntheticProfile]] = []
        for profile in self._corpus:
            if profile.external_id in query.exclude_external_ids:
                continue
            skills = {s.lower() for s in profile.skills}
            must_hits = len(must & skills)
            if must and must_hits < max(1, len(must) // 2):
                continue
            if query.min_experience and profile.total_experience < query.min_experience - 2:
                continue
            if query.max_experience and profile.total_experience > query.max_experience + 3:
                continue
            score = must_hits * 3.0 + len(nice & skills) * 1.2
            if any(t in profile.current_title.lower() for t in titles):
                score += 2.0
            if query.location and query.location.lower() in profile.location.lower():
                score += 1.5
            if domains & {d.lower() for d in profile.domains}:
                score += 1.0
            if profile.meta.get("open_to_work"):
                score += 0.5
            scored.append((score, profile))

        scored.sort(key=lambda pair: (-pair[0], pair[1].external_id))
        limit = max(1, min(query.limit, 50))
        selected = scored[:limit]
        return SearchResult(
            connector=self.key,
            profiles=[_to_draft(p) for _, p in selected],
            cost_usd=0.0,
            took_ms=int((time.perf_counter() - started) * 1000),
            truncated=len(scored) > limit,
            meta={"available": len(scored), "coverage": self._coverage},
        )

    def health(self) -> dict[str, Any]:
        return {"connector": self.key, "mode": "simulated", "ok": True, "corpus": len(self._corpus)}


# --------------------------------------------------------------------------- messaging


class SimulatedMessaging:
    def __init__(self, channel: str, cfg: SimulationSettings, from_address: str | None = None) -> None:
        self.channel = channel
        self._transport = SimulatedTransport(cfg, seed_offset=sum(map(ord, channel)) + 7)
        self.from_address = from_address or "talent@example.com"
        self.sent: list[dict[str, Any]] = []

    def send(
        self, *, to: str, subject: str, body: str, idempotency_key: str, meta: dict[str, Any] | None = None
    ) -> DeliveryResult:
        self._transport.simulate(f"send:{idempotency_key}")
        provider_id = f"sim-{self.channel}-" + hashlib.sha256(idempotency_key.encode()).hexdigest()[:16]
        record = {"to": to, "subject": subject, "body": body, "provider_id": provider_id,
                  "at": datetime.now(UTC).isoformat(), "meta": meta or {}}
        self.sent.append(record)
        return DeliveryResult(provider_id=provider_id, status="delivered", detail=record)


# --------------------------------------------------------------------------- calendar


class SimulatedCalendar:
    def __init__(self, cfg: SimulationSettings) -> None:
        self._transport = SimulatedTransport(cfg, seed_offset=99)
        self._rng = random.Random(cfg.seed + 5)

    def find_slots(
        self, *, attendee_ids: list[str], duration_minutes: int, window_days: int = 5, limit: int = 5
    ) -> list[TimeSlot]:
        self._transport.simulate("calendar:find")
        rng = random.Random(hash(tuple(sorted(attendee_ids))) & 0xFFFFFFFF)
        slots: list[TimeSlot] = []
        day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        while len(slots) < limit and (day - datetime.now(UTC)).days <= window_days + 3:
            if day.weekday() < 5:
                for hour in (10, 11, 14, 15, 16):
                    if rng.random() < 0.55:
                        start = day.replace(hour=hour)
                        slots.append(
                            TimeSlot(
                                starts_at=start,
                                ends_at=start + timedelta(minutes=duration_minutes),
                                interviewer_ids=attendee_ids,
                            )
                        )
                        if len(slots) >= limit:
                            break
            day += timedelta(days=1)
        return slots[:limit]

    def create_event(
        self, *, slot: TimeSlot, title: str, attendee_emails: list[str], idempotency_key: str
    ) -> dict[str, Any]:
        self._transport.simulate(f"calendar:create:{idempotency_key}")
        digest = hashlib.sha256(idempotency_key.encode()).hexdigest()[:10]
        return {
            "event_id": f"evt-{digest}",
            "meeting_link": f"https://meet.example.com/{digest}",
            "starts_at": slot.starts_at.isoformat(),
            "ends_at": slot.ends_at.isoformat(),
            "attendees": attendee_emails,
            "title": title,
            "verified": True,
        }
