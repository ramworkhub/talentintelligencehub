from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from hiring.core.ids import new_id

JSONType = JSON().with_variant(JSONB(), "postgresql")

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC on both SQLite (naive storage) and Postgres (timestamptz)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _id(prefix: str) -> Mapped[str]:
    return mapped_column(String(40), primary_key=True, default=lambda: new_id(prefix))


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow
    )


# --------------------------------------------------------------------------- identity


class Organization(Base, TimestampMixin):
    __tablename__ = "organizations"

    id: Mapped[str] = _id("org")
    name: Mapped[str] = mapped_column(String(160))
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    plan: Mapped[str] = mapped_column(String(30), default="internal")
    settings: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("org_id", "email", name="uq_users_org_email"),)

    id: Mapped[str] = _id("usr")
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(160))
    designation: Mapped[str] = mapped_column(String(120), default="")
    roles: Mapped[list[str]] = mapped_column(JSONType, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class TenantFlag(Base):
    __tablename__ = "tenant_flags"
    __table_args__ = (PrimaryKeyConstraint("org_id", "key"),)

    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    key: Mapped[str] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_by: Mapped[str | None] = mapped_column(String(40), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow
    )


# --------------------------------------------------------------------------- requisitions


class Requisition(Base, TimestampMixin):
    __tablename__ = "requisitions"
    __table_args__ = (Index("ix_req_org_status", "org_id", "status"),)

    id: Mapped[str] = _id("req")
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    client: Mapped[str] = mapped_column(String(120), default="")
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    location: Mapped[str] = mapped_column(String(120), default="")
    work_mode: Mapped[str] = mapped_column(String(20), default="hybrid")
    employment_type: Mapped[str] = mapped_column(String(30), default="full_time")
    min_experience: Mapped[float] = mapped_column(Float, default=0)
    max_experience: Mapped[float] = mapped_column(Float, default=0)
    positions: Mapped[int] = mapped_column(Integer, default=1)
    notice_preference: Mapped[int] = mapped_column(Integer, default=60)
    salary_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    priority: Mapped[str] = mapped_column(String(20), default="normal")
    target_date: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    hiring_manager_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    recruiter_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="draft", index=True)
    parsed: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    jd: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    criteria: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    skills: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    run_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    launched_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class Candidate(Base, TimestampMixin):
    __tablename__ = "candidates"
    __table_args__ = (
        Index("ix_cand_org_email", "org_id", "email_hash"),
        Index("ix_cand_org_status", "org_id", "status"),
    )

    id: Mapped[str] = _id("cand")
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(160))
    email_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    phone_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    location: Mapped[str] = mapped_column(String(120), default="")
    current_title: Mapped[str] = mapped_column(String(160), default="")
    current_employer: Mapped[str] = mapped_column(String(160), default="")
    total_experience: Mapped[float] = mapped_column(Float, default=0)
    relevant_experience: Mapped[float] = mapped_column(Float, default=0)
    notice_days: Mapped[int] = mapped_column(Integer, default=30)
    current_ctc: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expected_ctc: Mapped[int | None] = mapped_column(Integer, nullable=True)
    skills: Mapped[list[str]] = mapped_column(JSONType, default=list)
    domains: Mapped[list[str]] = mapped_column(JSONType, default=list)
    education: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    profile: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    consent: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="active")
    canonical_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(40), nullable=True)


class Resume(Base, TimestampMixin):
    __tablename__ = "resumes"

    id: Mapped[str] = _id("res")
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255), default="")
    mime: Mapped[str] = mapped_column(String(100), default="text/plain")
    storage_key: Mapped[str] = mapped_column(String(255), default="")
    checksum: Mapped[str] = mapped_column(String(64), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    parsed: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


class CandidateSource(Base, TimestampMixin):
    __tablename__ = "candidate_sources"
    __table_args__ = (UniqueConstraint("candidate_id", "channel", "external_id"),)

    id: Mapped[str] = _id("src")
    org_id: Mapped[str] = mapped_column(String(40), index=True)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.id"), index=True)
    channel: Mapped[str] = mapped_column(String(30))
    external_id: Mapped[str] = mapped_column(String(120), default="")
    retrieved_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    provenance: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    cost: Mapped[float] = mapped_column(Float, default=0.0)


class Application(Base, TimestampMixin):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("requisition_id", "candidate_id", name="uq_app_req_cand"),
        Index("ix_app_req_stage", "requisition_id", "stage"),
    )

    id: Mapped[str] = _id("app")
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    requisition_id: Mapped[str] = mapped_column(ForeignKey("requisitions.id"), index=True)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.id"), index=True)
    stage: Mapped[str] = mapped_column(String(30), default="sourced", index=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    match_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    match: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    parse: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    outcome: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    screening: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    shortlisted: Mapped[bool] = mapped_column(Boolean, default=False)
    owner_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    stage_changed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Communication(Base, TimestampMixin):
    __tablename__ = "communications"
    __table_args__ = (Index("ix_comm_app", "application_id", "created_at"),)

    id: Mapped[str] = _id("com")
    org_id: Mapped[str] = mapped_column(String(40), index=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    candidate_id: Mapped[str] = mapped_column(String(40), index=True)
    channel: Mapped[str] = mapped_column(String(20), default="email")
    direction: Mapped[str] = mapped_column(String(10), default="outbound")
    subject: Mapped[str] = mapped_column(String(255), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="draft")
    intent: Mapped[str | None] = mapped_column(String(30), nullable=True)
    provider_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True, unique=True)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


class Interview(Base, TimestampMixin):
    __tablename__ = "interviews"

    id: Mapped[str] = _id("int")
    org_id: Mapped[str] = mapped_column(String(40), index=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    round_no: Mapped[int] = mapped_column(Integer, default=1)
    mode: Mapped[str] = mapped_column(String(20), default="video")
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime)
    interviewer_ids: Mapped[list[str]] = mapped_column(JSONType, default=list)
    meeting_link: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(20), default="proposed")
    feedback: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    scorecard: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


class Offer(Base, TimestampMixin):
    __tablename__ = "offers"

    id: Mapped[str] = _id("off")
    org_id: Mapped[str] = mapped_column(String(40), index=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    ctc: Mapped[int] = mapped_column(Integer, default=0)
    breakup: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    letter: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(25), default="draft")
    document_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    decline_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


# --------------------------------------------------------------------------- governance


class Approval(Base, TimestampMixin):
    __tablename__ = "approvals"
    __table_args__ = (Index("ix_appr_org_status", "org_id", "status", "due_at"),)

    id: Mapped[str] = _id("apr")
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    run_id: Mapped[str | None] = mapped_column(String(40), index=True, nullable=True)
    step_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(String(255), default="")
    required_role: Mapped[str] = mapped_column(String(40), default="recruiter")
    assignee_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    payload_hash: Mapped[str] = mapped_column(String(64), default="")
    entity_type: Mapped[str] = mapped_column(String(40), default="")
    entity_id: Mapped[str] = mapped_column(String(40), default="")
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    escalated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(40), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_org_time", "org_id", "created_at"),)

    id: Mapped[str] = _id("aud")
    org_id: Mapped[str] = mapped_column(String(40), index=True)
    actor_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    actor_type: Mapped[str] = mapped_column(String(20), default="user")
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str] = mapped_column(String(40), default="")
    entity_id: Mapped[str] = mapped_column(String(40), default="")
    before_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    after_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class SourceConnector(Base, TimestampMixin):
    __tablename__ = "source_connectors"
    __table_args__ = (PrimaryKeyConstraint("org_id", "key"),)

    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    key: Mapped[str] = mapped_column(String(30))
    display_name: Mapped[str] = mapped_column(String(80))
    mode: Mapped[str] = mapped_column(String(20), default="simulated")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    quota_per_day: Mapped[int] = mapped_column(Integer, default=500)
    used_today: Mapped[int] = mapped_column(Integer, default=0)
    cost_per_profile: Mapped[float] = mapped_column(Float, default=0.0)
    last_sync_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    health: Mapped[str] = mapped_column(String(20), default="ok")
    meta: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    # Connection settings entered from the UI. Secrets live in config["api_key_enc"]
    # (FieldCipher) and are never serialised back to a client.
    config: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    last_test_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_test_status: Mapped[str] = mapped_column(String(20), default="untested")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


# --------------------------------------------------------------------------- orchestration


class WorkflowRun(Base, TimestampMixin):
    __tablename__ = "workflow_runs"
    __table_args__ = (
        Index("ix_run_due", "status", "next_run_at"),
        Index("ix_run_subject", "subject_type", "subject_id"),
    )

    id: Mapped[str] = _id("run")
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    definition_key: Mapped[str] = mapped_column(String(60))
    definition_version: Mapped[int] = mapped_column(Integer, default=1)
    subject_type: Mapped[str] = mapped_column(String(40))
    subject_id: Mapped[str] = mapped_column(String(40))
    parent_run_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(25), default="created", index=True)
    current_node: Mapped[str | None] = mapped_column(String(60), nullable=True)
    context: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    budget: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    usage: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_run_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    lock_owner: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lock_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    awaiting_approval_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    waiting_for: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class WorkflowStep(Base):
    __tablename__ = "workflow_steps"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_step_idem"),
        Index("ix_step_run", "run_id", "seq"),
    )

    id: Mapped[str] = _id("stp")
    org_id: Mapped[str] = mapped_column(String(40), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("workflow_runs.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    node: Mapped[str] = mapped_column(String(60))
    node_type: Mapped[str] = mapped_column(String(20), default="agent")
    agent: Mapped[str | None] = mapped_column(String(60), nullable=True)
    epoch: Mapped[int] = mapped_column(Integer, default=1)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    idempotency_key: Mapped[str] = mapped_column(String(120))
    input: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    output: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class WorkflowEvent(Base):
    __tablename__ = "workflow_events"
    __table_args__ = (
        UniqueConstraint("run_id", "seq", name="uq_event_seq"),
        Index("ix_event_run", "run_id", "seq"),
    )

    id: Mapped[str] = _id("evt")
    org_id: Mapped[str] = mapped_column(String(40), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("workflow_runs.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    type: Mapped[str] = mapped_column(String(40), index=True)
    node: Mapped[str | None] = mapped_column(String(60), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    actor: Mapped[str] = mapped_column(String(60), default="engine")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ToolInvocation(Base):
    __tablename__ = "tool_invocations"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_tool_idem"),)

    id: Mapped[str] = _id("tool")
    org_id: Mapped[str] = mapped_column(String(40), index=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    step_id: Mapped[str] = mapped_column(String(40), index=True)
    tool: Mapped[str] = mapped_column(String(60))
    agent: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok | denied | unverified | failed
    idempotency_key: Mapped[str] = mapped_column(String(120), default="")
    request: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    response: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

class TalentPoolEntry(Base, TimestampMixin):
    """A manually sourced row (CSV paste/upload). Consumed by the `manual` source adapter."""

    __tablename__ = "talent_pool_entries"
    __table_args__ = (Index("ix_pool_org_email", "org_id", "email_hash"),)

    id: Mapped[str] = _id("pool")
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(160))
    email_enc: Mapped[str] = mapped_column(Text)
    email_hash: Mapped[str] = mapped_column(String(64), index=True)
    phone_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    location: Mapped[str] = mapped_column(String(120), default="")
    current_title: Mapped[str] = mapped_column(String(160), default="")
    current_employer: Mapped[str] = mapped_column(String(160), default="")
    total_experience: Mapped[float] = mapped_column(Float, default=0)
    notice_days: Mapped[int] = mapped_column(Integer, default=30)
    skills: Mapped[list[str]] = mapped_column(JSONType, default=list)
    domains: Mapped[list[str]] = mapped_column(JSONType, default=list)
    resume_text: Mapped[str] = mapped_column(Text, default="")
    source_label: Mapped[str] = mapped_column(String(80), default="csv_upload")
    created_by: Mapped[str | None] = mapped_column(String(40), nullable=True)
