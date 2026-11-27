"""Feature flags: config file -> env overrides -> per-tenant DB overrides.

Fail-closed: unknown flag => disabled + warning. Never `KeyError`, never default-on.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from hiring.core.config import CONFIG_DIR
from hiring.core.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class FlagDefinition:
    key: str
    enabled: bool
    owner: str
    description: str
    expires: str | None = None


def _env_name(key: str) -> str:
    return "FEATURE__" + key.replace(".", "__").upper()


class FlagService:
    def __init__(self, path: Path | None = None, overrides: dict[str, bool] | None = None) -> None:
        self._path = path or (CONFIG_DIR / "features.yaml")
        self._defs: dict[str, FlagDefinition] = {}
        self._overrides = overrides or {}
        self.reload()

    def reload(self) -> None:
        raw = yaml.safe_load(self._path.read_text(encoding="utf-8")) or {}
        defs: dict[str, FlagDefinition] = {}
        for key, cfg in (raw.get("flags") or {}).items():
            cfg = cfg or {}
            enabled = bool(cfg.get("enabled", False))
            env_value = os.environ.get(_env_name(key))
            if env_value is not None:
                enabled = env_value.strip().lower() in ("1", "true", "yes", "on")
            if key in self._overrides:
                enabled = self._overrides[key]
            defs[key] = FlagDefinition(
                key=key,
                enabled=enabled,
                owner=cfg.get("owner", "unknown"),
                description=cfg.get("description", ""),
                expires=cfg.get("expires"),
            )
        self._defs = defs

    def has(self, key: str) -> bool:
        return key in self._defs

    def definitions(self) -> list[FlagDefinition]:
        return sorted(self._defs.values(), key=lambda d: d.key)

    def is_enabled(self, key: str, *, org_id: str | None = None, session: Any = None) -> bool:
        definition = self._defs.get(key)
        if definition is None:
            logger.warning("unknown feature flag consulted", extra={"extra_data": {"flag": key}})
            return False
        if session is not None and org_id:
            from hiring.domain.models import TenantFlag  # local import: core must not depend on domain

            row = session.get(TenantFlag, (org_id, key))
            if row is not None:
                return bool(row.enabled)
        return definition.enabled

    def require(self, key: str, *, org_id: str | None = None, session: Any = None) -> None:
        if not self.is_enabled(key, org_id=org_id, session=session):
            from hiring.core.errors import PolicyDenied

            raise PolicyDenied(f"feature disabled: {key}")


@lru_cache
def get_flags() -> FlagService:
    return FlagService()


def reset_flags_cache() -> None:
    get_flags.cache_clear()
