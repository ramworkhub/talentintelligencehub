from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from hiring.core.clock import Clock, build_clock
from hiring.core.config import Settings, get_settings
from hiring.core.flags import FlagService, get_flags
from hiring.db import Database, get_database
from hiring.integrations.factory import IntegrationRegistry
from hiring.orchestration.definitions import DefinitionRegistry
from hiring.orchestration.engine import Orchestrator
from hiring.orchestration.policies import PolicyEngine
from hiring.orchestration.scheduler import Scheduler


@dataclass
class Container:
    settings: Settings
    db: Database
    flags: FlagService
    policies: PolicyEngine
    definitions: DefinitionRegistry
    integrations: IntegrationRegistry
    clock: Clock
    orchestrator: Orchestrator
    scheduler: Scheduler


def build_container(
    *, settings: Settings | None = None, db: Database | None = None, start_scheduler: bool = False
) -> Container:
    settings = settings or get_settings()
    db = db or get_database()
    flags = get_flags()
    policies = PolicyEngine.load(flags)
    definitions = DefinitionRegistry()
    integrations = IntegrationRegistry(settings, flags)
    from hiring.services.talent_pool import TalentPoolService

    integrations.set_pool_loader(lambda query: TalentPoolService(db, settings).drafts_for(query))
    clock = build_clock(settings.simulation)
    orchestrator = Orchestrator(
        db=db,
        definitions=definitions,
        integrations=integrations,
        flags=flags,
        policies=policies,
        clock=clock,
        settings=settings,
    )
    scheduler = Scheduler(orchestrator, db, settings, clock)
    if start_scheduler:
        scheduler.start()
    return Container(
        settings=settings,
        db=db,
        flags=flags,
        policies=policies,
        definitions=definitions,
        integrations=integrations,
        clock=clock,
        orchestrator=orchestrator,
        scheduler=scheduler,
    )


@lru_cache
def get_container() -> Container:
    return build_container()
