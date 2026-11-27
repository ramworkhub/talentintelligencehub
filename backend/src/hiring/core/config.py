"""Application settings: defaults -> config/app.yaml -> APP__* env -> .env.

Every knob is declared here; nothing reads os.environ directly outside this module.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict, YamlConfigSettingsSource


def _find_repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "config" / "app.yaml").exists():
            return parent
    return here.parents[4]


ROOT_DIR = _find_repo_root()
CONFIG_DIR = Path(__import__("os").environ.get("APP_CONFIG_DIR", ROOT_DIR / "config"))


class AppInfo(BaseModel):
    name: str = "Hiring Agents"
    env: Literal["dev", "test", "staging", "prod"] = "dev"
    debug: bool = False
    api_prefix: str = "/api/v1"
    base_url: str = "http://localhost:8010"
    cors_origins: list[str] = Field(default_factory=list)


class DatabaseSettings(BaseModel):
    url: str = "sqlite:///./var/hiring.db"
    echo: bool = False
    pool_size: int = 5

    def resolved_url(self) -> str:
        if self.url.startswith("sqlite:///./"):
            rel = self.url.removeprefix("sqlite:///./")
            path = (ROOT_DIR / rel).resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{path.as_posix()}"
        return self.url

    @property
    def is_sqlite(self) -> bool:
        return self.resolved_url().startswith("sqlite")


class SecuritySettings(BaseModel):
    jwt_secret: str = "dev-only-change-me-please-32-bytes-min"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 480
    field_key: str = "dev-field-key-change-me-32-bytes-min"
    allowed_origins: list[str] = Field(default_factory=list)

    @field_validator("jwt_secret", "field_key")
    @classmethod
    def _min_len(cls, v: str) -> str:
        if len(v) < 24:
            raise ValueError("secret must be at least 24 characters")
        return v


class TenancySettings(BaseModel):
    mode: Literal["shared", "schema"] = "shared"
    default_org_slug: str = "acme"


class SimulationSettings(BaseModel):
    enabled: bool = True
    seed: int = 42
    latency_ms: tuple[int, int] = (20, 120)
    failure_rate: float = 0.0
    clock_mode: Literal["real", "frozen", "accelerated"] = "real"
    frozen_at: str | None = None
    speed: float = 1.0


class ConnectorSettings(BaseModel):
    display_name: str
    mode: Literal["simulated", "live"] = "simulated"
    enabled: bool = True
    cost_per_profile: float = 0.0
    quota_per_day: int = 500


class SourcingSettings(BaseModel):
    default_limit: int = 40
    max_per_connector: int = 30
    dedupe_threshold: float = 0.92
    connectors: dict[str, ConnectorSettings] = Field(default_factory=dict)


class ChannelSettings(BaseModel):
    mode: Literal["simulated", "smtp", "twilio"] = "simulated"
    from_address: str | None = None
    daily_cap: int = 200


class MessagingSettings(BaseModel):
    email: ChannelSettings = ChannelSettings()
    whatsapp: ChannelSettings = ChannelSettings()


class LLMSettings(BaseModel):
    mode: Literal["fake", "openai"] = "fake"
    model: str = "gpt-4.1-mini"
    temperature: float = 0.2
    max_tokens: int = 1200
    budget_usd_per_run: float = 0.75
    budget_tokens_per_run: int = 60_000
    cache: bool = True


class SchedulerSettings(BaseModel):
    enabled: bool = True
    threads: int = 2
    tick_seconds: float = 2.0
    batch_size: int = 10
    lock_seconds: int = 60
    max_attempts: int = 3
    backoff_base_seconds: float = 2.0


class MatchingWeights(BaseModel):
    must_have_skills: float = 0.35
    relevant_experience: float = 0.20
    domain: float = 0.15
    responsibilities: float = 0.15
    location: float = 0.10
    notice_period: float = 0.05


class MatchingSettings(BaseModel):
    weights: MatchingWeights = MatchingWeights()
    min_score_to_recommend: int = 55
    max_shortlist: int = 12


class PrivacySettings(BaseModel):
    candidate_retention_days: int = 365
    require_consent_for_outreach: bool = True


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APP__",
        env_nested_delimiter="__",
        env_file=str(ROOT_DIR / ".env"),
        extra="ignore",
    )

    app: AppInfo = AppInfo()
    database: DatabaseSettings = DatabaseSettings()
    security: SecuritySettings = SecuritySettings()
    tenancy: TenancySettings = TenancySettings()
    simulation: SimulationSettings = SimulationSettings()
    sourcing: SourcingSettings = SourcingSettings()
    messaging: MessagingSettings = MessagingSettings()
    llm: LLMSettings = LLMSettings()
    scheduler: SchedulerSettings = SchedulerSettings()
    matching: MatchingSettings = MatchingSettings()
    privacy: PrivacySettings = PrivacySettings()

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        return (
            init_settings,
            env_settings,
            YamlConfigSettingsSource(settings_cls, yaml_file=CONFIG_DIR / "app.yaml"),
            dotenv_settings,
            file_secret_settings,
        )


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings_cache() -> None:
    """Tests only."""
    global _settings
    _settings = None
