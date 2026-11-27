# UI / UX specification (v0.2)

Purpose of this document: a checklist you can walk through to confirm features, pages and navigation
before we invest in the next build phase. Every screen listed here exists and is wired to the API —
nothing is a static mockup.

## 1. Design principles

1. **The pipeline is the product.** Almost every screen answers "what is happening to this
   requirement / person, and what does a human owe the system?"
2. **Evidence over scores.** Match views lead with per-criterion evidence and gaps; the score is
   secondary and labelled "evidence coverage", never hire probability.
3. **Authority is visible.** Gates show the role that must decide, the SLA, and whether *you* can
   decide. A recruiter never sees an enabled "Approve JD" button.
4. **Density with air.** Tables for comparison, cards for decisions, drawers for inspection without
   losing context.
5. **Nothing hides failure.** Failed runs, escalated approvals and drift surface in the top bar,
   the dashboard attention strip, and the inbox.

## 2. Navigation model

Left rail, grouped by job-to-be-done, collapsible to icons, off-canvas under 900px:

| Group | Items |
|---|---|
| Overview | Dashboard |
| Hiring | Requisitions · Candidates · HITL Inbox · Interviews · Offers · Conversations |
| Automation | Agent runs · Workflow map · Simulation |
| Insight & control | Analytics · Administration |

- **Global search** (`/` or `⌘K`): pages, requisitions, candidates, runs — server-backed, keyboard
  driven.
- **Notifications bell**: pending approvals + failed runs, polled every 20s.
- **Breadcrumbs** derive from the route; the current tenant and environment are always visible.
- **Permissions**: nav items requiring `flag:read` are hidden for roles without it; the page itself
  shows an explicit "admin access required" state if reached directly.
- **Theme**: dark by default, light theme persisted per browser.

## 3. Routes and what each one is for

| Route | Purpose | Primary data | Notable states |
|---|---|---|---|
| `/login` | Role-based sign-in with demo accounts | `/auth/login` | invalid credentials, expired session |
| `/` | Control tower: KPIs, funnel, attention queue, source mix, approvals, recent runs, agent cost | `/analytics/summary`, `/approvals`, `/runs`, `/conversations` | no data, failed runs, pending gates |
| `/requisitions` | Portfolio of requirements with stage progress | `/requisitions` | draft/empty, filtered-empty, create modal |
| `/requisitions/:id` | The working surface: pipeline board, applications table, interviews, offers, brief, run, approvals | `/requisitions/:id`, `/interviews`, `/offers`, `/runs/:id` | not launched, sourcing, waiting gate, closed, failed run, live polling |
| `/candidates` | Cross-requisition candidate list with pagination | `/candidates` | filtered-empty, page boundaries |
| `/candidates/:id` | Person-level record: skills, sources, consent, applications, conversation, interviews, resume | `/candidates/:id` | no applications, no resume |
| `/approvals` | HITL inbox: JD, shortlist selection, outreach, interview confirmation, hiring decision (scorecard), offer | `/approvals` | nothing pending, cannot decide (role), escalated, selection required, unknown gate fallback |
| `/interviews` | Schedule grouped by day; panel, join link, **scorecard capture** (1–5 × 3 criteria, outcome, notes) | `/interviews` | none scheduled, awaiting confirmation, feedback already recorded |
| `/offers` | Offer pipeline, compensation, letter, approval state | `/offers` | none, awaiting approval, declined |
| `/communications` | Two-pane conversation view + reply windows | `/communications`, `/conversations` | no messages, no thread selected |
| `/sourcing` | Job boards: connect, test, activate, sync, quota/cost, last error | `/sourcing/catalog`, `/sourcing/connectors` | simulated-only, partner-gated, probe failed, disabled |
| `/workflows` | Run explorer with status filters and counts | `/workflows/runs` | no runs, filtered-empty |
| `/workflows/definitions` | Workflow topology and agent authority table | `/meta` | — |
| `/workflows/:id` | Single run: timeline, event log, approvals, child runs, context JSON | `/workflows/runs/:id` | failed (retry), waiting, paused budget |
| `/simulation` | Run the end-to-end scenario, inject replies, inspect results | `/sim/run`, `/conversations`, `/runs` | nothing waiting, scenario result |
| `/analytics` | Trend, funnel, stage age, source mix, per-requisition conversion, agent workload, audit feed | `/analytics/summary` | no data |
| `/admin` | Flags, users & roles, connectors, audit log | `/admin/*`, `/sourcing/connectors` | non-admin locked state, flag diff vs config |

## 4. Role matrix (what the UI lets each role do)

| Capability | Recruiter | Hiring manager | TA lead | Admin | Auditor |
|---|---|---|---|---|---|
| Create / launch requisition | ✓ | — | ✓ | ✓ | — |
| Approve JD | — | ✓ | ✓ | ✓ | — |
| Approve shortlist / outreach | ✓ | — | ✓ | ✓ | — |
| Confirm interview slot | ✓ | — | ✓ | ✓ | — |
| Approve / release offer | — | ✓ | ✓ | ✓ | — |
| Manual reject / withdraw | ✓ | — | ✓ | ✓ | — |
| View candidate profile (audited) | ✓ | ✓ | ✓ | ✓ | ✓ |
| Flags, users, connectors | — | — | read | ✓ | — |
| Audit log | — | — | ✓ | ✓ | ✓ |
| Simulation console | ✓ | — | ✓ | ✓ | — |

The UI hides or disables what a role cannot do; the API rejects it independently.

## 5. Interaction patterns

- **Drawers** for candidate/offer/interview inspection; Escape and scrim close; body scroll locked.
- **Modals** for creation and destructive confirmation; confirmation always states the audit effect.
- **Toasts** for mutations; errors carry the server's `detail` verbatim.
- **Skeletons** on first load; subsequent refreshes keep the previous data visible.
- **Polling** every 4s while a run is live; 20s for the notification badge.
- **Empty states** name the next action, not just the absence of data.
- **Stage changes** are explicit, audited, and cancel active conversation runs.

## 6. Accessibility and responsiveness

- Keyboard: `⌘K`/`/` search, `↑↓`/`↵` selection, `Esc` close; visible focus rings via browser
  defaults; semantic `button`/`a` elements for all actions.
- All icon-only controls carry `aria-label`; toggle switches expose `aria-pressed`.
- Contrast checked in both themes; tables scroll horizontally on narrow viewports; the rail becomes
  an overlay drawer below 900px.
- Colour is never the only signal: every status also carries a label.

## 7. Deliberately stubbed (so review expectations are clear)

- Resume upload: the API accepts text resumes from sourcing; there is no drag-and-drop PDF uploader
  yet (extraction port exists, OCR is Phase 5).
- Interview scorecard entry: read-only panel until the feedback workflow lands.
- Preboarding and document collection: not implemented.
- Bulk actions in tables: single-record actions only.
- Saved views / column customisation: not implemented.
- Multi-language: English only.
- Real-time push: polling, not websockets.
