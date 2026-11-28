from __future__ import annotations

import time
from typing import Any

from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from hiring.core.config import Settings
from hiring.core.errors import ConfigurationError, NotFound, StepError, ValidationFailed
from hiring.core.logging import get_logger
from hiring.core.security import FieldCipher, Principal
from hiring.db import Database
from hiring.domain.models import Requisition, SourceConnector, utcnow
from hiring.integrations.catalog import catalog_items, get_entry, known_keys
from hiring.integrations.factory import IntegrationRegistry
from hiring.integrations.live import HttpSourceAdapter
from hiring.integrations.ports import SearchQuery, SourceAdapter
from hiring.integrations.providers.hackernews import HackerNewsSourceAdapter
from hiring.integrations.providers.linkedin import LinkedInSourceAdapter, readiness_checks
from hiring.integrations.providers.manual import ManualPoolAdapter
from hiring.integrations.providers.sandbox import LinkedInSandboxAdapter
from hiring.integrations.sim.adapters import SimulatedSourceAdapter
from hiring.services import audit

logger = get_logger("hiring.services.connectors")

_MODES = ("simulated", "sandbox", "live")
_HTTP_MODES = frozenset({"sandbox", "live"})

# create_all() does not alter existing tables and the repo has no migration runner.
# Add the WP-A columns in place so a dev database keeps working after the model change.
_ADDED_COLUMNS: dict[str, str] = {
    "config": "JSON",
    "last_test_at": "TIMESTAMP",
    "last_test_status": "VARCHAR(20) DEFAULT 'untested'",
    "last_error": "TEXT",
}
_SCHEMA_READY: set[str] = set()


def _ensure_schema(db: Database) -> None:
    if db.url in _SCHEMA_READY:
        return
    try:
        with db.engine.begin() as conn:
            existing = {column["name"] for column in inspect(conn).get_columns("source_connectors")}
            for name, ddl in _ADDED_COLUMNS.items():
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE source_connectors ADD COLUMN {name} {ddl}"))
    except Exception:  # noqa: BLE001 - table may not exist yet; create_all owns that case
        logger.warning("source_connectors schema check skipped for %s", db.url, exc_info=True)
        return
    _SCHEMA_READY.add(db.url)


class ConnectorService:
    def __init__(
        self, db: Database, settings: Settings, integrations: IntegrationRegistry | None = None
    ) -> None:
        self._db = db
        self._settings = settings
        self._integrations = integrations
        self._cipher = FieldCipher(settings.security.field_key)

    # ------------------------------------------------------------------ rows
    def _ensure_rows(self, session: Session, org_id: str) -> list[SourceConnector]:
        _ensure_schema(self._db)
        rows = list(session.scalars(select(SourceConnector).where(SourceConnector.org_id == org_id)))
        existing = {row.key for row in rows}
        defaults: dict[str, dict[str, Any]] = {
            key: {
                "display_name": cfg.display_name,
                "mode": cfg.mode,
                "enabled": cfg.enabled,
                "quota_per_day": cfg.quota_per_day,
                "cost_per_profile": cfg.cost_per_profile,
            }
            for key, cfg in self._settings.sourcing.connectors.items()
        }
        for key in known_keys():
            if key in defaults:
                continue
            entry = get_entry(key)
            defaults[key] = {
                "display_name": entry.display_name if entry else key,
                "mode": "simulated",
                "enabled": False,
                "quota_per_day": 100,
                "cost_per_profile": 0.0,
            }
        for key, spec in defaults.items():
            if key in existing:
                continue
            row = SourceConnector(
                org_id=org_id,
                key=key,
                health="ok" if spec["mode"] == "simulated" else "unconfigured",
                meta={},
                config={},
                last_test_status="untested",
                **spec,
            )
            session.add(row)
            rows.append(row)
        session.flush()
        return rows

    def _row(self, session: Session, org_id: str, key: str) -> SourceConnector:
        rows = self._ensure_rows(session, org_id)
        row = next((candidate for candidate in rows if candidate.key == key), None)
        if row is None:
            raise NotFound(f"connector {key} not found")
        return row

    # ------------------------------------------------------------------ secrets
    def _api_key(self, row: SourceConnector) -> str:
        return self._cipher.decrypt((row.config or {}).get("api_key_enc")) or ""

    def _secret(self, row: SourceConnector, name: str) -> str:
        return self._cipher.decrypt((row.config or {}).get(f"{name}_enc")) or ""

    def _masked_secret(self, row: SourceConnector, name: str) -> str:
        value = self._secret(row, name)
        if not value:
            return ""
        return f"****{value[-4:]}" if len(value) >= 8 else "****"

    def _masked(self, row: SourceConnector) -> str:
        config = row.config or {}
        last4 = config.get("api_key_last4")
        if not last4 and config.get("api_key_enc"):
            key = self._api_key(row)
            last4 = key[-4:] if len(key) >= 8 else ""
        return f"****{last4}" if last4 else ("****" if config.get("api_key_enc") else "")

    def _configured(self, row: SourceConnector) -> bool:
        if (row.mode or "simulated") == "simulated":
            return True
        config = row.config or {}
        if row.key == "linkedin":
            if (row.mode or "") == "sandbox":
                return True
            if (row.mode or "") == "live":
                return bool(
                    self._secret(row, "access_token")
                    or (config.get("client_id") and self._secret(row, "client_secret"))
                )
        if row.key in ("hn", "manual"):
            return True
        return bool(config.get("base_url") and self._api_key(row))

    def _adapter_for(self, row: SourceConnector, *, require_enabled: bool = True) -> SourceAdapter:
        if require_enabled and not row.enabled:
            raise ConfigurationError(
                f"{row.key}: connector is disabled; enable it before testing or syncing"
            )
        config = row.config or {}
        mode = row.mode or "simulated"
        if row.key == "hn":
            return HackerNewsSourceAdapter()
        if row.key == "manual":
            from hiring.services.talent_pool import TalentPoolService

            return ManualPoolAdapter(
                loader=TalentPoolService(self._db, self._settings).drafts_for,
                cost_per_profile=float(row.cost_per_profile or 0),
            )
        if row.key == "linkedin":
            if mode == "sandbox":
                return LinkedInSandboxAdapter(cost_per_profile=float(row.cost_per_profile or 0))
            return LinkedInSourceAdapter(
                base_url=str(config.get("base_url") or ""),
                client_id=str(config.get("client_id") or ""),
                client_secret=self._secret(row, "client_secret"),
                refresh_token=self._secret(row, "refresh_token"),
                access_token=self._secret(row, "access_token"),
                token_url=str(config.get("token_url") or ""),
                search_path=str(config.get("search_path") or ""),
                api_version=str(config.get("api_version") or ""),
                mode=mode,
                cost_per_profile=float(row.cost_per_profile or 0),
            )
        if mode in _HTTP_MODES:
            return HttpSourceAdapter(
                row.key,
                base_url=str(config.get("base_url") or ""),
                api_key=self._api_key(row),
                partner_id=str(config.get("partner_id") or ""),
                region=str(config.get("region") or ""),
                mode=mode,
            )
        return SimulatedSourceAdapter(row.key, self._settings.simulation)

    def _push_registry(self, row: SourceConnector) -> None:
        """Make a configuration change visible to the sourcing agent immediately."""
        if self._integrations is None:
            return
        config = row.config or {}
        self._integrations.configure(
            row.key,
            mode=row.mode or "simulated",
            config={
                "base_url": str(config.get("base_url") or ""),
                "partner_id": str(config.get("partner_id") or ""),
                "region": str(config.get("region") or ""),
                "notes": str(config.get("notes") or ""),
                "api_key": self._api_key(row),
                "client_id": str(config.get("client_id") or ""),
                "client_secret": self._secret(row, "client_secret"),
                "refresh_token": self._secret(row, "refresh_token"),
                "access_token": self._secret(row, "access_token"),
                "api_version": str(config.get("api_version") or ""),
                "token_url": str(config.get("token_url") or ""),
                "search_path": str(config.get("search_path") or ""),
                "cost_per_profile": float(row.cost_per_profile or 0),
            },
            enabled=row.enabled,
        )

    # ------------------------------------------------------------------ views
    def _view(self, row: SourceConnector) -> dict[str, Any]:
        config = row.config or {}
        return {
            "key": row.key,
            "display_name": row.display_name,
            "mode": row.mode,
            "enabled": row.enabled,
            "quota_per_day": row.quota_per_day,
            "used_today": row.used_today,
            "cost_per_profile": row.cost_per_profile,
            "health": row.health,
            "last_sync_at": row.last_sync_at.isoformat() if row.last_sync_at else None,
            "configured": self._configured(row),
            "config": {
                "base_url": config.get("base_url", ""),
                "partner_id": config.get("partner_id", ""),
                "region": config.get("region", ""),
                "api_key_masked": self._masked(row),
                "client_id": config.get("client_id", ""),
                "client_secret_masked": self._masked_secret(row, "client_secret"),
                "refresh_token_masked": self._masked_secret(row, "refresh_token"),
                "access_token_masked": self._masked_secret(row, "access_token"),
                "api_version": config.get("api_version", ""),
                "token_url": config.get("token_url", ""),
                "search_path": config.get("search_path", ""),
                "notes": config.get("notes", ""),
            },
            "last_test_at": row.last_test_at.isoformat() if row.last_test_at else None,
            "last_test_status": row.last_test_status or "untested",
            "last_error": row.last_error,
        }

    def _snapshot(self, row: SourceConnector) -> dict[str, Any]:
        """Audit-safe diff: never includes the API key, only its masked form."""
        return {
            "mode": row.mode,
            "enabled": row.enabled,
            "quota_per_day": row.quota_per_day,
            "cost_per_profile": row.cost_per_profile,
            "base_url": (row.config or {}).get("base_url", ""),
            "partner_id": (row.config or {}).get("partner_id", ""),
            "region": (row.config or {}).get("region", ""),
            "notes": (row.config or {}).get("notes", ""),
            "api_key_masked": self._masked(row),
            "client_id": (row.config or {}).get("client_id", ""),
            "client_secret_masked": self._masked_secret(row, "client_secret"),
            "refresh_token_masked": self._masked_secret(row, "refresh_token"),
            "access_token_masked": self._masked_secret(row, "access_token"),
            "api_version": (row.config or {}).get("api_version", ""),
            "token_url": (row.config or {}).get("token_url", ""),
            "search_path": (row.config or {}).get("search_path", ""),
        }

    # ------------------------------------------------------------------ readiness
    def readiness(self, principal: Principal, key: str, *, mode_override: str | None = None) -> dict[str, Any]:
        """Static go-live checklist. Never performs a network call — probe with /test."""
        principal.require("requisition:read")
        entry = get_entry(key)
        if entry is None:
            raise NotFound(f"connector {key} not found")
        with self._db.session() as session:
            row = self._row(session, principal.org_id, key)
            config = dict(row.config or {})
            mode = mode_override if mode_override in _MODES else (row.mode or "simulated")
            if key == "hn":
                checks = [
                    {"name": "mode", "status": "pass", "detail": "live public feed — no credentials"},
                    {
                        "name": "source",
                        "status": "pass",
                        "detail": "Hacker News 'Who wants to be hired?' via the public Algolia API",
                    },
                    {
                        "name": "consent",
                        "status": "warn",
                        "detail": "profiles are self-posted; treat as public_post and honour opt-outs",
                    },
                ]
            elif key == "linkedin":
                checks = readiness_checks(
                    config=config,
                    mode=mode,
                    has_secret=bool(self._secret(row, "client_secret")),
                    has_refresh=bool(self._secret(row, "refresh_token") or self._secret(row, "access_token")),
                )
            else:
                checks = [
                    {
                        "name": "mode",
                        "status": "pass" if mode == "simulated" else "warn",
                        "detail": f"{mode} mode",
                    },
                    {
                        "name": "base url",
                        "status": "pass" if config.get("base_url") else ("warn" if mode == "simulated" else "fail"),
                        "detail": config.get("base_url") or "not set",
                    },
                    {
                        "name": "api key",
                        "status": "pass" if self._api_key(row) else ("warn" if mode == "simulated" else "fail"),
                        "detail": self._masked(row) or "not set",
                    },
                ]
            failures = [check for check in checks if check["status"] == "fail"]
            warnings = len([check for check in checks if check["status"] == "warn"])
            configured = (
                True
                if mode in ("simulated", "sandbox")
                else bool(
                    self._secret(row, "access_token")
                    or ((row.config or {}).get("client_id") and self._secret(row, "client_secret"))
                )
                if key == "linkedin"
                else bool((row.config or {}).get("base_url") and self._api_key(row))
            )
            ready = not failures and configured
            next_actions: list[str] = []
            if mode == "simulated":
                next_actions.append("Switch the mode to sandbox to rehearse with recorded LinkedIn data")
            for check in failures:
                next_actions.append(f"Provide {check['name']}")
            if mode == "live" and not failures:
                next_actions.append("Run the connection test, then activate")
            return {
                "key": key,
                "display_name": entry.display_name,
                "mode": mode,
                "ready": ready,
                "checks": checks,
                "failures": [check["name"] for check in failures],
                "warnings": warnings,
                "next_actions": next_actions,
                "last_test_at": row.last_test_at.isoformat() if row.last_test_at else None,
                "last_test_status": row.last_test_status or "untested",
                "last_error": row.last_error,
            }

    # ------------------------------------------------------------------ public API
    def catalog(self, principal: Principal) -> dict[str, Any]:
        principal.require("requisition:read")
        return {"items": catalog_items()}

    def list(self, principal: Principal) -> dict[str, Any]:
        with self._db.session() as session:
            rows = self._ensure_rows(session, principal.org_id)
            items = [self._view(row) for row in sorted(rows, key=lambda r: r.display_name)]
            total_cost = sum(row.used_today * row.cost_per_profile for row in rows)
            return {"items": items, "estimated_spend_usd": round(total_cost, 2)}

    def configure(
        self,
        principal: Principal,
        key: str,
        *,
        mode: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        partner_id: str | None = None,
        region: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        refresh_token: str | None = None,
        access_token: str | None = None,
        api_version: str | None = None,
        token_url: str | None = None,
        search_path: str | None = None,
        daily_quota: int | None = None,
        cost_per_profile: float | None = None,
        enabled: bool | None = None,
        notes: str | None = None,
        ip: str | None = None,
    ) -> dict[str, Any]:
        principal.require("requisition:update")
        entry = get_entry(key)
        if entry is None:
            raise NotFound(f"connector {key} not found")
        if mode is not None and mode not in _MODES:
            raise ValidationFailed(f"{key}: unknown mode '{mode}' (use {', '.join(_MODES)})")
        if mode is not None and mode not in entry.modes:
            raise ValidationFailed(
                f"{key}: mode '{mode}' is not available for this vendor "
                f"(choose {', '.join(entry.modes)})"
            )
        if daily_quota is not None and daily_quota < 0:
            raise ValidationFailed(f"{key}: daily_quota cannot be negative")
        if cost_per_profile is not None and cost_per_profile < 0:
            raise ValidationFailed(f"{key}: cost_per_profile cannot be negative")

        with self._db.session() as session:
            row = self._row(session, principal.org_id, key)
            before = self._snapshot(row)
            if mode is not None:
                row.mode = mode
            if enabled is not None:
                row.enabled = enabled
            if daily_quota is not None:
                row.quota_per_day = daily_quota
            if cost_per_profile is not None:
                row.cost_per_profile = float(cost_per_profile)
            row.display_name = entry.display_name

            config = dict(row.config or {})
            if base_url is not None:
                config["base_url"] = base_url.strip()
            if partner_id is not None:
                config["partner_id"] = partner_id.strip()
            if region is not None:
                config["region"] = region.strip()
            if notes is not None:
                config["notes"] = notes.strip()[:500]
            if client_id is not None:
                config["client_id"] = client_id.strip()
            if api_version is not None:
                config["api_version"] = api_version.strip()
            if token_url is not None:
                config["token_url"] = token_url.strip()
            if search_path is not None:
                config["search_path"] = search_path.strip()
            for name, value in (
                ("client_secret", client_secret),
                ("refresh_token", refresh_token),
                ("access_token", access_token),
            ):
                if value and value.strip():
                    secret = value.strip()
                    config[f"{name}_enc"] = self._cipher.encrypt(secret)
                    config[f"{name}_last4"] = secret[-4:] if len(secret) >= 8 else ""
            if api_key and api_key.strip():
                secret = api_key.strip()
                config["api_key_enc"] = self._cipher.encrypt(secret)
                config["api_key_last4"] = secret[-4:] if len(secret) >= 8 else ""
            row.config = config
            row.health = (
                "ok"
                if (row.mode or "simulated") == "simulated"
                else ("configured" if self._configured(row) else "unconfigured")
            )
            session.flush()
            self._push_registry(row)
            audit.record(
                session,
                org_id=principal.org_id,
                action="connector.configured",
                entity_type="connector",
                entity_id=f"{principal.org_id}:{key}",
                actor_id=principal.user_id,
                before=before,
                after=self._snapshot(row),
                ip=ip,
            )
            return self._view(row)

    def set_enabled(
        self, principal: Principal, key: str, enabled: bool, *, ip: str | None = None
    ) -> dict[str, Any]:
        principal.require("flag:read") if enabled is False else principal.require("requisition:update")
        with self._db.session() as session:
            row = self._row(session, principal.org_id, key)
            before = row.enabled
            row.enabled = enabled
            row.health = (
                "ok"
                if enabled and (row.mode or "simulated") == "simulated"
                else ("configured" if enabled and self._configured(row) else "unconfigured")
            )
            session.flush()
            self._push_registry(row)
            audit.record(
                session, org_id=principal.org_id, action="connector.toggled", entity_type="connector",
                entity_id=f"{principal.org_id}:{key}", actor_id=principal.user_id,
                before={"enabled": before}, after={"enabled": enabled}, ip=ip,
            )
            return {"key": row.key, "enabled": row.enabled, "mode": row.mode}

    # ------------------------------------------------------------------ test
    def test(self, principal: Principal, key: str, *, ip: str | None = None) -> dict[str, Any]:
        principal.require("requisition:update")
        started = time.perf_counter()
        with self._db.session() as session:
            row = self._row(session, principal.org_id, key)
            checks: list[dict[str, str]] = []
            sample: list[dict[str, str]] = []
            profiles_found = 0
            error: str | None = None
            config_issue = False
            try:
                adapter = self._adapter_for(row, require_enabled=False)
            except ConfigurationError as exc:
                error = exc.message
                config_issue = True
                checks.append(
                    {"name": "configuration", "status": "fail", "detail": exc.message}
                )
                checks.append(
                    {
                        "name": "reachable",
                        "status": "fail",
                        "detail": "skipped: connector is not configured, no request was attempted",
                    }
                )
            else:
                health = adapter.health()
                reachable = bool(health.get("ok"))
                checks.append(
                    {
                        "name": "reachable",
                        "status": "pass" if reachable else "fail",
                        "detail": str(
                            health.get("reason")
                            or health.get("detail")
                            or f"{health.get('mode', row.mode)} adapter responded"
                        ),
                    }
                )
                if not reachable:
                    error = str(health.get("reason") or "health check failed")
                    checks.append(
                        {"name": "schema", "status": "fail", "detail": "skipped: endpoint unreachable"}
                    )
                else:
                    try:
                        result = adapter.search(self._probe_query(row))
                    except (StepError, ConfigurationError) as exc:
                        error = getattr(exc, "message", str(exc))
                        checks.append({"name": "schema", "status": "fail", "detail": error})
                    else:
                        profiles_found = len(result.profiles)
                        complete = [
                            profile
                            for profile in result.profiles
                            if profile.external_id and profile.full_name and profile.email
                        ]
                        if profiles_found and len(complete) == profiles_found:
                            schema_status, schema_detail = (
                                "pass",
                                f"{profiles_found} profiles carried name, email and external_id",
                            )
                        elif profiles_found:
                            schema_status, schema_detail = (
                                "warn",
                                f"{len(complete)}/{profiles_found} profiles had name, email and external_id",
                            )
                        else:
                            schema_status, schema_detail = "fail", "search returned no profiles"
                        checks.append(
                            {"name": "schema", "status": schema_status, "detail": schema_detail}
                        )
                        checks.append(
                            {
                                "name": "profiles",
                                "status": "pass" if profiles_found else "fail",
                                "detail": f"{profiles_found} profiles returned in {result.took_ms} ms",
                            }
                        )
                        sample = [
                            {
                                "name": profile.full_name,
                                "title": profile.current_title,
                                "location": profile.location,
                            }
                            for profile in result.profiles[:3]
                        ]
                        if not profiles_found:
                            error = "search returned no profiles"

            latency_ms = int((time.perf_counter() - started) * 1000)
            ok = error is None and all(check["status"] != "fail" for check in checks)
            row.last_test_at = utcnow()
            row.last_test_status = "passed" if ok else "failed"
            row.last_error = None if ok else error
            if config_issue:
                row.health = "unconfigured"
            else:
                row.health = "ok" if ok else "error"
            audit.record(
                session,
                org_id=principal.org_id,
                action="connector.tested",
                entity_type="connector",
                entity_id=f"{principal.org_id}:{key}",
                actor_id=principal.user_id,
                after={"ok": ok, "profiles_found": profiles_found, "status": row.last_test_status},
                ip=ip,
            )
            payload: dict[str, Any] = {
                "ok": ok,
                "latency_ms": latency_ms,
                "profiles_found": profiles_found,
                "checks": checks,
                "sample": sample,
            }
            if error and not ok:
                payload["error"] = error
            return payload

    def _probe_query(self, row: SourceConnector) -> SearchQuery:
        return SearchQuery(requisition_id=f"connector_test:{row.key}", limit=5)

    # ------------------------------------------------------------------ sync
    def sync(
        self,
        principal: Principal,
        key: str,
        *,
        requisition_id: str | None = None,
        ip: str | None = None,
    ) -> dict[str, Any]:
        principal.require("requisition:update")
        started = time.perf_counter()
        with self._db.session() as session:
            row = self._row(session, principal.org_id, key)
            limit = self._sync_limit(row)
            found = 0
            error: str | None = None
            config_issue = False
            truncated = False
            if limit <= 0:
                error = f"{key}: daily quota exhausted ({row.quota_per_day} profiles); resets tomorrow"
            else:
                try:
                    adapter = self._adapter_for(row)
                    query = self._sync_query(session, principal.org_id, row, requisition_id, limit)
                    result = adapter.search(query)
                except NotFound:
                    raise
                except ConfigurationError as exc:
                    error, config_issue = exc.message, True
                except StepError as exc:
                    error = exc.message
                    if exc.retryable:
                        error = f"{error} (transient; safe to retry)"
                else:
                    found = len(result.profiles)
                    truncated = result.truncated
                    row.used_today = (row.used_today or 0) + found
                    row.last_sync_at = utcnow()

            took_ms = int((time.perf_counter() - started) * 1000)
            if error:
                row.last_error = error
                row.health = "unconfigured" if config_issue else "error"
                message = error
            else:
                row.last_error = None
                row.health = "ok"
                target = f" for requisition {requisition_id}" if requisition_id else ""
                message = (
                    f"Pulled {found} profiles{target} from {row.display_name} "
                    f"({row.mode} mode) in {took_ms} ms"
                )
                if truncated:
                    message += "; results were truncated by the connector limit"
            audit.record(
                session,
                org_id=principal.org_id,
                action="connector.synced",
                entity_type="connector",
                entity_id=f"{principal.org_id}:{key}",
                actor_id=principal.user_id,
                after={"ok": error is None, "profiles_found": found, "requisition_id": requisition_id},
                ip=ip,
            )
            return {
                "ok": error is None,
                "profiles_found": found,
                "took_ms": took_ms,
                "message": message,
            }

    def _sync_limit(self, row: SourceConnector) -> int:
        limit = max(1, min(self._settings.sourcing.max_per_connector, 25))
        if row.quota_per_day:
            remaining = row.quota_per_day - (row.used_today or 0)
            limit = min(limit, remaining)
        return limit

    def _sync_query(
        self,
        session: Session,
        org_id: str,
        row: SourceConnector,
        requisition_id: str | None,
        limit: int,
    ) -> SearchQuery:
        if not requisition_id:
            return SearchQuery(requisition_id=f"connector_sync:{row.key}", limit=limit)
        requisition = session.get(Requisition, requisition_id)
        if requisition is None or requisition.org_id != org_id:
            raise NotFound(f"requisition {requisition_id} not found")
        criteria = requisition.criteria or {}
        must_have = [str(skill) for skill in (criteria.get("must_have") or [])][:8]
        if not must_have:
            must_have = [
                str(skill.get("name"))
                for skill in (requisition.skills or [])
                if isinstance(skill, dict) and skill.get("name")
            ][:8]
        return SearchQuery(
            requisition_id=requisition.id,
            titles=[requisition.title] if requisition.title else [],
            must_skills=must_have,
            nice_skills=[str(skill) for skill in (criteria.get("nice_to_have") or [])][:8],
            location=requisition.location or "",
            min_experience=requisition.min_experience or 0.0,
            max_experience=requisition.max_experience or 30.0,
            domains=[str(domain) for domain in (criteria.get("domains") or [])][:3],
            limit=limit,
        )

