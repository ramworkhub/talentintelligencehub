# Work packages — next build wave

Status: **delivered** — WP-A/B/C by parallel agents, WP-D/E by lead. Verified by `pytest` (49) and
`npm run build`; screenshots in `docs/screenshots/`.

Rules for every package: **own only the files listed**, never edit `frontend/src/lib/api.ts`,
`frontend/src/App.tsx`, `frontend/src/lib/navigation.ts`, `frontend/src/styles.css`,
`backend/src/hiring/seed.py`, or `backend/src/hiring/domain/models.py:User`.
Never run `hiring.cli reset|serve` (the dev database at `backend/var/` is live). Tests use temp DBs.
Report: files changed, commands run, results, and anything you could not do.

---

## WP-A — Job-board integration API (backend) · parallel-safe

**Goal:** connectors become configurable, testable and activatable from the UI, with secrets
encrypted and live adapters failing closed.

**Files owned**
- `backend/src/hiring/integrations/catalog.py` (new)
- `backend/src/hiring/integrations/live.py`
- `backend/src/hiring/integrations/factory.py`
- `backend/src/hiring/services/connectors.py`
- `backend/src/hiring/api/routes/ops.py` (sourcing routes only)
- `backend/src/hiring/domain/models.py` (`SourceConnector` columns only)
- `backend/tests/test_integrations.py` (new)

**Contract**
- `GET /api/v1/sourcing/catalog` → `{items:[{key,display_name,vendor,access,capabilities,requires,docs_url,notes,modes}]}`
- `PUT /api/v1/sourcing/connectors/{key}` body `{mode,base_url,api_key,partner_id,region,daily_quota,cost_per_profile,enabled,notes}` → connector view, `api_key_masked` only
- `POST /api/v1/sourcing/connectors/{key}/test` → `{ok,latency_ms,profiles_found,checks:[{name,status,detail}],sample:[{name,title,location}],error?}`
- `POST /api/v1/sourcing/connectors/{key}/sync` body `{requisition_id?}` → `{ok,profiles_found,took_ms,message}`
- `GET /api/v1/sourcing/connectors` gains `configured`, `config{base_url,partner_id,region,api_key_masked,notes}`, `last_test_at`, `last_test_status`, `last_error`

**Acceptance**
1. Simulated vendor: configure → test returns ok with sample profiles → sync returns profiles.
2. Live vendor without `base_url`/`api_key`: test returns `ok:false` with a configuration error; nothing is scraped.
3. API key is stored encrypted and never returned in any response.
4. `pytest tests/test_integrations.py -q` green; existing suite untouched.

---

## WP-B — Job-board integrations UI (frontend) · parallel-safe

**Goal:** a recruiter can connect, test and activate a portal without touching config files.

**Files owned**
- `frontend/src/pages/Sourcing.tsx` (rewrite)
- `frontend/src/components/ConnectorWizard.tsx` (new)
- `frontend/src/pages/sourcing.css` (new, imported by Sourcing)

**Behaviour**
- Header: connected count, estimated spend, profiles today, live/simulated mix.
- Card per connector: mode, health, quota bar, cost, last test, "Configure", "Sync now".
- Wizard, 3 steps: **Access** (mode + fields from `catalog.requires`, partner-approval callout) →
  **Test** (spinner, pass/fail checks, sample profiles) → **Activate** (enable, quota, cost).
- Errors from the API are shown verbatim; never claim success without a passing test.

**Acceptance:** `npx tsc --noEmit` clean; uses `api.connectorCatalog/configureConnector/testConnector/syncConnector`; no edits outside the three files.

---

## WP-C — Interview feedback + hiring decision UI (frontend) · parallel-safe

**Goal:** close the loop in the UI: record a scorecard, let the hiring decision gate render, draft the
offer from the decision.

**Files owned**
- `frontend/src/components/ApplicationDrawer.tsx`
- `frontend/src/pages/Interviews.tsx`
- `frontend/src/pages/Approvals.tsx`

**Behaviour**
- Feedback form (technical / communication / domain 1–5, outcome proceed|hold|reject, notes) on an
  application with an interview; calls `api.recordFeedback`.
- Shows submitted feedback (scores + notes + outcome) afterwards.
- Approvals renders `hiring_decision` (candidate, scorecard summary, recommendation) and a generic
  key/value fallback for unknown kinds; existing kinds keep their bespoke views.

**Acceptance:** `npx tsc --noEmit` clean; no edits outside the three files; all existing approval kinds
still render.

---

## WP-D — Full lifecycle wiring (backend, owner: lead) · not delegated

`candidate_outreach` extended: reply → classify → schedule → confirm → **await_feedback** →
feedback summary → **hiring_decision gate** → draft offer → compensation gate → release → preboard →
hired. New agents: `interview_intelligence`, `preboarding`. Requisition auto-closes when positions
are filled. Endpoint: `POST /applications/{id}/feedback` (signal `interview_feedback`).

## WP-E — Verification & docs (owner: lead)

Full pytest, `npm run build`, screenshots of every changed screen, README/`docs/ux.md`/`docs/api.md`
updates, commit.
