# Architecture Decision Records

Format: Context → Decision → Consequences. Rejected options are recorded because they will be
proposed again.

## ADR-0001 — Durable explicit state machine, not an LLM-driven loop
**Context.** Agent frameworks let a model choose the next step. Recruitment has legal gates, SLAs
and irreversible external effects; a probabilistic planner cannot be the source of truth for those.
**Decision.** Workflow topology is declarative YAML; an LLM may *propose* transitions only inside a
`router` node with an allow-list. State lives in Postgres rows, not in agent memory.
**Consequences.** Runs are resumable, auditable, replayable; adding a stage is a config change.
Less "emergent" behaviour — deliberately.
**Rejected.** LangGraph agent-loop as the source of truth (hard to guarantee gates), Temporal-only
(heavy ops, workflow-in-code not inspectable by TA leads).

## ADR-0002 — Ports and adapters with simulated-first integrations
**Context.** No portal credentials during build; ToS may forbid scraping; partner APIs are gated.
**Decision.** `SourceAdapter`, `MessagingPort`, `CalendarPort`, `LLMProvider` are protocols. Simulated
adapters are the default; live adapters are config-gated and fail closed. One contract test suite
covers both.
**Consequences.** The product is demoable and testable on day one; going live is config + credentials.
**Rejected.** Building against real Naukri/LinkedIn APIs first (blocks all progress on contracts).

## ADR-0003 — SQLAlchemy sync + SQLite dev, Postgres prod
**Context.** Dev machine has no Postgres/Docker; prod needs JSONB, pgvector, SKIP LOCKED.
**Decision.** Dialect-aware models (`JSON().with_variant(JSONB, "postgresql")`), repository API that
works on both, chatty-but-correct sync sessions, WAL mode on SQLite.
**Consequences.** Zero-setup dev; one code path; pgvector adapter behind `VectorIndex` port.
**Rejected.** Requiring Docker for dev (blocks contributors), async SQLAlchemy (adds complexity with
no measured need at this scale).

## ADR-0004 — Engine persists; agents are pure and side-effect-free
**Context.** Agents that write to the DB or call APIs directly cannot be retried or replayed safely.
**Decision.** Agents take typed input and return typed output or an intent; the engine persists and
executes side effects through policy-checked tools with idempotency keys and read-back verification.
**Consequences.** Deterministic replay, safe retries, testable agents (no mocks of the DB).
**Rejected.** "Agent owns its own tool loop" (duplicate effects on retry, no audit trail).

## ADR-0005 — Human authority encoded as data, not UI convention
**Context.** "Human in the loop" usually degrades into a checkbox after launch.
**Decision.** `config/agents.yaml` declares per-agent autonomy limits; `decisions.yaml` matrix is
enforced by `PolicyEngine` at the tool boundary. Gates are rows with role, SLA, escalation, and a
payload hash that blocks stale approvals.
**Consequences.** Autonomy can be raised per tenant without code; audit proves who allowed what.
**Rejected.** Hard-coded `if role == recruiter` checks scattered across routes.

## ADR-0006 — No protected attributes in matching, ever
**Context.** Scoring models can encode bias; recruitment is a high-risk AI domain.
**Decision.** Candidate and requisition schemas have no fields for age, gender, religion, caste,
marital status, photo, or nationality. Matching input is a typed allow-list; unknown keys are
dropped and logged. Scores are framed as *evidence coverage*, never hire probability.
**Consequences.** Some "nice to have" filters are impossible by design; defensible under DPDP and
EU AI Act expectations.
**Rejected.** Storing demographics for "diversity analytics" (creates the discriminator).

## ADR-0007 — LLM optional at runtime, deterministic by default
**Context.** Cost, latency, and offline dev/testing.
**Decision.** `LLMProvider` with `FakeProvider` (fixture-keyed, deterministic) as dev default;
`OpenAIProvider` behind a flag. Every agent must produce a valid output without an LLM; the LLM
improves phrasing/classification only.
**Consequences.** Tests are free and stable; prod degradation is graceful.
**Rejected.** LLM-mandatory parsing/matching (untestable, expensive, fragile).

## ADR-0008 — Audit as append-only event log with hashes
**Context.** Hiring decisions are contestable; "the AI rejected me" needs an answer.
**Decision.** `audit_logs` and `workflow_events` are append-only with `before_hash`/`after_hash`,
actor, trace id. No updates/deletes; corrections are new events.
**Consequences.** Tamper-evident trail; storage grows (partition by month in Phase 5).
**Rejected.** Mutable `updated_by` columns.
