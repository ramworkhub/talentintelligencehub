from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from hiring.container import Container, build_container  # noqa: E402
from hiring.core.config import Settings, reset_settings_cache  # noqa: E402
from hiring.core.flags import reset_flags_cache  # noqa: E402
from hiring.core.security import Principal  # noqa: E402
from hiring.db import Database, set_database  # noqa: E402
from hiring.seed import DEMO_PASSWORD, seed  # noqa: E402


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    reset_settings_cache()
    reset_flags_cache()
    return Settings(
        app={"env": "test", "name": "TalentOrigin"},
        database={"url": f"sqlite:///{(tmp_path / 'test.db').as_posix()}", "echo": False},
        simulation={"enabled": True, "seed": 7, "latency_ms": (0, 0), "failure_rate": 0.0},
        scheduler={"enabled": False, "threads": 1, "tick_seconds": 0.01, "batch_size": 20,
                   "lock_seconds": 30, "max_attempts": 3, "backoff_base_seconds": 0.01},
        llm={"mode": "fake"},
        sourcing={
            "default_limit": 40,
            "connectors": {
                **{
                    key: {"display_name": key.title(), "mode": "simulated", "enabled": True, "quota_per_day": 1000}
                    for key in ("internal", "naukri", "linkedin", "indeed", "referrals")
                },
                "hn": {"display_name": "HN", "mode": "live", "enabled": False},
                "manual": {"display_name": "Manual", "mode": "simulated", "enabled": False},
            },
        },
    )


@pytest.fixture()
def db(settings: Settings) -> Database:
    database = Database(settings.database.resolved_url(), echo=False)
    database.create_all()
    set_database(database)
    seed(database, settings)
    return database


@pytest.fixture()
def container(db: Database, settings: Settings) -> Container:
    return build_container(settings=settings, db=db)


def principal(role: str = "recruiter", org_id: str = "org_acme") -> Principal:
    users = {
        "recruiter": ("usr_recruiter", ("recruiter",), "Priya Nair"),
        "hiring_manager": ("usr_manager", ("hiring_manager",), "Rahul Desai"),
        "ta_lead": ("usr_lead", ("ta_lead",), "Vikram Rao"),
        "platform_admin": ("usr_admin", ("platform_admin", "ta_lead"), "Asha Menon"),
        "auditor": ("usr_auditor", ("auditor",), "Meera Joshi"),
    }
    user_id, roles, name = users[role]
    return Principal(user_id=user_id, org_id=org_id, email=f"{role}@acme.example", roles=roles, name=name)


@pytest.fixture()
def recruiter() -> Principal:
    return principal("recruiter")


@pytest.fixture()
def manager() -> Principal:
    return principal("hiring_manager")


@pytest.fixture()
def lead() -> Principal:
    return principal("ta_lead")


@pytest.fixture()
def admin() -> Principal:
    return principal("platform_admin")


@pytest.fixture(scope="session", autouse=True)
def _isolate_env() -> None:
    os.environ.setdefault("APP__APP__ENV", "test")
