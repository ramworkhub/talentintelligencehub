"""LinkedIn Talent adapter — partner API only, never a scraper.

LinkedIn exposes candidate data through Talent Solutions / Recruiter APIs that are enabled per
organisation under a commercial agreement. This adapter speaks that shape:

    GET  {base_url}{search_path}?keywords=&location=&start=&count=
    Authorization: Bearer <token>
    X-Restli-Protocol-Version: 2.0.0
    LinkedIn-Version: YYYYMM

Tokens are obtained from `token_url` with either a refresh-token grant (preferred) or a
client-credentials grant. Credentials are read from the connector configuration and never logged;
errors carry status codes, not headers or secrets.

Response mapping is deliberately tolerant: `elements` (Recruiter/Talent shape) and a plain
`profiles` list are both accepted, and missing fields degrade to empty values instead of failing a
whole page. LinkedIn search results usually omit email; readiness surfaces that as a warning
because outreach needs Contact Info capability.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from typing import Any

import httpx

from hiring.core.errors import ConfigurationError, StepError
from hiring.integrations.ports import ProfileDraft, SearchQuery, SearchResult

DEFAULT_BASE_URL = "https://api.linkedin.com"
DEFAULT_TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
DEFAULT_SEARCH_PATH = "/v2/talentSearch"
DEFAULT_API_VERSION = "202601"
RESTLI_VERSION = "2.0.0"
PAGE_SIZE = 25


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _number(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _elements(value: Any) -> list[dict[str, Any]]:
    """LinkedIn wraps collections as {"elements": [...]}; accept both shapes."""
    if isinstance(value, dict):
        value = value.get("elements")
    return [item for item in _list(value) if isinstance(item, dict)]


def _position_years(positions: list[dict[str, Any]]) -> float:
    """Total professional experience from position start/end dates (months)."""
    months = 0.0
    now = datetime.now(UTC)
    for position in positions:
        start = _dict(position.get("startDate"))
        end = _dict(position.get("endDate"))
        try:
            start_year = int(start.get("year") or 0)
        except (TypeError, ValueError):
            continue
        if not start_year:
            continue
        start_month = int(_number(start.get("month"), 1) or 1)
        if end.get("year"):
            end_year = int(_number(end.get("year"), now.year))
            end_month = int(_number(end.get("month"), 12) or 12)
        else:
            end_year, end_month = now.year, now.month
        months += max(0.0, (end_year - start_year) * 12 + (end_month - start_month))
    return round(months / 12, 1)


def map_linkedin_profile(raw: dict[str, Any]) -> ProfileDraft | None:
    """LinkedIn member payload -> ProfileDraft. Returns None when there is no stable id."""
    external_id = _text(raw.get("id") or raw.get("entityUrn") or raw.get("profileId"))
    if not external_id:
        return None
    first = _text(raw.get("firstName") or _dict(raw.get("name")).get("first"))
    last = _text(raw.get("lastName") or _dict(raw.get("name")).get("last"))
    full_name = _text(raw.get("fullName")) or " ".join(part for part in (first, last) if part)
    positions = _elements(raw.get("positions") or raw.get("experience"))
    current = positions[0] if positions else {}
    location = _text(raw.get("locationName") or _dict(raw.get("location")).get("name"))
    skills = [
        _text(item.get("name"))
        for item in _elements(raw.get("skills"))
        if _text(item.get("name"))
    ]
    if not skills:
        skills = [_text(item) for item in _list(raw.get("skillNames")) if _text(item)]
    education = [
        {
            "degree": _text(item.get("degreeName") or item.get("degree")),
            "field": _text(item.get("fieldOfStudy")),
            "institution": _text(item.get("schoolName") or item.get("school")),
            "year": int(_number(_dict(item.get("endDate")).get("year"), 0)) or None,
        }
        for item in _elements(raw.get("educations") or raw.get("education"))
    ]
    phones = _elements(raw.get("phoneNumbers"))
    email = _text(raw.get("emailAddress") or raw.get("email"))
    profile_url = _text(raw.get("profileUrl") or raw.get("publicProfileUrl"))
    headline = _text(raw.get("headline") or current.get("title"))
    summary = _text(raw.get("summary") or raw.get("about"))
    resume_bits = [
        full_name,
        headline,
        location,
        f"Skills: {', '.join(skills)}" if skills else "",
        summary,
    ]
    for position in positions[:5]:
        title = _text(position.get("title"))
        company = _text(position.get("companyName") or position.get("company"))
        if title or company:
            resume_bits.append(f"{title} at {company}".strip())
    return ProfileDraft(
        external_id=external_id,
        full_name=full_name or "(name withheld)",
        email=email,
        phone=_text(phones[0].get("number")) if phones else "",
        location=location,
        current_title=headline,
        current_employer=_text(current.get("companyName") or current.get("company")),
        total_experience=_position_years(positions),
        relevant_experience=_position_years(positions),
        notice_days=30,
        skills=skills,
        domains=[],
        education=education,
        resume_text="\n".join(bit for bit in resume_bits if bit),
        consent={
            "purpose": "recruitment",
            "channel": "linkedin",
            "basis": "partner_license",
            "granted_at": datetime.now(UTC).isoformat(),
        },
        meta={
            "source": "linkedin",
            "profile_url": profile_url,
            "has_email": bool(email),
            "api_version": DEFAULT_API_VERSION,
        },
    )


class LinkedInTokenProvider:
    """Caches an OAuth token; refresh-token grant first, client-credentials as fallback."""

    def __init__(
        self,
        *,
        client_id: str = "",
        client_secret: str = "",
        refresh_token: str = "",
        access_token: str = "",
        token_url: str = DEFAULT_TOKEN_URL,
        transport: httpx.BaseTransport | None = None,
        timeout_s: float = 10.0,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._refresh_token = refresh_token
        self._access_token = access_token
        self._token_url = token_url
        self._transport = transport
        self._timeout_s = timeout_s
        self._lock = threading.Lock()
        self._cached: str = ""
        self._expires_at: float = 0.0

    @property
    def configured(self) -> bool:
        if self._access_token:
            return True
        return bool(self._client_id and self._client_secret)

    @property
    def missing(self) -> list[str]:
        if self._access_token:
            return []
        missing: list[str] = []
        if not self._client_id:
            missing.append("client_id")
        if not self._client_secret:
            missing.append("client_secret")
        return missing

    def _post(self, data: dict[str, str]) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=self._timeout_s, transport=self._transport) as client:
                response = client.post(
                    self._token_url,
                    data=data,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
        except httpx.HTTPError as exc:
            raise StepError(f"linkedin: token endpoint unreachable: {type(exc).__name__}", kind="transient") from exc
        if response.status_code in (400, 401, 403):
            raise ConfigurationError(
                f"linkedin: token request rejected (HTTP {response.status_code}). "
                "Check client_id/client_secret and that the app has Talent API access.",
                details={"status": response.status_code},
            )
        if response.status_code == 429 or response.status_code >= 500:
            raise StepError(
                f"linkedin: token endpoint unavailable (HTTP {response.status_code})",
                kind="transient",
            )
        try:
            return response.json()
        except ValueError as exc:
            raise StepError("linkedin: token endpoint returned invalid JSON", kind="terminal") from exc

    def token(self) -> str:
        if self._access_token and not self._refresh_token:
            return self._access_token
        with self._lock:
            if self._cached and time.monotonic() < self._expires_at:
                return self._cached
            if not self.configured:
                raise ConfigurationError(
                    f"linkedin: credentials incomplete (missing {', '.join(self.missing)}); "
                    "nothing is scraped and no request was attempted",
                    details={"missing": self.missing},
                )
            if self._refresh_token:
                payload = {
                    "grant_type": "refresh_token",
                    "refresh_token": self._refresh_token,
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                }
            else:
                payload = {
                    "grant_type": "client_credentials",
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                }
            data = self._post(payload)
            token = _text(data.get("access_token"))
            if not token:
                raise ConfigurationError(
                    "linkedin: token endpoint returned no access_token — confirm the grant type "
                    "enabled for your app"
                )
            expires_in = _number(data.get("expires_in"), 3600)
            self._cached = token
            self._expires_at = time.monotonic() + max(60.0, expires_in - 60.0)
            return token


class LinkedInSourceAdapter:
    """SourceAdapter for LinkedIn Talent search (partner API)."""

    key = "linkedin"

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        client_id: str = "",
        client_secret: str = "",
        refresh_token: str = "",
        access_token: str = "",
        token_url: str = DEFAULT_TOKEN_URL,
        search_path: str = DEFAULT_SEARCH_PATH,
        api_version: str = DEFAULT_API_VERSION,
        mode: str = "live",
        cost_per_profile: float = 0.0,
        require_email: bool = True,
        page_size: int = PAGE_SIZE,
        max_pages: int = 4,
        timeout_s: float = 12.0,
        transport: httpx.BaseTransport | None = None,
        tokens: LinkedInTokenProvider | None = None,
    ) -> None:
        self.mode = mode
        self.base_url = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
        self.search_path = "/" + (search_path or DEFAULT_SEARCH_PATH).strip("/")
        self.api_version = (api_version or DEFAULT_API_VERSION).strip()
        self.cost_per_profile = max(0.0, cost_per_profile)
        self.require_email = require_email
        self.page_size = max(1, min(page_size, 50))
        self.max_pages = max(1, max_pages)
        self._timeout_s = timeout_s
        self._transport = transport
        self._tokens = tokens or LinkedInTokenProvider(
            client_id=client_id,
            client_secret=client_secret,
            refresh_token=refresh_token,
            access_token=access_token,
            token_url=token_url,
            transport=transport,
            timeout_s=timeout_s,
        )

    # -- configuration -----------------------------------------------------------
    @property
    def configured(self) -> bool:
        return self._tokens.configured

    @property
    def missing(self) -> list[str]:
        return self._tokens.missing

    def _require_configured(self) -> None:
        if self.configured:
            return
        raise ConfigurationError(
            "linkedin: live mode selected but credentials are incomplete "
            f"(missing {', '.join(self.missing)}). Add client id/secret or a refresh token; "
            "nothing is scraped.",
            details={"connector": "linkedin", "missing": self.missing},
        )

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._tokens.token()}",
            "Accept": "application/json",
            "X-Restli-Protocol-Version": RESTLI_VERSION,
            "LinkedIn-Version": self.api_version,
        }

    def _params(self, query: SearchQuery, *, start: int, count: int) -> dict[str, Any]:
        keywords = query.boolean or " ".join(query.titles + query.must_skills)
        params: dict[str, Any] = {"start": start, "count": count}
        if keywords:
            params["keywords"] = keywords
        if query.location:
            params["location"] = query.location
        return params

    # -- SourceAdapter -----------------------------------------------------------
    def search(self, query: SearchQuery) -> SearchResult:
        self._require_configured()
        started = time.perf_counter()
        limit = max(1, query.limit)
        profiles: list[ProfileDraft] = []
        skipped_no_email = 0
        total = 0
        pages = 0
        while len(profiles) < limit and pages < self.max_pages:
            count = min(self.page_size, limit - len(profiles))
            data = self._get_page(query, start=len(profiles), count=count)
            elements = _elements(data.get("elements") or data.get("profiles"))
            total = int(_number(_dict(data.get("paging")).get("total"), total or len(elements)))
            pages += 1
            for item in elements:
                profile = map_linkedin_profile(item)
                if profile is None or profile.external_id in query.exclude_external_ids:
                    continue
                if self.require_email and not profile.email:
                    skipped_no_email += 1
                    continue
                profiles.append(profile)
            if len(elements) < count:
                break
        profiles = profiles[:limit]
        return SearchResult(
            connector=self.key,
            profiles=profiles,
            cost_usd=round(len(profiles) * self.cost_per_profile, 4),
            took_ms=int((time.perf_counter() - started) * 1000),
            truncated=len(profiles) >= limit and total > len(profiles),
            meta={
                "vendor": "linkedin",
                "pages": pages,
                "total_available": total,
                "with_email": sum(1 for profile in profiles if profile.email),
                "skipped_no_email": skipped_no_email,
                "api_version": self.api_version,
            },
        )

    def _get_page(self, query: SearchQuery, *, start: int, count: int) -> dict[str, Any]:
        url = f"{self.base_url}{self.search_path}"
        headers = self._headers()
        try:
            with httpx.Client(timeout=self._timeout_s, transport=self._transport) as client:
                response = client.get(url, params=self._params(query, start=start, count=count), headers=headers)
        except httpx.TimeoutException as exc:
            raise StepError("linkedin: search timed out", kind="transient") from exc
        except httpx.HTTPError as exc:
            raise StepError(
                f"linkedin: search transport error: {type(exc).__name__}", kind="transient"
            ) from exc

        if response.status_code == 401:
            # Token may have been revoked mid-run; refresh once if we hold a refresh token.
            self._tokens = LinkedInTokenProvider(
                client_id=getattr(self._tokens, "_client_id", ""),
                client_secret=getattr(self._tokens, "_client_secret", ""),
                refresh_token=getattr(self._tokens, "_refresh_token", ""),
                access_token="",
                token_url=getattr(self._tokens, "_token_url", DEFAULT_TOKEN_URL),
                transport=self._transport,
                timeout_s=self._timeout_s,
            )
            try:
                headers = self._headers()
                with httpx.Client(timeout=self._timeout_s, transport=self._transport) as client:
                    response = client.get(
                        url, params=self._params(query, start=start, count=count), headers=headers
                    )
            except httpx.HTTPError as exc:
                raise StepError("linkedin: retry after 401 failed", kind="transient") from exc

        if response.status_code == 403:
            raise ConfigurationError(
                "linkedin: access denied (HTTP 403). The app or member is not enabled for LinkedIn "
                "Talent APIs — confirm the partner agreement and granted scopes.",
                details={"status": 403},
            )
        if response.status_code == 429:
            retry_after = _number(response.headers.get("Retry-After"), 0)
            raise StepError(
                "linkedin: rate limited (HTTP 429)",
                kind="transient",
                details={"retry_after": retry_after or None},
            )
        if response.status_code >= 500:
            raise StepError(
                f"linkedin: upstream error (HTTP {response.status_code})", kind="transient"
            )
        if response.status_code >= 400:
            raise StepError(
                f"linkedin: search rejected (HTTP {response.status_code}) — check search_path "
                "and api_version",
                kind="terminal",
                details={"status": response.status_code},
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise StepError("linkedin: search returned invalid JSON", kind="terminal") from exc
        if not isinstance(payload, dict):
            raise StepError("linkedin: search returned an unexpected payload", kind="terminal")
        return payload

    def health(self) -> dict[str, Any]:
        started = time.perf_counter()
        if not self.configured:
            return {
                "connector": self.key,
                "mode": self.mode,
                "ok": False,
                "reason": f"credentials incomplete (missing {', '.join(self.missing)})",
                "missing": self.missing,
            }
        try:
            token = self._tokens.token()
        except (ConfigurationError, StepError) as exc:
            return {
                "connector": self.key,
                "mode": self.mode,
                "ok": False,
                "reason": getattr(exc, "message", str(exc)),
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
        return {
            "connector": self.key,
            "mode": self.mode,
            "ok": True,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "detail": {
                "auth": "oauth2" if not token.startswith("AQ") else "token",
                "base_url": self.base_url,
                "search_path": self.search_path,
                "api_version": self.api_version,
                "note": "token acquired; search is probed next",
            },
        }


def readiness_checks(*, config: dict[str, Any], mode: str, has_secret: bool, has_refresh: bool) -> list[dict[str, str]]:
    """Static (no network) LinkedIn readiness checklist used by the API and the UI."""
    checks: list[dict[str, str]] = []

    def add(name: str, ok: bool, detail: str, *, warn: bool = False) -> None:
        status = "pass" if ok else ("warn" if warn else "fail")
        checks.append({"name": name, "status": status, "detail": detail})

    if mode in ("simulated", "sandbox"):
        add("mode", True, f"{mode} mode — no credentials required")
        if mode == "sandbox":
            add("fixtures", True, "9 recorded LinkedIn-shaped profiles; mapping is the production one")
        add("partner access", True, "not required in this mode", warn=True)
        return checks
    add("client id", bool(_text(config.get("client_id"))), "issued with the LinkedIn developer app")
    add(
        "client secret",
        bool(has_secret),
        "stored encrypted; only the last four characters are shown" if has_secret else "missing",
    )
    add(
        "refresh token",
        bool(has_refresh),
        "present — long-lived refresh is preferred" if has_refresh else "optional; client-credentials grant will be used",
        warn=not has_refresh,
    )
    add("base url", bool(_text(config.get("base_url")) or True), _text(config.get("base_url")) or DEFAULT_BASE_URL)
    add(
        "api version",
        bool(_text(config.get("api_version"))),
        _text(config.get("api_version")) or DEFAULT_API_VERSION,
        warn=not bool(_text(config.get("api_version"))),
    )
    add(
        "contact details",
        False,
        "LinkedIn search omits email unless Contact Info is enabled. Profiles without an email are "
        "skipped by default — confirm this capability before go-live.",
        warn=True,
    )
    add(
        "partner tier",
        False,
        "Talent/Recruiter API access must be enabled for this app by LinkedIn — this cannot be "
        "verified without credentials.",
        warn=True,
    )
    return checks
