# Authoring guide for the documentation site

Output lives in `F:\workspace01\hiring_agents\docs\site\`. Shared assets (`assets/site.css`,
`assets/site.js`, `index.html`) are owned by the lead — **do not edit them**. Copy `_template.html`
for each page you own and only change the body content plus `data-page`.

## Non-negotiables
- Static HTML only. No CDN, no frameworks, no build step, no external fonts/images.
- Relative links only (`api.html`, `../screenshots/x.png`). Every internal link must resolve.
- Use existing screenshots from `docs/screenshots/` via `../screenshots/<file>.png`.
- Facts must match the repository. Read the code before writing. No invented endpoints, metrics or dates.
- Every page: one `<h1>`, a lede, sections with `<h2 id="…">`, and `<nav id="pager">` at the end.
- Include at least one diagram or annotated screenshot per technical page (screenshots on guides).
- No marketing fluff; write for engineers and recruiters who will operate the system.

## Components available
```html
<div class="callout info"><span class="ic">i</span><p>Text</p></div>
<div class="callout warn|ok|bad">…</div>
<div class="cards"><a class="card" href="…"><div class="k">Label</div><h4>Title</h4><p>Body</p></a></div>
<span class="badge ok|warn|bad|violet">label</span>
<table><thead><tr><th>…</th></tr></thead><tbody>…</tbody></table>
<ol class="steps"><li><b>Step</b> — text</li></ol>
<figure><div class="shot"><img src="../screenshots/x.png" alt="…"></div><figcaption>Caption</figcaption></figure>
<pre><code>…</code></pre>
<div class="diagram"><svg viewBox="0 0 900 420" role="img" aria-label="…">…</svg></div>
<div class="toc"><b>On this page</b><a href="#…">…</a></div>
```

## Diagrams
Hand-write compact SVG inside `.diagram`. Use classes `.dgm-box`, `.dgm-accent`, `.dgm-line`,
`.dgm-title`, `.dgm-label`, `.dgm-arrow` so both themes work. Keep viewBox width ≤ 940, height
auto. Arrows: define one `<marker>` per SVG with a unique id.

## Screenshot inventory (name → what it shows)
- `dashboard-v3-light.png` / `dashboard-v3-dark.png` — Talent Intelligence Hub
- `requisitions-v3.png`, `requisitions.png` — requisition list
- `pipeline.png`, `hn-live-pipeline.png`, `manual-pipeline.png` — requisition detail / stage board
- `inbox.png`, `hiring-decision.png`, `interview-feedback.png` — HITL approvals, scorecards
- `interviews.png`, `offers.png`, `conversations.png` — delivery surfaces
- `job-boards.png`, `job-boards-live.png`, `connector-wizard.png`, `linkedin-wizard.png` — connectors
- `live-sourcing-hn.png`, `manual-sourcing.png` — live HN + CSV pool
- `workflow-map.png`, `simulation.png` — workflow graph, simulator
- `analytics` screens are not captured; use `admin.png`, `admin-users.png`, `palette.png` where relevant
- `streamlit-hub-v2.png`, `streamlit-boards.png` — Streamlit Cloud front end
- `theme-light.png`, `theme-dark.png` — theme switch

## Facts to rely on (verify in code if you go deeper)
- Root `F:\workspace01\hiring_agents`; backend `backend/src/hiring`; React `frontend/src`; docs `docs/`.
- 11 agents; 4 workflow definitions (`requisition_pipeline`, `candidate_screening`,
  `candidate_outreach` v2, `offer_pipeline`); 7 connectors (`hn`, `manual`, `naukri`, `linkedin`,
  `indeed`, `internal`, `referrals`); 71 backend tests.
- Live today: Hacker News public hiring threads (Algolia API) and manual CSV pool. Partner boards
  disabled until credentials. Email/WhatsApp/calendar simulated. LLM `fake` by default.
- Streamlit Cloud entry point `streamlit_app.py`; React SPA cannot run there.
- SQLite database, no Alembic; dev secrets in `config/app.yaml`; no Docker/CI yet.

## Verify before finishing
Run from the repo root:
```bash
python - <<'PY'
from pathlib import Path
import re
site = Path("docs/site")
for page in site.glob("*.html"):
    html = page.read_text(encoding="utf-8")
    for href in re.findall(r'(?:href|src)="([^"]+)"', html):
        if href.startswith(("http", "#", "mailto:")): continue
        target = (page.parent / href.split("#")[0]).resolve()
        if not target.exists(): print("BROKEN", page.name, href)
print("checked")
PY
```
Fix every BROKEN line in files you own.
