# Architecture

## 1. Runtime topology

```
Browser (React SPA)
   │  Bearer JWT
   ▼
FastAPI  ── /api/v1 ──► services ──► repositories ──► SQLAlchemy 2.0 ──► SQLite(dev) | Postgres(prod)
   │                       │
   │                       ├──► orchestration engine ──► agents ──► integrations (ports)
   │                       │                                  └──► LLM provider
   └── /healthz /readyz /metrics
Scheduler threads (in-process, N=4) ──► same engine, durable claims from DB
```

One deployable in Phase 1 (API + scheduler threads). Phase 2 splits the scheduler into a worker
deployment; the engine already communicates only through the database, so the split is a compose
change, not a rewrite.

## 2. Layers and dependency rule

| Layer | Owns | May import |
|---|---|---|
| `api` | HTTP, auth, DTO mapping, problem+json | services, schemas |
| `services` | use cases, transactions, authorization decisions | domain, repositories, orchestration (as a client) |
| `domain` | entities, invariants, enums, value objects | stdlib, pydantic |
| `repositories` | persistence, query composition | domain |
| `orchestration` | engine, registry, policies, budgets | domain, agents (via registry), integrations (ports) |
| `agents` | reasoning steps with typed IO | domain, ports, prompts |
| `integrations` | ports + adapters (simulated/live) | domain, core |
| `core` | config, flags, clock, security, logging, errors, ids | — |

Nothing imports `api`. Agents never import repositories (no direct DB writes — they return intents;
the engine persists). This is what makes runs replayable and testable.

## 3. Data model (v1)

Identity & tenancy
- `organizations` (id, name, slug, plan, settings json)
- `users` (id, org_id, email, password_hash, full_name, roles json, is_active, last_login_at)
- `tenant_flags` (org_id, key, enabled) — per-tenant overrides of feature flags

Recruitment core
- `requisitions` (id, org_id, client, title, description, location, work_mode, min/max_experience,
  positions, priority, target_date, employment_type, notice_preference, salary_min/max,
  hiring_manager_id, recruiter_id, status, parsed json, jd_versions, created_by, timestamps)
- `requisition_skills` (requisition_id, skill, kind required|preferred, weight)
- `candidates` (id, org_id, full_name, email_hash/email_enc, phone_enc, location, current_title,
  current_employer, total_experience, relevant_experience, notice_days, current_ctc, expected_ctc,
  skills json, profile json, consent json, status, canonical_id, created_at)
- `resumes` (id, candidate_id, filename, mime, storage_key, text, parsed json, source, checksum)
- `candidate_sources` (candidate_id, channel, external_id, retrieved_at, payload_hash, provenance json)
- `applications` (id, org_id, requisition_id, candidate_id, stage, match_score, match json,
  status, rejection_reason, owner_id, timestamps, UNIQUE(requisition_id, candidate_id))
- `communications` (id, application_id, channel, direction, template, subject, body, status,
  intent, sent_at, provider_id, idempotency_key)
- `interviews` (id, application_id, round, mode, starts_at, ends_at, interviewer_ids json,
  meeting_link, status, feedback json, scorecard json)
- `offers` (id, application_id, ctc, breakup json, status, approvals json, document_key,
  released_at, decided_at, decline_reason)
- `onboarding` (application_id, status, docs json, joining_date, verified_at)

Governance
- `approvals` (id, org_id, run_id, step_id, kind, required_role, assignee_id, status, payload json,
  payload_hash, due_at, escalated_at, decided_by, decided_at, decision_note)
- `audit_logs` (id, org_id, actor_id, actor_type, action, entity_type, entity_id, before_hash,
  after_hash, meta json, ip, trace_id, created_at) — append only
- `agent_runs` view over `workflow_steps`

Orchestration (see `docs/orchestration.md`)
- `workflow_runs`, `workflow_steps`, `workflow_events`, `tool_invocations`

Indexing: `applications(requisition_id, stage)`, `candidates(org_id, email_hash)`,
`workflow_runs(status, next_run_at)`, `approvals(org_id, status, due_at)`, GIN/JSON indexes on
Postgres for `skills` and match JSON.

## 4. Multi-tenancy

Shared schema, `org_id` on every tenant-owned row, enforced by a repository-level query scope
(`TenantScope`) that every query must pass through; tests assert every table with `org_id` is
filtered. Cross-tenant access returns 404, not 403 (no existence leak). Admin console is
org-scoped; platform admin is a separate role flagged in config, not a superuser bypass.

Postgres production option: row-level security as defense in depth (`SET app.org_id`).

## 5. Security

- Passwords: `hashlib.scrypt` (n=2^14, r=8, p=1) with per-user salt, constant-time compare.
- Tokens: JWT HS256, 30 min access, 8 h refresh (Phase 2: rotating refresh + device binding).
- RBAC roles: `platform_admin`, `ta_lead`, `recruiter`, `hiring_manager`, `interviewer`, `auditor`.
  Permission matrix lives in `core/security.py` and is asserted by tests.
- Field encryption for email/phone via AES-GCM using `APP__FIELD_KEY` (Phase 2: KMS). Dev key
  derived from env; startup fails if production key is absent.
- Input: every request/response Pydantic-validated; resume text is untrusted content — it is never
  concatenated into a system prompt, only into a clearly delimited user-content block, and it can
  never grant a tool.
- Rate limits: per-token token bucket (Phase 2 Redis; in-process now).
- Audit: every state-changing service call emits `audit_logs`; reads of a full candidate profile
  emit `candidate.profile_viewed`.
- Migrations: dev/test use `hiring init-db`; the Postgres Alembic chain lands in Phase 5. Never run
  `create_all` against a shared database.

## 6. DPDP / privacy posture

Consent record per candidate (purpose, channel, timestamp, source, expiry). Retention policy per
org (`candidate_retention_days`, default 365) with a scheduled purge that hard-deletes resume blobs
and nulls contact fields, retaining anonymized funnel analytics. Data-subject request endpoints
(export/erase) are Phase 5 but the schema supports them now.

## 7. Configuration and flags

Resolution order (last wins): `config/app.yaml` → `APP__*` env → `.env` (dev only) → runtime
override (`tenant_flags`, admin API). Flags are typed booleans with owners and expiry dates; a flag
without an expiry fails CI lint after 90 days.

Naming: `FEATURE__<DOMAIN>__<CAPABILITY>` e.g. `FEATURE__SOURCING__NAUKRI`. Integration modes:
`SOURCING__NAUKRI__MODE=simulated|live`, `MESSAGING__EMAIL__MODE=simulated|smtp`.

## 8. Simulation strategy

`integration_mode=simulated` routes every outbound call to a `Sim*` adapter reading
`backend/fixtures/*.json`, with configurable latency, failure rate, and a seeded RNG so runs are
reproducible. `SimulatedClock` can jump forward to test SLAs, reminders, and escalation. The same
contract test file parametrizes `[sim, live]`; `live` is skipped unless credentials exist, so the
day a portal is connected the suite already covers it.

## 9. Deployment

Dev: `python -m hiring.cli serve` (uvicorn) + `npm run dev` (Vite, proxied `/api`).
Prod: container image, Postgres 16 + pgvector, S3 for blobs, K8s deployment `api` + `worker`,
HPA on queue depth, PDB, read-only `/healthz`. Migrations run as a pre-deploy job, never on boot.
