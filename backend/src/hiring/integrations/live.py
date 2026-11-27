"""Live adapters are intentionally unimplemented: they fail closed until partner access exists.

The contract they must satisfy is the same protocol the simulated adapters implement; the shared
contract test suite (tests/contracts/) runs against both, so a live implementation is verified the
day credentials land.
"""

from __future__ import annotations

from typing import Any

from hiring.core.errors import ConfigurationError, StepError
from hiring.integrations.ports import (
    DeliveryResult,
    SearchQuery,
    SearchResult,
    TimeSlot,
)


class LiveSourceAdapter:
    def __init__(self, key: str) -> None:
        self.key = key

    def _unconfigured(self) -> ConfigurationError:
        return ConfigurationError(
            f"{self.key}: live mode selected but no credentials/partner access configured. "
            f"Set SOURCING__{self.key.upper()}__MODE=simulated for local development.",
            details={"connector": self.key, "required": "partner API credentials"},
        )

    def search(self, query: SearchQuery) -> SearchResult:  # pragma: no cover - fail closed
        raise self._unconfigured()

    def health(self) -> dict[str, Any]:
        return {"connector": self.key, "mode": "live", "ok": False, "reason": "credentials missing"}


class LiveMessaging:
    def __init__(self, channel: str) -> None:
        self.channel = channel

    def send(
        self, *, to: str, subject: str, body: str, idempotency_key: str, meta: dict[str, Any] | None = None
    ) -> DeliveryResult:  # pragma: no cover - fail closed
        raise ConfigurationError(
            f"{self.channel}: live delivery not configured (SMTP/Twilio credentials required)"
        )


class LiveCalendar:
    def find_slots(
        self, *, attendee_ids: list[str], duration_minutes: int, window_days: int = 5, limit: int = 5
    ) -> list[TimeSlot]:  # pragma: no cover
        raise ConfigurationError("calendar: live provider not configured (Google/Microsoft OAuth)")

    def create_event(
        self, *, slot: TimeSlot, title: str, attendee_emails: list[str], idempotency_key: str
    ) -> dict[str, Any]:  # pragma: no cover
        raise StepError("calendar: live provider not configured", kind="configuration")
