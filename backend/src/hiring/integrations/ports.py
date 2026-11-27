"""Ports: the only contract the domain/agents know about the outside world."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol, runtime_checkable


@dataclass(slots=True)
class SearchQuery:
    requisition_id: str
    titles: list[str] = field(default_factory=list)
    must_skills: list[str] = field(default_factory=list)
    nice_skills: list[str] = field(default_factory=list)
    location: str = ""
    min_experience: float = 0.0
    max_experience: float = 30.0
    domains: list[str] = field(default_factory=list)
    limit: int = 25
    boolean: str = ""
    exclude_external_ids: set[str] = field(default_factory=set)


@dataclass(slots=True)
class ProfileDraft:
    external_id: str
    full_name: str
    email: str
    phone: str = ""
    location: str = ""
    current_title: str = ""
    current_employer: str = ""
    total_experience: float = 0.0
    relevant_experience: float = 0.0
    notice_days: int = 30
    current_ctc: int | None = None
    expected_ctc: int | None = None
    skills: list[str] = field(default_factory=list)
    domains: list[str] = field(default_factory=list)
    education: list[dict[str, Any]] = field(default_factory=list)
    resume_text: str = ""
    consent: dict[str, Any] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SearchResult:
    connector: str
    profiles: list[ProfileDraft]
    cost_usd: float = 0.0
    took_ms: int = 0
    truncated: bool = False
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class DeliveryResult:
    provider_id: str
    status: str
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class TimeSlot:
    starts_at: datetime
    ends_at: datetime
    interviewer_ids: list[str] = field(default_factory=list)


@runtime_checkable
class SourceAdapter(Protocol):
    key: str

    def search(self, query: SearchQuery) -> SearchResult: ...

    def health(self) -> dict[str, Any]: ...


@runtime_checkable
class MessagingPort(Protocol):
    channel: str

    def send(
        self, *, to: str, subject: str, body: str, idempotency_key: str, meta: dict[str, Any] | None = None
    ) -> DeliveryResult: ...


@runtime_checkable
class CalendarPort(Protocol):
    def find_slots(
        self, *, attendee_ids: list[str], duration_minutes: int, window_days: int, limit: int
    ) -> list[TimeSlot]: ...

    def create_event(
        self,
        *,
        slot: TimeSlot,
        title: str,
        attendee_emails: list[str],
        idempotency_key: str,
    ) -> dict[str, Any]: ...


@dataclass(slots=True)
class LLMUsage:
    tokens: int = 0
    cost_usd: float = 0.0
    model: str = "fake"


@runtime_checkable
class LLMProvider(Protocol):
    def complete_json(
        self, *, task: str, system: str, user: str, schema: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any], LLMUsage]: ...

    def complete_text(self, *, task: str, system: str, user: str, max_tokens: int = 800) -> tuple[str, LLMUsage]: ...
