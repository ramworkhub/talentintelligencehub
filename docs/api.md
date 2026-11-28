# HTTP API (v1)

Base: `/api/v1`. Auth: `Authorization: Bearer <jwt>` from `POST /auth/login`.
Errors: RFC 9457 `application/problem+json` with `code`, `detail`, `trace_id`.

| Method | Path | Permission | Purpose |
|---|---|---|---|
| POST | `/auth/login` | — | email+password → JWT + permissions |
| GET | `/auth/me` | — | current principal |
| GET | `/meta` | auth | workflow definitions, agent policies, env |
| GET | `/requisitions` | requisition:read | list with stage counts |
| POST | `/requisitions` | requisition:create | create draft |
| GET | `/requisitions/{id}` | requisition:read | detail + run + applications + funnel + approvals |
| PATCH | `/requisitions/{id}` | requisition:update | edit draft |
| POST | `/requisitions/{id}/launch` | requisition:launch | start `requisition_pipeline` |
| POST | `/requisitions/{id}/close` | requisition:update | close + cancel run |
| GET | `/candidates` | candidate:read | applications across requisitions |
| GET | `/candidates/{id}` | candidate:profile_read | full profile (audited) |
| GET | `/applications/{id}` | candidate:read | application + conversation + interviews + offers |
| POST | `/applications/{id}/simulate-reply` | sim:run | inject candidate signal (dev only) |
| POST | `/applications/{id}/offer` | offer:approve / shortlist:decide | start `offer_pipeline` |
| GET | `/interviews` | interview:read | interviews grouped for the schedule view |
| GET | `/offers` | offer:read | offers with candidate, approval state, pipeline value |
| GET | `/communications` | candidate:read | message feed with direction/channel filters |
| GET | `/conversations` | candidate:read | runs waiting on a candidate reply |
| GET | `/search?q=` | auth | requisitions, candidates and runs for the palette |
| PATCH | `/applications/{id}/stage` | shortlist:decide | manual reject/withdraw/hire (audited, cancels runs) |
| GET | `/approvals?status=` | auth | HITL inbox |
| POST | `/approvals/{id}/decide` | role per kind | approve/reject, optional `selected[]` |
| GET | `/workflows/runs` | auth | run explorer |
| GET | `/workflows/runs/{id}` | auth | steps, events, children, context |
| POST | `/workflows/runs/{id}/retry` | sim:run | retry failed / budget-paused run |
| POST | `/workflows/runs/{id}/resume-budget` | sim:run | raise budget and resume |
| GET | `/analytics/summary` | auth | funnel, agent metrics, audit feed |
| GET | `/sourcing/catalog` | auth | vendor catalog: access model, required credential fields, docs |
| GET | `/sourcing/pool` | candidate:read | manual talent pool count and latest rows |
| POST | `/sourcing/pool/import` | requisition:update | import CSV rows (name, email, skills, domains, …) |
| GET | `/sourcing/connectors/{key}/readiness` | requisition:read | static go-live checklist, failures, next actions (no network) |
| GET | `/sourcing/connectors` | auth | connector state, config (masked), last test, spend |
| PUT | `/sourcing/connectors/{key}` | requisition:update | mode, credentials (encrypted), quota, cost, enabled |
| POST | `/sourcing/connectors/{key}/test` | requisition:update | side-effect-free probe: checks, latency, sample profiles |
| POST | `/sourcing/connectors/{key}/sync` | requisition:update | pull profiles with quota enforcement |
| POST | `/applications/{id}/feedback` | candidate:read | interview scorecard → resumes the lifecycle |
| PATCH | `/sourcing/connectors/{key}` | requisition:update | enable/disable |
| GET | `/admin/flags` | flag:read | flags + tenant overrides |
| PATCH | `/admin/flags/{key}` | platform_admin | per-tenant override |
| POST | `/admin/users` | platform_admin | create user, returns a one-time temporary password |
| PATCH | `/admin/users/{id}` | platform_admin | change roles / active flag |
| GET | `/admin/users` | flag:read | users & roles |
| GET | `/admin/audit` | audit:read | audit log |
| POST | `/sim/run` | sim:run | deterministic requirement→offer scenario |
| GET | `/healthz` `/readyz` `/metrics` | — | liveness, readiness, Prometheus text |

Notes:
- Cross-tenant access returns 404, never 403 (no existence leak).
- `POST /approvals/{id}/decide` rejects with 409 if the stored payload hash no longer matches — a
  stale approval cannot be waved through.
- Simulation endpoints are disabled when `APP__APP__ENV=prod`.
