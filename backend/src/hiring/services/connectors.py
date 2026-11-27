from __future__ import annotations

from typing import Any

from sqlalchemy import select

from hiring.core.config import Settings
from hiring.core.security import Principal
from hiring.db import Database
from hiring.domain.models import SourceConnector
from hiring.services import audit


class ConnectorService:
    def __init__(self, db: Database, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    def _ensure_rows(self, session: Any, org_id: str) -> list[SourceConnector]:
        rows = list(session.scalars(select(SourceConnector).where(SourceConnector.org_id == org_id)))
        existing = {row.key for row in rows}
        for key, cfg in self._settings.sourcing.connectors.items():
            if key in existing:
                continue
            row = SourceConnector(
                org_id=org_id,
                key=key,
                display_name=cfg.display_name,
                mode=cfg.mode,
                enabled=cfg.enabled,
                quota_per_day=cfg.quota_per_day,
                cost_per_profile=cfg.cost_per_profile,
                health="ok" if cfg.mode == "simulated" else "unconfigured",
                meta={},
            )
            session.add(row)
            rows.append(row)
        session.flush()
        return rows

    def list(self, principal: Principal) -> dict[str, Any]:
        with self._db.session() as s:
            rows = self._ensure_rows(s, principal.org_id)
            items = [
                {
                    "key": row.key,
                    "display_name": row.display_name,
                    "mode": row.mode,
                    "enabled": row.enabled,
                    "quota_per_day": row.quota_per_day,
                    "used_today": row.used_today,
                    "cost_per_profile": row.cost_per_profile,
                    "health": row.health,
                    "last_sync_at": row.last_sync_at.isoformat() if row.last_sync_at else None,
                }
                for row in sorted(rows, key=lambda r: r.display_name)
            ]
            total_cost = sum(row.used_today * row.cost_per_profile for row in rows)
            return {"items": items, "estimated_spend_usd": round(total_cost, 2)}

    def set_enabled(
        self, principal: Principal, key: str, enabled: bool, *, ip: str | None = None
    ) -> dict[str, Any]:
        principal.require("flag:read") if enabled is False else principal.require("requisition:update")
        with self._db.session() as s:
            rows = self._ensure_rows(s, principal.org_id)
            row = next((r for r in rows if r.key == key), None)
            if row is None:
                from hiring.core.errors import NotFound

                raise NotFound(f"connector {key} not found")
            before = row.enabled
            row.enabled = enabled
            audit.record(
                s, org_id=principal.org_id, action="connector.toggled", entity_type="connector",
                entity_id=f"{principal.org_id}:{key}", actor_id=principal.user_id,
                before={"enabled": before}, after={"enabled": enabled}, ip=ip,
            )
            return {"key": row.key, "enabled": row.enabled, "mode": row.mode}
