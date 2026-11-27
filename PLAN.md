# Agentic Talent Acquisition Platform — Development Plan

Status: **Phase 1 in progress** · Owner: Product/TA domain · Build: `F:\workspace01\hiring_agents`

---

## 1. Objective

One platform where a hiring requirement entered by a recruiter triggers a governed, multi-agent
workflow that sources, parses, matches, screens, communicates, schedules, and closes a hire — with
humans approving every decision that carries legal, financial, or reputational risk.

Success is not "AI screens resumes". Success is:

| Outcome | Measure | Target (pilot) |
|---|---|---|
| Recruiter productivity | requisitions per recruiter per month | +40% vs baseline |
| Time to shortlist | requisition approved → recruiter-approved shortlist | −50% |
| Match precision | recruiter-approved / AI-recommended profiles | ≥ 0.80 |
| Automation coverage | steps executed without human touch | ≥ 60% |
| Run reliability | workflow steps succeeding without manual retry | ≥ 99% |
| Candidate experience | first response < 24h | 95% of contacted |

Baseline must be captured **before** the pilot; the platform instruments every stage so the
comparison is measured, not asserted.

## 2. Scope of this repository

Phase 1 delivers a running, end-to-end product against **simulated** job boards and messaging
channels — no external accounts required. Every integration sits behind a port (interface) with:

- a `Simulated*` adapter used by default in `dev`/`test`,
- a contract test suite both adapters must satisfy,
- a `Live*` adapter that is configuration-gated and fails closed when unconfigured.

Switching a real portal on is a config change (`SOURCING__NAUKRI__MODE=live`) plus credentials —
never a code change in the domain layer.

### In scope (Phase 1)

1. Multi-tenant data model: organizations, users, requisitions, candidates, applications,
   interviews, offers, approvals, audit.
2. Durable orchestration engine: versioned workflow definitions, append-only event log,
   idempotent steps, retries with backoff, approval gates, budget governance, replay.
3. Agents: Requirement Intake, JD Intelligence, Sourcing, Resume Parsing, Matching, Screening,
   Candidate Engagement, Interview Scheduling, Offer, Analytics — each with typed contracts.
4. Sourcing adapters (simulated): internal ATS, Naukri, LinkedIn, Indeed, referral, campus.
5. HITL: approval inbox, decision authority matrix enforced in code, SLA + escalation.
6. Web app: dashboard, requisitions, pipeline, candidate profile with match evidence, HITL inbox,
   sourcing hub, workflow monitor, analytics, admin (flags, users, connectors).
7. Simulation harness: deterministic clock, seeded candidate corpus, fault injection, one-command
   end-to-end run.

### Out of scope (Phase 1) — explicitly deferred

- Live portal credentials and partner onboarding (contract-level work, not engineering).
- Real email/WhatsApp delivery (ports exist; SMTP/Twilio adapters land in Phase 2).
- PDF/OCR resume extraction at production quality (port + text extractor shipped; OCR Phase 2).
- Payroll/HRMS write-back, background verification vendor integration.
- Voice AI screening.

## 3. Architecture in one page

```
React SPA ──HTTPS──> FastAPI (api/) ──> services/ ──> repositories/ ──> PostgreSQL | SQLite
                          │                  │
                          │                  └──> orchestration/ (durable engine)
                          │                            │
                          └── auth/tenancy/RBAC        ├──> agents/ (typed contracts)
                                                       ├──> integrations/ (ports + adapters)
                                                       └──> events + audit (append-only)
```

Layering rule: `api → services → domain/repositories`. Agents and adapters are inner-ring
collaborators reached only through the orchestrator or a service. No route imports an adapter.

Twelve-factor: all configuration from env + `config/*.yaml`; no secrets in code; one process type
serves API + scheduler thread (split into worker deployment in Phase 2 without code change).

Full detail: `docs/architecture.md`. Orchestration contract: `docs/orchestration.md`.
Decisions and rejected alternatives: `docs/decisions/`.

## 4. Non-negotiable engineering standards

| Concern | Rule |
|---|---|
| Types | Pydantic v2 models at every boundary; `mypy --strict` in CI |
| Config | `pydantic-settings`, layered: defaults → `config/app.yaml` → env → `.env` (dev only) |
| Feature flags | Every incomplete or risky capability behind a named flag, default **off** |
| Fail closed | Missing credentials, unknown agent, unknown flag, or failed policy ⇒ deny, log, alert |
| Idempotency | Every step keyed `(run_id, node, attempt)`; retries never duplicate side effects |
| Money/LLM cost | Metered per step; per-run and per-tenant budgets; hard stop + alert |
| PII | Encrypted at rest (field-level for contact data), access-scoped, retention job, audit on read of full profile |
| Audit | Append-only `audit_logs`; actor, action, entity, before/after hash, trace id |
| Tests | Unit (pure logic), contract (adapter), integration (DB + engine), e2e (HTTP). No network in tests |
| Observability | Structured JSON logs, trace id per request/run, `/healthz` `/readyz` `/metrics` |
| Migrations | Alembic, forward-only, reviewed; no runtime `create_all` outside `dev` |
| Errors | Typed domain errors → RFC 9457 problem+json; never leak stack traces |

## 5. Phases and acceptance criteria

### Phase 0 — Foundation (week 1) ✅ this drop
- Repo, layering, config, flags, logging, clock, IDs, error model.
- DB schema v1 + Alembic baseline + seed.
- Auth (JWT, scrypt), RBAC, tenant isolation.
- **Accept:** `pytest` green; `GET /healthz` OK; seed produces 3 tenants, 8 users, 40 candidates.

### Phase 1 — Orchestration spine (weeks 1–2) ✅ this drop
- Engine: definitions, state machine, event log, idempotency, retry/backoff, gates, budgets.
- Requisition pipeline v1 + candidate pipeline v1.
- **Accept:** kill the process mid-run, restart, run completes with no duplicated side effects.
  Approval gate blocks execution until decided; rejection routes to the defined edge.

### Phase 1.5 — Product surface (week 2) ✅ this drop
- 16 routes: dashboard, requisitions, requisition workspace, candidates, candidate profile,
  HITL inbox, interviews, offers, conversations, run explorer, run detail, workflow map,
  simulation console, analytics, administration, login.
- Global command palette, notification bell, collapsible rail, light/dark themes, responsive shell.
- Delivery endpoints for interviews, offers, communications, active conversations, global search,
  manual stage changes and user administration.
- **Accept:** every route renders against live API data with loading, empty, error and permission
  states; RBAC hides what a role cannot do; `docs/ux.md` walked end to end.

### Phase 2.5 — Job-board integration surface (week 3) ✅ this drop
- Catalog, credential wizard (encrypted at rest), connection probe with sample profiles, activation,
  manual sync, quota/cost controls, fail-closed live adapters.
- **Accept:** simulated test + sync work from the UI; live without credentials returns a configuration
  error and never scrapes; raw keys never leave the API.

### Phase 2 — Sourcing + matching (weeks 2–4) ✅ this drop (simulated)
- Simulated Naukri/LinkedIn/Indeed/Internal adapters + corpus + latency/fault injection.
- Parsing, dedupe, hybrid matching with per-criterion evidence.
- **Accept:** one requirement → ≥ 20 sourced → deduped → ranked with evidence → shortlist gate.
  Precision on the seeded labelled set ≥ 0.85.

### Phase 3 — Engagement + interviews (weeks 4–6) ✅ this drop (simulated delivery)
- Outreach templates, response classification, follow-up cadence, opt-out enforcement.
- Calendar slot search against simulated interviewer calendars; reminders; scorecards.
- **Accept:** interested candidate books a slot without human input; opt-out blocks all sends.

### Phase 4 — Offers + preboarding (weeks 6–7) ✅ this drop (offer → release → preboard → hired)
- Compensation approval chain, offer letter generation, acceptance tracking, joining confirmation.
- **Accept:** offer requires two approvals; decline reasons captured; joining vs accepted reported.

### Phase 5 — Enterprise readiness (weeks 8–10)
- Postgres + pgvector, Redis cache, worker split, K8s manifests, OTel, DPDP data-subject workflows
  (access/erasure), bias monitoring, SOC2-style audit export.
- Alembic migration chain (schema currently created by `hiring init-db` in dev/test only).

## 6. Risk register

| Risk | Impact | Mitigation |
|---|---|---|
| Portal ToS forbids automated extraction | Sourcing MVP blocked | Ports + simulated-first; live = partner/API or recruiter-assisted capture only |
| LLM cost per requisition exceeds value | Unit economics fail | Metering, small-model routing, caching, per-run budgets |
| Match scores read as hiring prediction | Legal/ethical exposure | Evidence-only framing, no protected attributes, human decision mandatory |
| Agent hallucinated action (e.g. "sent offer") | Real-world harm | Side effects only via tools with policy checks + read-back verification |
| Prompt injection via resume text | Data exfiltration | Resume content treated as untrusted; no tool grants from document text |
| DPDP non-compliance | Penalty | Consent records, purpose limitation, retention, erasure, audit |

## 7. Definition of done (per feature)

Typed contract + flag + test(s) + audit event + metric + docs entry + seeded demo path.
A feature without a flag or an audit event is not done.

## 8. Immediate next actions

1. Review `docs/orchestration.md` — the engine contract is the foundation; changes cost most later.
2. Confirm the seeded demo scenario mirrors a real recruitment motion (Java/BFSI/Hyderabad).
3. Decide Phase 2 live-integration order (which portal partner conversation starts first).
