from __future__ import annotations

from typing import Any

from hiring.core.config import Settings
from hiring.core.flags import FlagService
from hiring.integrations.llm import build_llm
from hiring.integrations.live import LiveCalendar, LiveMessaging, LiveSourceAdapter
from hiring.integrations.ports import CalendarPort, MessagingPort, SourceAdapter
from hiring.integrations.sim.adapters import SimulatedCalendar, SimulatedMessaging, SimulatedSourceAdapter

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
        self._sources: dict[str, SourceAdapter] = {}
        for key, cfg in settings.sourcing.connectors.items():
            self._sources[key] = self._build_source(key, cfg.mode)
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

    def _build_source(self, key: str, mode: str) -> SourceAdapter:
        if mode == "live":
            return LiveSourceAdapter(key)
        return SimulatedSourceAdapter(key, self._settings.simulation)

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
            out[key] = adapter
        return out

    def source(self, key: str) -> SourceAdapter:
        if key not in self._sources:
            from hiring.core.errors import ConfigurationError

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
