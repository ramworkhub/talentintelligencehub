"""Live adapters.

`HttpSourceAdapter` talks to a vendor REST API that has been explicitly configured (partner
contract or a self-hosted ATS). It never scrapes: without a base URL and API key every call
fails closed with a ConfigurationError. `LiveSourceAdapter` is the empty-configuration subclass
used when an operator selects live mode but has not supplied credentials yet.

Wire contract (documented so a partner gateway can be implemented against it):

    POST {base_url}/search
    Authorization: Bearer <api_key>
    X-Partner-Id: <partner_id>          (only when configured)
    {
      "requisition_id": "req_...",
      "titles": ["Senior Java Developer"],
      "must_skills": ["Java", "Spring Boot"],
      "nice_skills": ["AWS"],
      "location": "Hyderabad",
      "min_experience": 5.0,
      "max_experience": 8.0,
      "domains": ["bfsi"],
      "limit": 25,
      "boolean": "java AND spring",
      "exclude_external_ids": ["NA123"]
    }

    200 -> {
      "profiles": [
        {"external_id": "NA123", "full_name": "...", "email": "...", "phone": "...",
         "location": "...", "current_title": "...", "current_employer": "...",
         "total_experience": 6.0, "relevant_experience": 5.0, "notice_days": 30,
         "current_ctc": 1800000, "expected_ctc": 2400000, "skills": ["Java"],
         "domains": ["bfsi"], "education": [], "resume_text": "", "consent": {},
         "meta": {}}
      ],
      "cost_usd": 0.0,
      "truncated": false,
      "meta": {}
    }

    GET {base_url}/health -> 200 {"ok": true, ...}

Failure classification: timeouts, connection errors, 429 and 5xx are transient StepErrors
(retryable); 401/403 and 404 are configuration problems and raise ConfigurationError.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from hiring.core.errors import ConfigurationError, StepError
from hiring.integrations.ports import (
    DeliveryResult,
    ProfileDraft,
    SearchQuery,
    SearchResult,
    TimeSlot,
)

_DEFAULT_TIMEOUT_S = 8.0


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_str(value: Any) -> str:
    return "" if value is None else str(value)


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list) else []


def _as_optional_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _profile_from_payload(raw: dict[str, Any]) -> ProfileDraft:
    return ProfileDraft(
        external_id=_as_str(raw.get("external_id")),
        full_name=_as_str(raw.get("full_name")),
        email=_as_str(raw.get("email")),
        phone=_as_str(raw.get("phone")),
        location=_as_str(raw.get("location")),
        current_title=_as_str(raw.get("current_title")),
        current_employer=_as_str(raw.get("current_employer")),
        total_experience=_as_float(raw.get("total_experience")),
        relevant_experience=_as_float(raw.get("relevant_experience")),
        notice_days=_as_int(raw.get("notice_days"), 30),
        current_ctc=_as_optional_int(raw.get("current_ctc")),
        expected_ctc=_as_optional_int(raw.get("expected_ctc")),
        skills=[_as_str(item) for item in _as_list(raw.get("skills"))],
        domains=[_as_str(item) for item in _as_list(raw.get("domains"))],
        education=[item for item in _as_list(raw.get("education")) if isinstance(item, dict)],
        resume_text=_as_str(raw.get("resume_text")),
        consent=raw.get("consent") if isinstance(raw.get("consent"), dict) else {},
        meta=raw.get("meta") if isinstance(raw.get("meta"), dict) else {},
    )


class HttpSourceAdapter:
    """SourceAdapter over an explicitly configured vendor REST API (never a scraper)."""

    def __init__(
        self,
        key: str,
        *,
        base_url: str = "",
        api_key: str | None = None,
        partner_id: str = "",
        region: str = "",
        mode: str = "live",
        timeout_s: float = _DEFAULT_TIMEOUT_S,
    ) -> None:
        self.key = key
        self.mode = mode
        self.base_url = (base_url or "").strip().rstrip("/")
        self.partner_id = partner_id or ""
        self.region = region or ""
        self._api_key = api_key or ""
        self._timeout_s = timeout_s

    # -- configuration -----------------------------------------------------------
    @property
    def configured(self) -> bool:
        return bool(self.base_url and self._api_key)

    @property
    def missing(self) -> list[str]:
        missing: list[str] = []
        if not self.base_url:
            missing.append("base_url")
        if not self._api_key:
            missing.append("api_key")
        return missing

    def _require_configured(self) -> None:
        if self.configured:
            return
        raise ConfigurationError(
            f"{self.key}: {self.mode} mode selected but configuration is incomplete "
            f"(missing {', '.join(self.missing)}). Save credentials before testing or syncing; "
            "nothing is scraped.",
            details={"connector": self.key, "missing": self.missing, "mode": self.mode},
        )

    def _headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if self.partner_id:
            headers["X-Partner-Id"] = self.partner_id
        if self.region:
            headers["X-Region"] = self.region
        return headers

    @staticmethod
    def _payload(query: SearchQuery) -> dict[str, Any]:
        return {
            "requisition_id": query.requisition_id,
            "titles": list(query.titles),
            "must_skills": list(query.must_skills),
            "nice_skills": list(query.nice_skills),
            "location": query.location,
            "min_experience": query.min_experience,
            "max_experience": query.max_experience,
            "domains": list(query.domains),
            "limit": query.limit,
            "boolean": query.boolean,
            "exclude_external_ids": sorted(query.exclude_external_ids),
        }

    # -- SourceAdapter protocol ---------------------------------------------------
    def search(self, query: SearchQuery) -> SearchResult:
        self._require_configured()
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=self._timeout_s) as client:
                response = client.post(
                    f"{self.base_url}/search", json=self._payload(query), headers=self._headers()
                )
                response.raise_for_status()
                data = response.json()
        except httpx.TimeoutException as exc:
            raise StepError(f"{self.key}: search timed out", kind="transient") from exc
        except httpx.HTTPStatusError as exc:
            raise self._status_error(exc) from exc
        except httpx.HTTPError as exc:
            raise StepError(f"{self.key}: search transport error: {exc}", kind="transient") from exc
        except ValueError as exc:
            raise StepError(f"{self.key}: search returned invalid JSON", kind="terminal") from exc

        if not isinstance(data, dict):
            raise StepError(f"{self.key}: search returned an unexpected payload", kind="terminal")
        profiles = [
            _profile_from_payload(item)
            for item in _as_list(data.get("profiles"))
            if isinstance(item, dict) and item.get("external_id")
        ]
        return SearchResult(
            connector=self.key,
            profiles=profiles,
            cost_usd=_as_float(data.get("cost_usd")),
            took_ms=int((time.perf_counter() - started) * 1000),
            truncated=bool(data.get("truncated", False)),
            meta=data.get("meta") if isinstance(data.get("meta"), dict) else {},
        )

    def _status_error(self, exc: httpx.HTTPStatusError) -> Exception:
        status = exc.response.status_code
        if status in (401, 403):
            return ConfigurationError(
                f"{self.key}: the vendor rejected the configured credentials (HTTP {status}). "
                "Check the api_key and partner access.",
                details={"connector": self.key, "status": status},
            )
        if status == 404:
            return ConfigurationError(
                f"{self.key}: {self.base_url}/search was not found (HTTP 404). "
                "Check base_url and that your partner contract enables search.",
                details={"connector": self.key, "status": status},
            )
        if status == 429 or status >= 500:
            return StepError(
                f"{self.key}: vendor temporarily unavailable (HTTP {status})",
                kind="transient",
                details={"connector": self.key, "status": status},
            )
        return StepError(
            f"{self.key}: vendor rejected the search (HTTP {status})",
            kind="terminal",
            details={"connector": self.key, "status": status},
        )

    def health(self) -> dict[str, Any]:
        if not self.configured:
            return {
                "connector": self.key,
                "mode": self.mode,
                "ok": False,
                "reason": f"configuration incomplete (missing {', '.join(self.missing)})",
                "missing": self.missing,
            }
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=self._timeout_s) as client:
                response = client.get(f"{self.base_url}/health", headers=self._headers())
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as exc:
            return {
                "connector": self.key,
                "mode": self.mode,
                "ok": False,
                "status": exc.response.status_code,
                "reason": f"health check failed (HTTP {exc.response.status_code})",
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        except (httpx.HTTPError, ValueError) as exc:
            return {
                "connector": self.key,
                "mode": self.mode,
                "ok": False,
                "reason": f"health check failed: {exc}",
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        payload = data if isinstance(data, dict) else {}
        return {
            "connector": self.key,
            "mode": self.mode,
            "ok": bool(payload.get("ok", True)),
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "detail": payload,
        }


class LiveSourceAdapter(HttpSourceAdapter):
    """Live mode without stored credentials: every call fails closed."""

    def __init__(self, key: str) -> None:
        super().__init__(key, mode="live")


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
