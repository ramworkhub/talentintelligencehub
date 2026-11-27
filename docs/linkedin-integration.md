# LinkedIn integration — go-live runbook

LinkedIn candidate data is **partner-only**. Nothing here scrapes LinkedIn, automates a browser or
uses a member's personal login. The connector talks to the Talent/Recruiter API your organisation
is licensed for, using OAuth 2.0.

## 1. What to have ready (do not paste secrets into chat)

| Item | Where it comes from | Env var |
|---|---|---|
| Client ID | LinkedIn developer app → Auth | `LINKEDIN_CLIENT_ID` |
| Client secret | LinkedIn developer app → Auth | `LINKEDIN_CLIENT_SECRET` |
| Refresh token | OAuth 2.0 3-legged exchange, `r_liteprofile`/Talent scopes | `LINKEDIN_REFRESH_TOKEN` |
| API version | Version enabled for your app, `YYYYMM` | `LINKEDIN_API_VERSION` |
| Search path | Endpoint in your partner docs (default `/v2/talentSearch`) | `LINKEDIN_SEARCH_PATH` |
| Contract/partner ID | Partner agreement (optional header) | `LINKEDIN_PARTNER_ID` |
| App enabled for Talent APIs | Confirmed by LinkedIn/your account team | — |
| Contact Info capability | Needed to obtain email for outreach | — |

Put them in `backend/.env.linkedin` (git-ignored) or your OS environment. Never commit them and never
send them through chat; the API encrypts every secret with `security.field_key` and only returns a
masked last-4.

```bash
# backend/.env.linkedin  (git-ignored)
LINKEDIN_CLIENT_ID=...
LINKEDIN_CLIENT_SECRET=...
LINKEDIN_REFRESH_TOKEN=...
LINKEDIN_API_VERSION=202601
```

## 2. Configure the connector

Three equivalent paths (all audited, all fail-closed):

1. **UI** — Job boards → LinkedIn → Configure → mode `live` → fill client id/secret (and refresh
   token if issued) → **Save & test** → Activate. The wizard blocks activation without a passing
   probe and shows the readiness checklist (client id, secret, refresh token, contact details,
   partner tier).
2. **API**
   ```bash
   curl -X PUT localhost:8010/api/v1/sourcing/connectors/linkedin \
     -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
     -d '{"mode":"live","client_id":"...","client_secret":"...","refresh_token":"...","api_version":"202601","enabled":false}'
   ```
3. **Runbook script** (reads the env vars above)
   ```bash
   .venv/Scripts/python.exe tools/linkedin_check.py --live
   ```

Readiness without network:

```bash
GET /api/v1/sourcing/connectors/linkedin/readiness
# {ready, checks:[{name,status,detail}], failures, warnings, next_actions}
```

## 3. What the adapter does

- **Auth** — refresh-token grant first, then client-credentials. Tokens cached until 60 s before
  expiry. A 401 refreshes once; no retry storm.
- **Search** — `GET {base_url}{search_path}?keywords=&location=&start=&count=`, headers
  `X-Restli-Protocol-Version: 2.0.0` and `LinkedIn-Version: YYYYMM`. Pages until `limit`,
  `page_size` 25, `max_pages` 4.
- **Mapping** — `elements[]` → `ProfileDraft`: name, headline/title, employer, location, skills,
  education, profile URL, email/phone when present, experience computed from position dates.
  Missing fields degrade to empty instead of failing the page.
- **Cost** — `profiles × cost_per_profile` is charged to the run budget, so a 30-profile pull at
  $1.10/profile consumes $33. Keep `llm.budget_usd_per_run` sized for it.
- **Failures** — 401/403/404 → configuration error (no retry); 429/5xx/timeouts → transient
  `StepError` with `Retry-After` where supplied; invalid JSON → terminal.
- **Secrets** — encrypted at rest, masked in every response and audit snapshot, never logged.

### Known constraint: email

LinkedIn search results normally omit email. Profiles still import and score, but outreach needs a
reachable address. Options: enable Contact Info capability in the partner contract (preferred), or
enrich through your ATS/verification provider before the engagement step.

## 4. Rehearse before go-live

`mode=sandbox` replays 9 recorded LinkedIn-shaped profiles through the **same mapping code**, so the
sourcing → parsing → matching → shortlist path can be exercised with zero credentials:

```bash
.venv/Scripts/python.exe tools/linkedin_check.py --sandbox --pipeline
```

## 5. Acceptance run (what happens once the details exist)

1. `GET readiness` → `ready: true`, no failures.
2. `POST /test` → reachable, schema pass, sample profiles.
3. Configure `live`, enable, sync one requisition.
4. Launch a requirement → JD gate → sourcing → parse → match → shortlist approval.
5. Confirm the sourcing mix shows `linkedin: N` and every imported profile has `meta.source=linkedin`.
6. Full hire path with scorecards/offers only if Contact Info (email) is enabled.

Measured against the local partner gateway (same contract, no LinkedIn credentials):
probe 84 ms, 12 profiles over HTTP, 2 hires for 2 positions, 0 failures.

## 6. Compliance notes

- Basis stored on each profile: `partner_license`, purpose `recruitment`.
- No scraping, no browser automation, no personal LinkedIn session.
- Respect the contract's rate limits and permitted-use terms; the adapter enforces a daily quota and
  surfaces 429s instead of retrying aggressively.
- Deleting a candidate must remove the imported profile and derived artefacts; keep DPDP/GDPR export
  and erasure in the data-retention backlog.
