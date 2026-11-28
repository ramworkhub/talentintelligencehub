from __future__ import annotations

from typing import Any

from hiring.core.config import Settings
from hiring.core.errors import ConfigurationError
from hiring.core.flags import FlagService
from hiring.integrations.catalog import known_keys as catalog_keys
from hiring.integrations.llm import build_llm
from hiring.integrations.live import HttpSourceAdapter, LiveCalendar, LiveMessaging
from hiring.integrations.ports import CalendarPort, MessagingPort, SourceAdapter
from hiring.integrations.providers.hackernews import HackerNewsSourceAdapter
from hiring.integrations.providers.linkedin import LinkedInSourceAdapter
from hiring.integrations.providers.manual import ManualPoolAdapter
from hiring.integrations.providers.sandbox import LinkedInSandboxAdapter
from hiring.integrations.sim.adapters import SimulatedCalendar, SimulatedMessaging, SimulatedSourceAdapter

_HTTP_MODES = frozenset({"live", "sandbox"})

_CHANNEL_FLAGS = {
    "naukri": "sourcing.naukri",
    "linkedin": "sourcing.linkedin",
    "indeed": "sourcing.indeed",
    "referrals": "sourcing.referrals",
    "internal": "sourcing.referrals",
}


class IntegrationRegistry:
    """Builds adapters from configuration. The only place that knows simulated vs live."""

    def __init__(self, settings: Settings, flags: FlagService) -> None:
        self._settings = settings
        self._flags = flags
        self._known: set[str] = set(settings.sourcing.connectors) | set(catalog_keys())
        self._disabled: set[str] = set()
        self._pool_loader = None
        self._sources: dict[str, SourceAdapter] = {}
        for key, cfg in settings.sourcing.connectors.items():
            if not cfg.enabled:
                self._disabled.add(key)
                continue
            self._sources[key] = self._build_source(key, cfg.mode, {})
        self._messaging: dict[str, MessagingPort] = {
            "email": SimulatedMessaging("email", settings.simulation, cfg_from(settings, "email"))
            if settings.messaging.email.mode == "simulated"
            else LiveMessaging("email"),
            "whatsapp": SimulatedMessaging("whatsapp", settings.simulation, cfg_from(settings, "whatsapp"))
            if settings.messaging.whatsapp.mode == "simulated"
            else LiveMessaging("whatsapp"),
        }
        self._calendar: CalendarPort = SimulatedCalendar(settings.simulation)
        self._llm = build_llm(settings.llm)

    def set_pool_loader(self, loader: Any) -> None:
        """Inject the manual-pool query used by the `manual` adapter."""
        self._pool_loader = loader
        if "manual" in self._sources:
            self._sources["manual"] = ManualPoolAdapter(loader=loader)

    def _build_source(self, key: str, mode: str, config: dict[str, Any]) -> SourceAdapter:
        if key == "manual":
            return ManualPoolAdapter(loader=self._pool_loader)
        if key == "hn":
            return HackerNewsSourceAdapter()
        if key == "linkedin" and mode == "sandbox":
            return LinkedInSandboxAdapter(cost_per_profile=float(config.get("cost_per_profile") or 0))
        if key == "linkedin" and mode == "live":
            return LinkedInSourceAdapter(
                base_url=str(config.get("base_url") or ""),
                client_id=str(config.get("client_id") or ""),
                client_secret=str(config.get("client_secret") or ""),
                refresh_token=str(config.get("refresh_token") or ""),
                access_token=str(config.get("access_token") or ""),
                token_url=str(config.get("token_url") or "") or "https://www.linkedin.com/oauth/v2/accessToken",
                search_path=str(config.get("search_path") or "") or "/v2/talentSearch",
                api_version=str(config.get("api_version") or "") or "202601",
                mode=mode,
                cost_per_profile=float(config.get("cost_per_profile") or 0),
            )
        if mode in _HTTP_MODES:
            return HttpSourceAdapter(
                key,
                base_url=str(config.get("base_url") or ""),
                api_key=config.get("api_key") or "",
                partner_id=str(config.get("partner_id") or ""),
                region=str(config.get("region") or ""),
                mode=mode,
            )
        return SimulatedSourceAdapter(key, self._settings.simulation)

    # -- runtime configuration ----------------------------------------------------
    def configure(
        self, key: str, *, mode: str, config: dict[str, Any], enabled: bool = True
    ) -> SourceAdapter | None:
        """Swap the adapter for `key` after a connector is edited in the UI.

        Called on every PUT so the sourcing agent — which reads adapters from this registry on
        each step — picks up the new mode/credentials without a process restart. Disabling a
        connector removes its adapter entirely, so lookups fail closed.
        """
        if key not in self._known:
            raise ConfigurationError(f"unknown source connector: {key}")
        if not enabled:
            self._sources.pop(key, None)
            self._disabled.add(key)
            return None
        adapter = self._build_source(key, mode, config)
        self._sources[key] = adapter
        self._disabled.discard(key)
        return adapter

    def is_configured(self, key: str) -> bool:
        adapter = self._sources.get(key)
        return bool(adapter is not None and getattr(adapter, "configured", True))

    # -- accessors --------------------------------------------------------------
    @property
    def llm(self):
        return self._llm

    def available_sources(self, *, org_id: str | None = None, session: Any = None) -> dict[str, SourceAdapter]:
        out: dict[str, SourceAdapter] = {}
        for key, adapter in self._sources.items():
            flag = _CHANNEL_FLAGS.get(key)
            if flag and not self._flags.is_enabled(flag, org_id=org_id, session=session):
                continue
            # Live/sandbox adapters without credentials stay out of agent runs: fail closed
            # rather than failing the step mid-flight.
            if not getattr(adapter, "configured", True):
                continue
            out[key] = adapter
        return out

    def source(self, key: str) -> SourceAdapter:
        if key in self._disabled:
            raise ConfigurationError(f"{key}: connector is disabled")
        if key not in self._sources:
            raise ConfigurationError(f"unknown source connector: {key}")
        return self._sources[key]

    def messaging(self, channel: str) -> MessagingPort:
        if channel not in self._messaging:
            from hiring.core.errors import ConfigurationError

            raise ConfigurationError(f"unknown messaging channel: {channel}")
        return self._messaging[channel]

    @property
    def calendar(self) -> CalendarPort:
        return self._calendar


def cfg_from(settings: Settings, channel: str) -> str | None:
    cfg = getattr(settings.messaging, channel, None)
    return getattr(cfg, "from_address", None) if cfg else None
