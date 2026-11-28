# TalentOrigin — agentic talent acquisition

An AI recruitment operating system: one requirement entered in the web app starts a governed,
multi-agent pipeline that sources, parses, matches, screens, contacts, schedules and closes a hire —
with humans approving every decision that carries legal, financial or reputational weight.

**Status:** working vertical slice with the full product surface and end-to-end hiring lifecycle. 70 tests green. Sourcing runs live on Hacker News public threads and the CSV pool; partner boards are disabled until credentials, and messaging/calendar remain simulated, so
the whole product is demoable offline with no portal contracts, credentials or real candidate data.

![Dashboard](docs/screenshots/dashboard-v3-light.png)

```
Requirement ──► intake ──► JD ──[HM gate]──► sourcing ──► per-candidate screening
                                                              │
                        offer ◄──[TA gate]── interviewed ◄────┴──► shortlist ──[recruiter gate]──► outreach
```

| Pipeline board | HITL inbox |
|---|---|
| ![Pipeline](docs/screenshots/pipeline.png) | ![Inbox](docs/screenshots/inbox.png) |

| Candidate profile | Interviews | Offers |
|---|---|---|
| ![Candidate](docs/screenshots/candidate.png) | ![Interviews](docs/screenshots/interviews.png) | ![Offers](docs/screenshots/offers.png) |

| Conversations | Workflow map | Administration |
|---|---|---|
| ![Conversations](docs/screenshots/conversations.png) | ![Workflow map](docs/screenshots/workflow-map.png) | ![Admin](docs/screenshots/admin.png) |

| Job boards | Connector wizard | Interview scorecard |
|---|---|---|
| ![Job boards](docs/screenshots/job-boards.png) | ![Connector wizard](docs/screenshots/connector-wizard.png) | ![Scorecard](docs/screenshots/interview-feedback.png) |

Light theme is a toggle, not a second design:

![Light theme](docs/screenshots/dashboard-light.png)

---

## Documentation site

A static, dependency-free documentation portal lives in `docs/site/`. Open
`docs/site/index.html` directly, or serve it:

```bash
cd docs/site && python -m http.server 8085
```

It covers architecture, data model, agents, orchestration, workflows, sourcing, API, user guides,
security, testing, roadmap, glossary and troubleshooting — with diagrams and screenshots.

## 1. Product surface

16 routes, all wired to the API. The full page-by-page inventory, role matrix and interaction
patterns are in [`docs/ux.md`](docs/ux.md).

| Area | Screens |
|---|---|
| Hiring | Dashboard · Requisitions · Requisition detail (pipeline, applications, interviews, offers, brief, run, approvals) · Candidates · Candidate profile · HITL inbox · Interviews · Offers · Conversations · **Job boards** (connect / test / activate / sync) |
| Automation | Agent runs · Run detail (timeline, event log, child runs, context) · Workflow map · Simulation console |
| Lifecycle | Requirement → sourcing → screening → shortlist → outreach → reply → schedule → **scorecard** → **hiring decision** → offer → **preboarding** → hired |
| Control | Analytics · Administration (flags, users & roles, connectors, audit) |
| Global | Command palette (`⌘K`), notification bell, breadcrumbs, collapsible rail, light/dark theme |

---

## 2. Quick start (Windows, bash / git-bash)

```bash
cd F:/workspace01/hiring_agents

# 1. Python env (already created in this workspace)
python3 -m venv .venv
.venv/Scripts/python.exe -m pip install -e "backend[dev]"

# 2. Database + demo tenant (SQLite, no server needed)
cd backend && PYTHONPATH=src ../.venv/Scripts/python.exe -m hiring.cli reset

# 3. Optional: run the full scenario headless (requirement → offer) and print the summary
PYTHONPATH=src ../.venv/Scripts/python.exe -m hiring.cli simulate

# 4. API + scheduler (http://localhost:8010, docs at /docs)
PYTHONPATH=src ../.venv/Scripts/python.exe -m hiring.cli serve

# 5. Web app (second terminal)
cd ../frontend && npm install && npm run dev     # http://localhost:5173
```

### Sign in

| Field | Value |
|---|---|
| Email | `ramworkhub@gmail.com` |
| Password | `password` |
| Name | Ramkee Pothula |
| Designation | Talent Acquisition Leader |

The seeded account holds every role (admin, TA lead, recruiter, hiring manager, interviewer,
auditor) so one login can walk the full lifecycle including every approval gate. Role enforcement
still lives in the API — see `test_flags_are_admin_only` for the negative path.

A second organisation (`Globex`) exists to prove tenant isolation; only the primary identity is seeded.

---

### Live connector check (no vendor contract required)

`tools/partner_gateway.py` implements the documented partner contract locally (bearer auth,
`POST /search`, `GET /health`) so the **live** path can be exercised without a commercial agreement.
It is a test double, not a scraper.

```bash
# 1. gateway (port 8020)
cd backend && PYTHONPATH=src ../.venv/Scripts/python.exe ../tools/partner_gateway.py

# 2. API + UI in another shell
cd backend && PYTHONPATH=src ../.venv/Scripts/python.exe -m hiring.cli serve --port 8010

# 3. drive a full hire through the live connector
.venv/Scripts/python.exe tools/live_lifecycle_check.py
```

Measured run: probe `ok` in 84 ms, 12 profiles attributed to `naukri` over HTTP, 23 applications,
**2 hired for 2 positions**, requisition `closed`, 26 completed runs + 1 cancelled (headcount),
0 failures. The script approves gates as Ramkee, injects replies, records scorecards and prints the
gateway's own call counters as evidence.

### LinkedIn readiness

LinkedIn is prepared as a **partner-API adapter** (OAuth 2.0, pagination, `LinkedIn-Version`,
Recorded sandbox fixtures, fail-closed errors). Put credentials in `backend/.env.linkedin`
(git-ignored) and run:

```bash
.venv/Scripts/python.exe tools/linkedin_check.py --sandbox --pipeline   # rehearsal, no credentials
.venv/Scripts/python.exe tools/linkedin_check.py --live                 # readiness + probe + activate
.venv/Scripts/python.exe tools/linkedin_check.py --live --pipeline      # source -> shortlist
```

`GET /sourcing/connectors/linkedin/readiness` returns the go-live checklist. Full runbook:
[`docs/linkedin-integration.md`](docs/linkedin-integration.md). Secrets never go in chat or git.

### Live sourcing (default)

- **Hacker News — “Who wants to be hired?”** — free, public, no credentials. The adapter reads the
  monthly thread through the Algolia HN API, keeps top-level posts that follow the hiring template
  and contain an email, and records `consent.basis=public_post` plus the comment URL.
- **Manual / CSV** — your exported lists, encrypted at rest.
- Naukri, LinkedIn and Indeed remain built but **disabled** until credentials exist. The synthetic
  corpus is disabled for sourcing; it stays available for tests (`backend/tests`) and can be
  re-enabled per connector in `config/app.yaml`.
- Outbound email/WhatsApp and calendar are still simulated — no SMTP/Twilio/OAuth credentials are
  configured, so outreach is recorded rather than delivered.

```bash
# what is running
GET /api/v1/sourcing/connectors        # hn: live/enabled, partner boards: disabled
POST /api/v1/sourcing/connectors/hn/test
```

### Manual sourcing (no vendor credentials)

There is no legitimate free API that returns candidate résumés — job-board feeds publish jobs, not
people. Until Naukri/LinkedIn partner access exists, upload an export instead:

- **UI:** Job boards → *Manual sourcing — CSV upload* → pick a CSV with
  `name,email,phone,location,title,employer,experience,notice_days,skills,domains,resume_text`.
- **API:** `POST /sourcing/pool/import` with `{"rows": [...]}`; `GET /sourcing/pool` for the count.
- **Pipeline:** the `manual` channel serves those rows to every requisition, so parse → match →
  screen → shortlist runs unchanged. Emails are encrypted at rest; rows without a valid email are
  skipped (outreach needs a contact channel).

Verified end to end: 3 rows imported, `manual: 3` in the sourcing mix, both shortlist selections
came from the uploaded pool (82.0 and 80.6).


## Deploy on Streamlit Community Cloud

Streamlit cannot serve the React SPA, so `streamlit_app.py` is a **Streamlit front end over the
same live API** (it starts the FastAPI app in-process, with the scheduler, approvals and live HN
sourcing). The React app in `frontend/` remains the full product UI.

1. Push this repository to GitHub (public repo for the free Community Cloud tier).
2. Go to <https://share.streamlit.io> → **New app** → pick the repo.
3. Main file path: `streamlit_app.py`. Python: **3.12**.
4. App **Settings → Secrets** and paste (see `.streamlit/secrets.toml.example`):

   ```toml
   SECURITY_JWT_SECRET = "<48 random chars>"
   SECURITY_FIELD_KEY  = "<another 48 random chars>"
   ACCESS_CODE         = "<code you share with reviewers>"
   DEMO_EMAIL          = "ramworkhub@gmail.com"
   DEMO_PASSWORD       = "change-this"
   ```

5. Deploy. First boot seeds the demo workspace and starts the API on a loopback port.

**Streamlit Cloud caveats**
- The filesystem is **ephemeral**: SQLite lives in `/tmp` and resets on reboot/redeploy. For anything
  beyond a demo, set `DATABASE_URL` to a managed Postgres (add `psycopg[binary]` to
  `requirements.txt`) and keep `SECURITY_*` stable in secrets.
- The app URL is public: `ACCESS_CODE` gates the UI. Do not put real candidate PII in a public demo.
- Email/WhatsApp/calendar remain simulated in this build; sourcing is live (HN + CSV).
- Streamlit Cloud sleeps idle apps; the in-process scheduler resumes on wake.

## 3. What is real and what is simulated

| Capability | In this build | Going live |
|---|---|---|
| Job boards | **Live by default:** Hacker News “Who wants to be hired?” via the free Algolia API + manual CSV pool. Naukri/LinkedIn/Indeed connectors are built but disabled until credentials exist. Simulated corpus remains for tests only. | Add partner base URL + credentials, test, activate |
| Email / WhatsApp | `SimulatedMessaging` with delivery receipts and idempotent provider ids | SMTP / Twilio adapters behind `MessagingPort` |
| Calendar | Simulated mutual-availability search + event creation | Google/Microsoft OAuth adapter behind `CalendarPort` |
| LLM | `FakeLLM` — deterministic, free, offline | `llm.mode=openai` + `OPENAI_API_KEY` |
| Resume parsing | Deterministic extractor over text (65 skills taxonomy, experience, education, notice) | OCR/PDF text extraction behind `ResumeTextExtractor` |
| Everything else (orchestration, policy, approvals, audit, analytics) | Fully implemented | — |

Live adapters **fail closed**: selecting `live` without credentials raises a configuration error; there is
no scraping fallback and no silent switch to simulated data.

---

## 4. What makes the orchestration different

The engine, not the model, owns state. See `docs/orchestration.md` for the full contract.

- **Durable runs** — every transition is a row; kill the process and it resumes.
- **Idempotent steps** — keyed `(run, epoch, node, attempt)`; retries never duplicate side effects.
  Rejections bump the epoch so a re-drafted JD chain re-executes cleanly.
- **Append-only events** — monotonic sequence per run, replayable into context.
- **Approval gates as data** — role, SLA, escalation, payload hash; a stale payload cannot be approved.
- **Policy at the tool boundary** — an `assisted` agent physically cannot call `email.send` without a
  recorded approval, even if it decides to.
- **Budget governor** — tokens/cost/wall clock per run; breach pauses the run, it does not corrupt it.
- **Compensation & failure classes** — transient vs validation vs policy vs configuration, retried
  only when retryable, with exponential backoff and a bounded attempt count.
- **Deterministic simulation** — seeded RNG, injectable latency/failure, clock you can freeze.

---

## 5. Configuration and feature flags

Resolution order: `config/app.yaml` → `APP__*` env → `.env` (dev) → per-tenant runtime override.

```yaml
# config/app.yaml
sourcing:
  connectors:
    naukri: { display_name: Naukri, mode: simulated, enabled: true, cost_per_profile: 0.35 }
llm:
  mode: fake
matching:
  weights: { must_have_skills: 0.35, relevant_experience: 0.20, domain: 0.15,
             responsibilities: 0.15, location: 0.10, notice_period: 0.05 }
```

```bash
# Flags: config file -> env -> per-tenant override (admin UI / API)
FEATURE__AGENTS__AUTO_OUTREACH=true
SOURCING__NAUKRI__MODE=live
```

Workflow topology is data, not code: `config/workflows/*.yaml`. Agent authority is data too:
`config/agents.yaml`. Adding a stage or an agent does not touch the engine.

---

## 6. Tests

```bash
cd backend
../.venv/Scripts/python.exe -m pytest -q          # 70 tests
../.venv/Scripts/python.exe -m pytest -q --cov=src/hiring
```

Coverage by intent:

| File | Proves |
|---|---|
| `tests/test_engine.py` | gate blocking, rejection re-entry, retry/backoff, budget pause, signal timeout, monotonic event log, duplicate-launch protection |
| `tests/test_agents.py` | parsing, evidence scoring, protected-attribute exclusion, screening knockouts, dedupe, engagement copy |
| `tests/test_contracts.py` | every simulated connector satisfies the port; live adapters fail closed; messaging idempotency |
| `tests/test_integrations.py` | connector catalog, encrypted credentials, connection probes, activation, sync, secrets never returned |
| `tests/test_api.py` | auth, RBAC denial, problem+json, requisition launch, approval selection, delivery/search/analytics endpoints, manual stage override, user administration |
| `tests/test_e2e.py` | requirement → offer over the public services; no duplicate sends; audit trail; idempotent drain |

---

## 7. Repository map

```
backend/src/hiring/
  core/            config, flags, clock, ids, security, logging, typed errors
  domain/          SQLAlchemy models (23 tables), enums, state-transition table
  orchestration/   definitions, engine, scheduler, policies, runtime (agent context)
  agents/          intake, JD, sourcing, parsing, matching, screening, shortlist,
                   engagement, response classifier, scheduling, offer  + skill taxonomy
  integrations/    ports, simulated adapters (corpus, transport, calendar), live stubs, LLM
  services/        auth, requisitions, candidates, approvals, workflows/analytics,
                   connectors, offers, serializers, audit
  api/             FastAPI app, deps (JWT + RBAC), problem+json, routes
  simulation.py    deterministic requirement→offer scenario (also used by e2e tests)
config/            app.yaml, features.yaml, agents.yaml, workflows/*.yaml
frontend/src/      React 19 + Vite SPA: 16 routes, command palette, light/dark theme,
                   kanban board, HITL inbox, candidate profile, interviews, offers,
                   conversations, run explorer, workflow map, simulation, admin
docs/              architecture, orchestration contract, ADRs, plan
```

## 8. Known gaps (deliberately deferred)

- Alembic migration chain: schema is created by `hiring init-db` in dev/test; migrations land with
  the Postgres deployment (Phase 5). Do not run `create_all` against a shared database.
- PDF/OCR extraction, SMTP/Twilio delivery, Google/Microsoft calendar OAuth.
- Interview scorecards UI and preboarding workflow.
- Bias monitoring reports and DPDP data-subject (export/erase) endpoints.
- Postgres row-level security, Redis rate limiting, OTel tracing, K8s manifests.

`PLAN.md` phases, acceptance criteria and the risk register are the source of truth for sequencing.
