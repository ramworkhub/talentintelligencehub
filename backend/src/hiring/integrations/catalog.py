"""Static catalog of job-board connectors: what each one is and what it needs to go live.

The catalog is metadata only — it never performs network calls and never claims a vendor
works without credentials. Naukri, LinkedIn and Indeed are partner/procured APIs: without an
approved endpoint and key the connector stays fail-closed (no scraping, no browser automation).
The simulated adapters remain available for local development and demos.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

Access = Literal["partner", "public", "internal"]
FieldKind = Literal["text", "password", "url", "select"]

_REGION_OPTIONS = ("in", "us", "emea", "apac")


@dataclass(frozen=True, slots=True)
class ConnectorField:
    """One input the configuration wizard must collect for a connector."""

    name: str
    label: str
    type: FieldKind
    required: bool = False
    help: str = ""
    options: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "label": self.label,
            "type": self.type,
            "required": self.required,
            "help": self.help,
        }
        if self.options:
            payload["options"] = list(self.options)
        return payload


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    key: str
    display_name: str
    vendor: str
    access: Access
    capabilities: tuple[str, ...]
    requires: tuple[ConnectorField, ...]
    docs_url: str
    notes: str
    modes: tuple[str, ...] = ("simulated", "live")

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "display_name": self.display_name,
            "vendor": self.vendor,
            "access": self.access,
            "capabilities": list(self.capabilities),
            "requires": [field.as_dict() for field in self.requires],
            "docs_url": self.docs_url,
            "notes": self.notes,
            "modes": list(self.modes),
        }


_BASE_URL = ConnectorField(
    name="base_url",
    label="API base URL",
    type="url",
    required=True,
    help="Partner API root, e.g. https://partner.example.com/v1. Required for live mode.",
)
_API_KEY = ConnectorField(
    name="api_key",
    label="API key",
    type="password",
    required=True,
    help="Stored encrypted; only the last four characters are ever shown again.",
)
_PARTNER_ID = ConnectorField(
    name="partner_id",
    label="Partner / contract ID",
    type="text",
    required=False,
    help="Contract or app id issued with your partner agreement, if the vendor requires one.",
)
_CLIENT_ID = ConnectorField(
    name="client_id",
    label="OAuth client ID",
    type="text",
    required=True,
    help="Issued with the LinkedIn developer app that has Talent API access.",
)
_CLIENT_SECRET = ConnectorField(
    name="client_secret",
    label="OAuth client secret",
    type="password",
    required=True,
    help="Stored encrypted; only the last four characters are shown. Never commit it.",
)
_REFRESH_TOKEN = ConnectorField(
    name="refresh_token",
    label="Refresh token (preferred)",
    type="password",
    required=False,
    help="Long-lived member/app token. When present it is used before client credentials.",
)
_BASE_URL_OPTIONAL = ConnectorField(
    name="base_url",
    label="API base URL",
    type="url",
    required=False,
    help="Defaults to https://api.linkedin.com; override only if your contract specifies a gateway.",
)
_API_VERSION = ConnectorField(
    name="api_version",
    label="LinkedIn-Version",
    type="select",
    required=False,
    help="Versioned API header (YYYYMM). Confirm the version enabled for your app.",
    options=("202601", "202512", "202506"),
)
_REGION = ConnectorField(
    name="region",
    label="Region",
    type="select",
    required=False,
    help="Data-residency / marketplace region used for the search call.",
    options=_REGION_OPTIONS,
)

CATALOG: dict[str, CatalogEntry] = {
    "hn": CatalogEntry(
        key="hn",
        display_name="Hacker News — Who wants to be hired",
        vendor="Y Combinator (Hacker News, public)",
        access="public",
        capabilities=("search",),
        requires=(),
        docs_url="https://news.ycombinator.com/",
        notes=(
            "Reads the monthly public 'Who wants to be hired?' thread through the Algolia HN API — "
            "free, no credentials, no scraping. Only top-level posts with an email are imported; "
            "each profile records consent basis public_post and links back to the comment."
        ),
        modes=("live",),
    ),
    "manual": CatalogEntry(
        key="manual",
        display_name="Manual / CSV upload",
        vendor="Your own list",
        access="internal",
        capabilities=("search",),
        requires=(),
        docs_url="",
        notes=(
            "Paste or upload a CSV exported from anywhere (Naukri/LinkedIn exports, referrals, "
            "agency shortlists). Rows are stored encrypted, scoped to your organisation, and the "
            "manual channel makes them searchable by every requisition — no credentials, no "
            "scraping. This is the fallback while official Naukri/LinkedIn access is pending."
        ),
        modes=("simulated",),
    ),
    "naukri": CatalogEntry(
        key="naukri",
        display_name="Naukri",
        vendor="Info Edge (Naukri)",
        access="partner",
        capabilities=("search", "profile_details", "contact_details"),
        requires=(_BASE_URL, _API_KEY, _PARTNER_ID, _REGION),
        docs_url="https://partner.naukri.com/",
        notes=(
            "Naukri has no public candidate-search API: access requires an Info Edge partner/API "
            "agreement and credentials issued under it. Without base_url and api_key the connector "
            "is fail-closed — nothing is scraped and no browser automation is attempted. Simulated "
            "mode uses the synthetic corpus so the pipeline can be exercised locally."
        ),
        modes=("simulated", "sandbox", "live"),
    ),
    "linkedin": CatalogEntry(
        key="linkedin",
        display_name="LinkedIn Talent",
        vendor="LinkedIn (Microsoft)",
        access="partner",
        capabilities=("search", "profile_details"),
        requires=(_CLIENT_ID, _CLIENT_SECRET, _REFRESH_TOKEN, _API_VERSION, _BASE_URL_OPTIONAL, _PARTNER_ID),
        docs_url="https://learn.microsoft.com/en-us/linkedin/talent/",
        notes=(
            "LinkedIn Talent Solutions APIs are partner-only and must be enabled for your "
            "organisation. This connector authenticates with OAuth 2.0 (refresh token first, then "
            "client credentials) and reads a configurable search path; confirm the exact endpoint "
            "and LinkedIn-Version in your partner documentation. Search results usually omit email: "
            "contact outcomes need the Contact Info capability. Without credentials the connector "
            "is fail-closed: no scraping or browser automation is ever performed. Sandbox mode "
            "replays recorded LinkedIn-shaped fixtures."
        ),
        modes=("simulated", "sandbox", "live"),
    ),
    "indeed": CatalogEntry(
        key="indeed",
        display_name="Indeed",
        vendor="Indeed",
        access="partner",
        capabilities=("search", "profile_details"),
        requires=(_BASE_URL, _API_KEY, _PARTNER_ID, _REGION),
        docs_url="https://docs.indeed.com/",
        notes=(
            "Indeed candidate data is available through its partner/publisher APIs under a "
            "commercial agreement. Without a valid base_url and api_key the connector is "
            "fail-closed — no scraping. Simulated mode uses the synthetic corpus."
        ),
        modes=("simulated", "sandbox", "live"),
    ),
    "internal": CatalogEntry(
        key="internal",
        display_name="Internal ATS / Talent Pool",
        vendor="Your ATS",
        access="internal",
        capabilities=("search", "profile_details", "contact_details"),
        requires=(_BASE_URL, _API_KEY),
        docs_url="",
        notes=(
            "Points at your own ATS or talent-pool REST API. The search and health contract is "
            "documented in hiring.integrations.live. Credentials are optional in simulated mode "
            "and required before live calls are attempted."
        ),
        modes=("simulated", "sandbox", "live"),
    ),
    "referrals": CatalogEntry(
        key="referrals",
        display_name="Employee Referrals",
        vendor="Internal referral programme",
        access="internal",
        capabilities=("referrals", "search"),
        requires=(),
        docs_url="",
        notes=(
            "Referral profiles come from the internal referral programme. Only the simulated "
            "source is implemented today; a live mode would need an ATS webhook or referral "
            "export, so it is not offered yet."
        ),
        modes=("simulated",),
    ),
}

KNOWN_KEYS: tuple[str, ...] = tuple(CATALOG)


def catalog_items() -> list[dict[str, Any]]:
    """Catalog entries in display order (the order the UI renders)."""
    return [CATALOG[key].as_dict() for key in KNOWN_KEYS]


def get_entry(key: str) -> CatalogEntry | None:
    return CATALOG.get(key)


def known_keys() -> tuple[str, ...]:
    return KNOWN_KEYS
