"""TalentOrigin — Streamlit front end for Streamlit Community Cloud.

Runs the existing FastAPI application in a background thread (same services, orchestration,
scheduler, audit) and talks to it over HTTP. Live sourcing is on (Hacker News public hiring
threads + manual CSV pool); partner boards stay disabled until credentials exist.

Streamlit Cloud has an ephemeral filesystem: SQLite lives in /tmp and is reseeded on reboot.
Set SECURITY_JWT_SECRET / SECURITY_FIELD_KEY / DEMO_PASSWORD in the app secrets for stability.
"""

from __future__ import annotations

import csv
import io
import os
import secrets
import sys
import tempfile
import textwrap
import threading
import time
from pathlib import Path

import httpx
import streamlit as st

ROOT = Path(__file__).resolve().parent
BACKEND_SRC = ROOT / "backend" / "src"

PORT = int(os.environ.get("TALENTORIGIN_PORT", "8765"))
BASE = f"http://127.0.0.1:{PORT}/api/v1"


def _secret(name: str, default: str = "") -> str:
    try:
        return str(st.secrets.get(name) or default)
    except Exception:  # noqa: BLE001 - no secrets file in local runs
        return default


def boot() -> str:
    """Configure settings, start the API once, seed the demo workspace."""
    os.environ.setdefault("APP__APP__ENV", "dev")
    os.environ.setdefault("APP__APP__DEBUG", "false")
    os.environ.setdefault("APP__APP__NAME", "TalentOrigin")
    os.environ.setdefault("APP__APP__BASE_URL", f"http://127.0.0.1:{PORT}")
    db_path = Path(tempfile.gettempdir()) / "talentorigin-streamlit.db"
    os.environ.setdefault(
        "APP__DATABASE__URL", _secret("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    )
    os.environ.setdefault(
        "APP__SECURITY__JWT_SECRET", _secret("SECURITY_JWT_SECRET", secrets.token_urlsafe(48))
    )
    os.environ.setdefault(
        "APP__SECURITY__FIELD_KEY", _secret("SECURITY_FIELD_KEY", secrets.token_urlsafe(48))
    )
    os.environ.setdefault("APP__SCHEDULER__ENABLED", "true")
    os.environ.setdefault("APP__SCHEDULER__TICK_SECONDS", "1")
    os.environ.setdefault("APP__LLM__MODE", "fake")
    os.environ.setdefault("APP__SIMULATION__ENABLED", "true")

    if str(BACKEND_SRC) not in sys.path:
        sys.path.insert(0, str(BACKEND_SRC))

    import uvicorn

    from hiring.main import create_app

    config = uvicorn.Config(
        create_app(), host="127.0.0.1", port=PORT, log_level="warning", lifespan="on"
    )
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, name="talentorigin-api", daemon=True).start()

    deadline = time.time() + 45
    last_error = ""
    while time.time() < deadline:
        try:
            response = httpx.get(f"http://127.0.0.1:{PORT}/healthz", timeout=2)
            if response.status_code == 200:
                return BASE
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
        time.sleep(0.5)
    raise RuntimeError(f"API did not start: {last_error}")


@st.cache_resource(show_spinner="Starting TalentOrigin…")
def api_base() -> str:
    return boot()


class ApiError(RuntimeError):
    pass


def api(method: str, path: str, *, body: dict | None = None, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = httpx.request(
            method, api_base() + path, json=body, headers=headers, timeout=90
        )
    except httpx.HTTPError as exc:
        raise ApiError(f"API unreachable: {exc}") from exc
    if response.status_code >= 400:
        detail = response.text
        try:
            payload = response.json()
            detail = payload.get("detail") or payload.get("title") or detail
        except ValueError:
            pass
        raise ApiError(f"{response.status_code}: {detail}")
    if not response.content:
        return {}
    return response.json()


DEMO_EMAIL = os.environ.get("DEMO_EMAIL") or _secret("DEMO_EMAIL", "ramworkhub@gmail.com")
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD") or _secret("DEMO_PASSWORD", "password")


def login() -> None:
    st.session_state.token = ""
    st.session_state.user = {}
    try:
        result = api("POST", "/auth/login", body={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
        st.session_state.token = result["token"]
        st.session_state.user = result.get("user") or {}
    except ApiError:
        st.session_state.token = ""


def require_login() -> None:
    if st.session_state.get("token"):
        return
    login()
    if st.session_state.get("token"):
        return
    st.markdown("### Sign in")
    with st.form("login"):
        email = st.text_input("Email", value=DEMO_EMAIL)
        password = st.text_input("Password", type="password", value=DEMO_PASSWORD)
        submitted = st.form_submit_button("Sign in", type="primary")
    if submitted:
        result = api("POST", "/auth/login", body={"email": email, "password": password})
        st.session_state.token = result["token"]
        st.session_state.user = result.get("user") or {}
        st.rerun()
    st.stop()


def token() -> str:
    return st.session_state.get("token", "")


def fmt_day(value: str | None) -> str:
    if not value:
        return "—"
    return str(value)[:10]


# --------------------------------------------------------------------------- pages

def _html(value: str) -> str:
    return "\n".join(line.strip() for line in value.splitlines())


def _esc(value: object) -> str:
    import html as html_lib

    return html_lib.escape(str(value if value is not None else ""))


def _initials(name: str) -> str:
    parts = [part for part in str(name or "").split() if part]
    return "".join(part[0] for part in parts[:2]).upper() or "TO"


def _area_svg(points: list[tuple[str, float]], width: int = 760, height: int = 240) -> str:
    if not points:
        return ""
    pad = {"top": 16, "right": 10, "bottom": 18, "left": 10}
    inner_w = width - pad["left"] - pad["right"]
    inner_h = height - pad["top"] - pad["bottom"]
    top = max(1.0, max(value for _, value in points))
    step = inner_w / max(1, len(points) - 1)
    xy = [
        (pad["left"] + index * step, pad["top"] + inner_h - (value / top) * inner_h)
        for index, (_, value) in enumerate(points)
    ]
    path = f"M {xy[0][0]:.1f},{xy[0][1]:.1f}"
    for index in range(len(xy) - 1):
        x0, y0 = xy[index - 1] if index > 0 else xy[index]
        x1, y1 = xy[index]
        x2, y2 = xy[index + 1]
        x3, y3 = xy[index + 2] if index + 2 < len(xy) else xy[index + 1]
        c1x, c1y = x1 + (x2 - x0) / 6, y1 + (y2 - y0) / 6
        c2x, c2y = x2 - (x3 - x1) / 6, y2 - (y3 - y1) / 6
        path += f" C {c1x:.1f},{c1y:.1f} {c2x:.1f},{c2y:.1f} {x2:.1f},{y2:.1f}"
    area = f"{path} L {xy[-1][0]:.1f},{pad['top'] + inner_h} L {xy[0][0]:.1f},{pad['top'] + inner_h} Z"
    grid = "".join(
        f'<line x1="{pad["left"]}" x2="{width - pad["right"]}" y1="{pad["top"] + inner_h * ratio:.1f}" '
        f'y2="{pad["top"] + inner_h * ratio:.1f}" stroke="#6d5efc" stroke-opacity="0.10" stroke-dasharray="3 5"/>'
        for ratio in (0, 0.25, 0.5, 0.75, 1)
    )
    return f"""<svg viewBox="0 0 {width} {height}" style="width:100%;height:auto;display:block" role="img">
      <defs>
        <linearGradient id="areaFill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#6d5efc" stop-opacity="0.34"/>
          <stop offset="60%" stop-color="#ff5fa2" stop-opacity="0.12"/>
          <stop offset="100%" stop-color="#ff5fa2" stop-opacity="0"/>
        </linearGradient>
        <linearGradient id="areaLine" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stop-color="#6d5efc"/><stop offset="100%" stop-color="#ff5fa2"/>
        </linearGradient>
      </defs>
      {grid}
      <path d="{area}" fill="url(#areaFill)"/>
      <path d="{path}" fill="none" stroke="url(#areaLine)" stroke-width="2.6" stroke-linecap="round"/>
      <circle cx="{xy[-1][0]:.1f}" cy="{xy[-1][1]:.1f}" r="8" fill="#ff5fa2" opacity="0.16"/>
      <circle cx="{xy[-1][0]:.1f}" cy="{xy[-1][1]:.1f}" r="4" fill="#ff5fa2" stroke="#fff" stroke-width="1.5"/>
    </svg>"""


def _donut(value: float, caption: str, size: int = 104, tone: str = "#6d5efc") -> str:
    value = max(0.0, min(100.0, value))
    stroke = 10
    radius = (size - stroke) / 2
    circumference = 2 * 3.14159 * radius
    filled = circumference * value / 100
    return f"""<div style="position:relative;display:grid;place-items:center;width:{size}px;height:{size}px;flex:none">
      <svg width="{size}" height="{size}">
        <circle cx="{size/2}" cy="{size/2}" r="{radius}" fill="none" stroke="#eceef8" stroke-width="{stroke}"/>
        <circle cx="{size/2}" cy="{size/2}" r="{radius}" fill="none" stroke="{tone}" stroke-width="{stroke}"
          stroke-linecap="round" stroke-dasharray="{filled:.1f} {circumference-filled:.1f}"
          transform="rotate(-90 {size/2} {size/2})"/>
      </svg>
      <div style="position:absolute;text-align:center;line-height:1.05">
        <div style="font-size:19px;font-weight:750;color:#161b2e">{round(value)}%</div>
        <div style="font-size:9px;letter-spacing:.1em;text-transform:uppercase;color:#8b95ab">{_esc(caption)}</div>
      </div>
    </div>"""


def generate_demo() -> None:
    """Create a requisition, import demo candidates, and drive it to shortlist."""
    rows = [
        {"full_name": "Arjun Mehta", "email": "arjun.mehta@demo.talentorigin.app", "location": "Hyderabad",
         "current_title": "Senior Java Engineer", "current_employer": "FinEdge", "experience": "7",
         "skills": "Java;Spring Boot;Microservices;AWS;Kafka", "domains": "BFSI"},
        {"full_name": "Priya Nair", "email": "priya.nair@demo.talentorigin.app", "location": "Bengaluru",
         "current_title": "Backend Lead", "current_employer": "NorthBank", "experience": "8",
         "skills": "Java;Spring Boot;AWS;SQL;Docker", "domains": "BFSI"},
        {"full_name": "Rohit Sharma", "email": "rohit.sharma@demo.talentorigin.app", "location": "Pune",
         "current_title": "Java Developer", "current_employer": "CoreSys", "experience": "6",
         "skills": "Java;Microservices;SQL;Kubernetes", "domains": "BFSI"},
    ]
    api("POST", "/sourcing/pool/import", token=token(), body={"rows": rows, "source": "demo"})
    req = api(
        "POST", "/requisitions", token=token(),
        body={
            "title": "Senior Java Engineer — Demo", "client": "TalentOrigin",
            "description": "Senior Java engineer for a BFSI platform. Must have: Java, Spring Boot, AWS, SQL. 5-8 years.",
            "location": "Hyderabad", "min_experience": 5, "max_experience": 8, "positions": 2,
        },
    )
    rid = req["id"]
    api("POST", f"/requisitions/{rid}/launch", token=token())
    for _ in range(40):
        detail = api("GET", f"/requisitions/{rid}", token=token())
        pending = [
            item for item in api("GET", "/approvals?status=pending", token=token())["items"]
            if item.get("entity_id") in ({rid} | {app["id"] for app in detail["applications"]})
        ]
        if not pending:
            if detail["applications"] and any(app["stage"] in ("approved", "contacted") for app in detail["applications"]):
                return
            time.sleep(1.5)
            continue
        for approval in pending:
            decision: dict = {}
            if approval["kind"] == "shortlist_approval":
                picks = (approval["payload"].get("candidates") or [])[:2]
                decision = {"selected": [item["application_id"] for item in picks]}
            try:
                api("POST", f"/approvals/{approval['id']}/decide", token=token(),
                    body={"approved": True, "note": "demo", "decision": decision})
            except ApiError:
                pass
        if any(app["stage"] in ("approved", "contacted") for app in detail["applications"]):
            return
        time.sleep(1.5)


def page_hub() -> None:
    data = api("GET", "/analytics/summary", token=token())
    pending = api("GET", "/approvals?status=pending", token=token()).get("items", [])
    runs = api("GET", "/workflows/runs", token=token()).get("items", [])
    connectors = api("GET", "/sourcing/connectors", token=token())["items"]

    open_reqs = sum(
        data["requisitions"].get(key, 0)
        for key in ("draft", "pending_approval", "sourcing", "shortlisting", "approved", "outreach")
    )
    funnel = data.get("funnel", [])
    sourced = funnel[0]["count"] if funnel else 0
    recommended = funnel[1]["count"] if len(funnel) > 1 else 0
    shortlisted = funnel[2]["count"] if len(funnel) > 2 else 0
    interviews = data.get("stages", {}).get("interview", 0)
    offers = data.get("stages", {}).get("offer", 0) + data.get("stages", {}).get("hired", 0)
    hired = data.get("stages", {}).get("hired", 0)
    trend = data.get("trend", [])[-14:]
    use_time = sum(1 for point in trend if point["count"] > 0) >= 3
    if use_time:
        series = [(str(point["date"])[5:10], float(point["count"])) for point in trend]
    else:
        series = [(row["stage"].title(), float(row["count"])) for row in funnel]
    svg = _area_svg(series)
    last_week = sum(point["count"] for point in trend[-7:])
    shortlist_rate = round((data.get("shortlist_rate") or 0) * 100)
    offer_rate = round((hired / offers) * 100) if offers else 0
    top_sources = sorted(data.get("sources", {}).items(), key=lambda item: item[1], reverse=True)
    source_total = max(1, sum(value for _, value in top_sources))
    top_source = top_sources[0][0] if top_sources else "—"
    top_share = round(top_sources[0][1] / source_total * 100) if top_sources else 0
    attention = len(pending) + data.get("failed_runs", 0)

    header, refresh_col, demo_col = st.columns([6.2, 1, 1.6])
    with header:
        st.markdown(
            "<div style='font-size:10px;letter-spacing:.16em;text-transform:uppercase;color:#8b95ab;font-weight:700'>Overview</div>"
            "<h1 style='margin:2px 0 4px'>Talent Intelligence Hub</h1>"
            "<div style='color:#6b7488;font-size:13px'>Good to see you, Ramkee. Here is where your hiring stands today — "
            "sourced, screened and waiting on a human.</div>",
            unsafe_allow_html=True,
        )
    if refresh_col.button("Refresh", use_container_width=True):
        st.rerun()
    if demo_col.button("Generate demo pipeline", type="primary", use_container_width=True):
        with st.spinner("Running sourcing and gates…"):
            generate_demo()
        st.rerun()

    kpis = [
        ("", "📋", "Open requisitions", open_reqs, f"{data['active_runs']} runs active", f"{data['active_runs']} live"),
        ("violet", "👥", "Candidates sourced", sourced, f"{recommended} above the evidence floor", "weekly"),
        ("pink", "🎯", "Shortlisted", shortlisted, f"{shortlist_rate}% shortlist rate", f"{shortlist_rate}% rate"),
        ("mint", "📅", "Interviews / offers", f"{interviews} / {offers}", f"{hired} hired this cycle",
         f"{len(pending)} waiting" if pending else "clear"),
    ]
    cards = "".join(
        f"""<div class="to-kpi {tone}"><div class="to-ktop"><div class="to-kicon">{icon}</div>
        <div class="to-chip">{_esc(chip)}</div></div>
        <div class="to-klabel">{_esc(label)}</div><div class="to-kval">{_esc(value)}</div>
        <div class="to-kfoot">{_esc(foot)}</div></div>"""
        for tone, icon, label, value, foot, chip in kpis
    )

    attention_rows = "".join(
        f"""<div class="to-spotrow"><div class="to-spoticon">{icon}</div>
        <div style="flex:1"><div class="to-spott">{title}</div><div class="to-spotm">{meta}</div></div>
        <div style="opacity:.7">›</div></div>"""
        for icon, title, meta in [
            ("🛡", "Approvals blocking runs", f"{len(pending)} role-bound decision{'' if len(pending) == 1 else 's'}"),
            ("💬", "Candidate replies", f"{data.get('stages', {}).get('responded', 0)} conversations open"),
            ("⚠", "Failed runs", f"{data.get('failed_runs', 0)} need a retry or config fix"),
        ]
    )

    colours = [("#6d5efc", "#8b7bff"), ("#7c5cff", "#9d7bff"), ("#9a5cf5", "#b98cff"),
               ("#b44be8", "#d07bf5"), ("#d64bcf", "#ef7fe4"), ("#ef4d93", "#ff8fb8")]
    max_funnel = max(1, max((row["count"] for row in funnel), default=1))
    funnel_rows = "".join(
        f"""<div class="to-frow"><div style="color:#6b7488">{_esc(row['stage'].title())}</div>
        <div class="to-ftrack"><div class="to-ffill" style="width:{max(3, row['count'] / max_funnel * 100):.1f}%;
        background:linear-gradient(90deg,{colours[i % len(colours)][0]},{colours[i % len(colours)][1]})"></div></div>
        <div class="to-fnum">{row['count']}</div></div>"""
        for i, row in enumerate(funnel)
    )
    source_rows = "".join(
        f"""<div style="display:flex;justify-content:space-between;font-size:11.5px;color:#5f6a83;margin-top:7px">
        <span><span class="to-legdot" style="background:{colours[i % len(colours)][0]}"></span>{_esc(name)}</span>
        <b style="color:#161b2e">{value}</b></div>
        <div class="to-ftrack" style="height:6px;margin-top:4px"><div class="to-ffill"
        style="width:{value / source_total * 100:.0f}%;background:{colours[i % len(colours)][0]}"></div></div>"""
        for i, (name, value) in enumerate(top_sources[:4])
    )

    def initials(name: str) -> str:
        return _initials(name)

    approval_rows = "".join(
        f"""<tr><td style="width:38px"><div class="to-ava-sm">{_esc(initials(item.get('subject_label') or item.get('title', '')))}</div></td>
        <td><div style="font-weight:600">{_esc(item['title'])}</div>
        <div style="font-size:10.5px;color:#8b95ab">{_esc(item.get('subject_label') or item['kind'])}</div></td>
        <td style="text-align:right"><span class="to-chip warn">{_esc(item['required_role'].replace('_', ' '))}</span></td></tr>"""
        for item in pending[:5]
    ) or '<tr><td colspan="3" style="color:#8b95ab">Nothing waiting — agents are inside policy.</td></tr>'

    run_rows = "".join(
        f"""<tr><td><div style="font-weight:600">{_esc(run['definition_key'].replace('_', ' '))}</div>
        <div style="font-size:10.5px;color:#8b95ab">{_esc((run.get('subject') or {}).get('label', run['id']))}</div></td>
        <td><span class="to-chip{' ok' if run['status'] == 'completed' else ''}">{_esc(run['status'].replace('_', ' '))}</span></td>
        <td style="text-align:right;color:#8b95ab;font-size:10.5px">{_esc(str(run.get('created_at', ''))[:10])}</td></tr>"""
        for run in runs[:6]
    ) or '<tr><td colspan="3" style="color:#8b95ab">No runs yet — launch a requisition.</td></tr>'

    st.markdown(
        _html(
            textwrap.dedent(
                f"""
        <div class="to-kpis">{cards}</div>

        <div class="to-grid2">
          <div class="to-card chart">
            <div class="to-cardhead">
              <div>
                <div class="to-klabel">{'Hiring velocity' if use_time else 'Pipeline flow'}</div>
                <div style="font-size:34px;font-weight:750;letter-spacing:-.04em;color:#161b2e">{(last_week or sourced) if use_time else sourced}</div>
                <div class="to-sub2">{'profiles sourced in the last 7 days' if use_time else 'profiles across current stages'}</div>
              </div>
              <div class="to-chip">{'14 days' if use_time else 'This cycle'}</div>
            </div>
            {svg}
            <div style="display:flex;justify-content:space-between;font-size:10px;color:#9aa3b8;margin-top:2px">
              <span>{_esc(series[0][0] if series else '')}</span>
              <span>{_esc(series[len(series)//2][0] if series else '')}</span>
              <span>{_esc(series[-1][0] if series else '')}</span>
            </div>
            <div class="to-legend">
              <div><div class="to-legl"><span class="to-legdot" style="background:#6d5efc"></span>Sourced</div>
                <div class="to-legn">{sourced}</div></div>
              <div><div class="to-legl"><span class="to-legdot" style="background:#ff5fa2"></span>Above evidence floor</div>
                <div class="to-legn">{recommended} <span style="font-size:11px;color:#8b95ab">{round(recommended / sourced * 100) if sourced else 0}%</span></div></div>
              <div style="margin-left:auto"><div class="to-legl">Time to shortlist</div>
                <div class="to-legn">{data.get('time_to_shortlist_days') if data.get('time_to_shortlist_days') is not None else '—'} <span style="font-size:11px;color:#8b95ab">days</span></div></div>
            </div>
          </div>

          <div class="to-card spot">
            <div class="to-cardhead">
              <div><div class="to-h white">Needs attention</div>
              <div class="to-sub2" style="color:rgba(255,255,255,.75)">{attention if attention else 'Nothing'} {'items' if attention != 1 else 'item'} waiting on a human</div></div>
              <div style="width:34px;height:34px;border-radius:50%;background:rgba(255,255,255,.22);display:grid;place-items:center;font-weight:750">{attention}</div>
            </div>
            {attention_rows}
          </div>
        </div>

        <div class="to-grid3">
          <div class="to-card">
            <div class="to-cardhead"><div><div class="to-h">Hiring funnel</div><div class="to-sub2">Current stage counts</div></div></div>
            <div class="to-funnel">{funnel_rows}</div>
          </div>
          <div class="to-card">
            <div class="to-cardhead"><div><div class="to-h">Source mix</div><div class="to-sub2">Retained after identity resolution</div></div></div>
            <div style="display:flex;align-items:center;gap:16px">
              {_donut(top_share, top_source)}
              <div style="flex:1">{source_rows if top_sources else '<div class="to-sub2">No sourced profiles yet.</div>'}</div>
            </div>
          </div>
          <div class="to-card">
            <div class="to-cardhead"><div><div class="to-h">Pipeline health</div><div class="to-sub2">Conversion this cycle</div></div></div>
            <div style="display:flex;align-items:center;gap:16px;margin-top:6px">
              {_donut(shortlist_rate, "shortlist", 92, "#6d5efc")}
              <div><div style="font-weight:650;font-size:12.5px">{shortlisted} shortlisted</div>
              <div class="to-sub2">{recommended} met the evidence floor</div></div>
            </div>
            <div style="display:flex;align-items:center;gap:16px;margin-top:14px">
              {_donut(offer_rate, "offers", 92, "#ff5fa2")}
              <div><div style="font-weight:650;font-size:12.5px">{hired} hired of {offers} offers</div>
              <div class="to-sub2">{interviews} interviews in flight</div></div>
            </div>
          </div>
        </div>

        <div class="to-grid2">
          <div class="to-card">
            <div class="to-cardhead"><div><div class="to-h">Approvals waiting</div>
              <div class="to-sub2">{len(pending)} decisions reserved for humans</div></div></div>
            <table class="to-table">{approval_rows}</table>
          </div>
          <div class="to-card">
            <div class="to-cardhead"><div><div class="to-h">Recent runs</div>
              <div class="to-sub2">Durable orchestration, newest first</div></div></div>
            <table class="to-table">{run_rows}</table>
          </div>
        </div>
        """
            )
        ),
        unsafe_allow_html=True,
    )

    with st.expander("Live sources"):
        for row in connectors:
            st.caption(
                f"{row['display_name']} · {row['mode']} · {'enabled' if row['enabled'] else 'off'}"
                + (f" · last test {row.get('last_test_status')}" if row.get('last_test_status') else "")
            )


def page_requisitions() -> None:
    st.title("Requisitions")
    with st.expander("New requirement", expanded=False):
        with st.form("new_req"):
            title = st.text_input("Title", "Senior Java Engineer")
            client = st.text_input("Client", "TalentOrigin")
            location = st.text_input("Location", "Hyderabad")
            description = st.text_area(
                "Requirement",
                "Senior Java engineer for a BFSI platform in Hyderabad.\n"
                "Must have: Java, Spring Boot, AWS, SQL. 5-8 years.\nPreferred: Kafka, Docker.",
                height=140,
            )
            col1, col2, col3 = st.columns(3)
            min_years = col1.number_input("Min experience", 0.0, 30.0, 5.0, 0.5)
            max_years = col2.number_input("Max experience", 0.0, 40.0, 8.0, 0.5)
            positions = col3.number_input("Positions", 1, 50, 2)
            created = st.form_submit_button("Create", type="primary")
        if created:
            req = api(
                "POST",
                "/requisitions",
                token=token(),
                body={
                    "title": title,
                    "client": client,
                    "description": description,
                    "location": location,
                    "min_experience": min_years,
                    "max_experience": max_years,
                    "positions": int(positions),
                },
            )
            st.success(f"Created {req['id']}")
            st.rerun()

    items = api("GET", "/requisitions", token=token()).get("items", [])
    if not items:
        st.info("No requisitions yet.")
        return
    labels = {f"{row['title']} · {row['status']} · {row['id']}": row for row in items}
    choice = st.selectbox("Requisition", list(labels))
    req = labels[choice]
    detail = api("GET", f"/requisitions/{req['id']}", token=token())
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Status", detail["requisition"]["status"])
    c2.metric("Sourced", len(detail["applications"]))
    c3.metric("Shortlisted", sum(1 for app in detail["applications"] if app.get("shortlisted")))
    c4.metric("Hired", sum(1 for app in detail["applications"] if app["stage"] == "hired"))

    action, note = st.columns([1, 3])
    if action.button("Launch pipeline", type="primary", disabled=detail["requisition"]["status"] != "draft"):
        api("POST", f"/requisitions/{req['id']}/launch", token=token())
        st.rerun()
    note.caption(f"Source mix: {detail.get('sourcing') or '—'}")

    if detail["applications"]:
        st.dataframe(
            [
                {
                    "Candidate": app["candidate"]["full_name"],
                    "Stage": app["stage"],
                    "Score": round(app.get("match_score") or 0, 1),
                    "Title": app["candidate"].get("current_title", ""),
                    "Location": app["candidate"].get("location", ""),
                }
                for app in detail["applications"]
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No candidates yet. Launch the pipeline or import a CSV in Job boards.")


def page_approvals() -> None:
    st.title("HITL inbox")
    items = api("GET", "/approvals?status=pending", token=token()).get("items", [])
    if not items:
        st.success("Nothing waiting.")
        return
    for approval in items:
        with st.container(border=True):
            st.subheader(approval["title"])
            st.caption(
                f"{approval.get('subject_label') or approval['kind']} · role {approval['required_role']} "
                f"· due {approval.get('due_at') or '—'}"
            )
            decision: dict = {}
            if approval["kind"] == "shortlist_approval":
                candidates = approval["payload"].get("candidates") or []
                options = {
                    f"{c['name']} · {round(c.get('score') or 0, 1)}": c["application_id"]
                    for c in candidates
                }
                picked = st.multiselect("Select candidates", list(options), key=f"pick_{approval['id']}")
                decision = {"selected": [options[label] for label in picked]}
            note = st.text_input("Note", key=f"note_{approval['id']}")
            col1, col2 = st.columns([1, 1])
            if col1.button("Approve", type="primary", key=f"ok_{approval['id']}"):
                api(
                    "POST",
                    f"/approvals/{approval['id']}/decide",
                    token=token(),
                    body={"approved": True, "note": note, "decision": decision},
                )
                st.rerun()
            if col2.button("Reject", key=f"no_{approval['id']}"):
                api(
                    "POST",
                    f"/approvals/{approval['id']}/decide",
                    token=token(),
                    body={"approved": False, "note": note or "rejected", "decision": {}},
                )
                st.rerun()


def page_candidates() -> None:
    st.title("Candidates")
    stage = st.selectbox("Stage", ["", "sourced", "screened", "approved", "contacted", "interview", "offer", "hired"])
    query = st.text_input("Search")
    params = "?limit=200"
    if stage:
        params += f"&stage={stage}"
    if query:
        params += f"&q={query}"
    data = api("GET", f"/candidates{params}", token=token())
    st.caption(f"{data.get('total', 0)} candidates")
    rows = data.get("items", [])
    if rows:
        st.dataframe(
            [
                {
                    "Name": row["candidate"]["full_name"],
                    "Stage": row["stage"],
                    "Score": round(row.get("match_score") or 0, 1),
                    "Title": row["candidate"].get("current_title", ""),
                    "Location": row["candidate"].get("location", ""),
                    "Requisition": row.get("requisition_title", ""),
                }
                for row in rows
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No candidates match.")


def page_boards() -> None:
    st.title("Job boards")
    connectors = api("GET", "/sourcing/connectors", token=token())["items"]
    st.dataframe(
        [
            {
                "Connector": row["display_name"],
                "Mode": row["mode"],
                "Enabled": row["enabled"],
                "Configured": row["configured"],
                "Used today": row["used_today"],
                "Last test": row.get("last_test_status"),
            }
            for row in connectors
        ],
        use_container_width=True,
        hide_index=True,
    )

    hn = next((row for row in connectors if row["key"] == "hn"), None)
    if hn:
        st.subheader("Hacker News — live")
        st.caption(
            "Free public 'Who wants to be hired?' thread via the Algolia HN API. "
            "Only top-level posts with an email are imported, with provenance."
        )
        if st.button("Test connection", type="primary"):
            result = api("POST", "/sourcing/connectors/hn/test", token=token())
            if result["ok"]:
                st.success(f"OK · {result['profiles_found']} profiles · {result['latency_ms']} ms")
                for check in result.get("checks", []):
                    st.caption(f"{check['status']} · {check['name']}: {check['detail']}")
            else:
                st.error(result.get("error") or "Test failed")

    st.subheader("Manual / CSV pool")
    st.caption(
        "Headers: name, email, phone, location, title, employer, experience, notice_days, skills, domains, resume_text"
    )
    upload = st.file_uploader("Upload candidate CSV", type=["csv"])
    if upload is not None:
        text = upload.getvalue().decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(text)))
        st.write(f"{len(rows)} rows parsed")
        if rows:
            st.dataframe(rows[:5], use_container_width=True, hide_index=True)
        if st.button("Import to talent pool", type="primary", disabled=not rows):
            result = api("POST", "/sourcing/pool/import", token=token(), body={"rows": rows})
            st.success(
                f"Imported {result['imported']}, updated {result['updated']}, "
                f"skipped {result['skipped']}. Pool size {result['pool_size']}."
            )


def page_runs() -> None:
    st.title("Workflows")
    status = st.selectbox("Status", ["", "running", "waiting_approval", "waiting_signal", "failed", "completed"])
    params = f"?status={status}" if status else ""
    runs = api("GET", f"/workflows/runs{params}", token=token()).get("items", [])
    if runs:
        st.dataframe(
            [
                {
                    "Run": run["id"],
                    "Workflow": run["definition_key"],
                    "Status": run["status"],
                    "Node": run.get("current_node") or "",
                    "Subject": (run.get("subject") or {}).get("label", ""),
                    "Updated": fmt_day(run.get("created_at")),
                }
                for run in runs
            ],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No runs.")


# --------------------------------------------------------------------------- shell
st.set_page_config(page_title="TalentOrigin", page_icon="TO", layout="wide")

st.markdown(
    """
    <style>
      :root { --accent:#6d5efc; --accent2:#ff5fa2; --violet:#a78bfa; --ink:#161b2e; --muted:#6b7488; --line:#e8e6f6; }
      .stApp {
        background:
          radial-gradient(900px 520px at 0% -10%, #ece8ff, transparent 58%),
          radial-gradient(760px 420px at 100% -5%, #ffe8f3, transparent 55%),
          #f5f6fd;
      }
      header[data-testid="stHeader"], #MainMenu, footer, [data-testid="stToolbar"],
      [data-testid="stDecoration"], [data-testid="stStatusWidget"],
      [data-testid="stAppDeployButton"], .stDeployButton, [data-testid="manage-app-button"] { display:none !important; }
      .block-container { padding: 26px 34px 70px; max-width: 1380px; }
      [data-testid="stSidebar"] {
        background: linear-gradient(180deg,#ffffff,#f8f6ff);
        border-right: 1px solid #ece9f9; min-width: 252px;
      }
      [data-testid="stSidebar"] > div:first-child { padding-top: 16px; }
      h1 { font-weight: 750; letter-spacing:-.04em; font-size:42px; line-height:1.05; color:var(--ink); }
      h2 { font-weight: 700; letter-spacing:-.03em; color:var(--ink); }
      h3 { font-weight: 650; letter-spacing:-.02em; }
      p, label, .stMarkdown { color: var(--ink); }

      /* nav pills */
      [data-testid="stSidebar"] div[role="radiogroup"] { gap: 4px; }
      [data-testid="stSidebar"] div[role="radiogroup"] label {
        padding: 9px 12px; border-radius: 12px; font-size: 13.5px; font-weight: 550;
        color: #5f6a83; transition: 120ms ease; border: 0;
      }
      [data-testid="stSidebar"] div[role="radiogroup"] label:hover { background:#f1eefc; color:var(--ink); }
      [data-testid="stSidebar"] div[role="radiogroup"] label > div > div:first-child { display:none; }
      [data-testid="stSidebar"] div[role="radiogroup"] label[data-selected="true"] p { color:#fff !important; }
      [data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) {
        background: linear-gradient(120deg,#6d5efc,#b44be8);
        color: #fff; box-shadow: 0 12px 24px -16px rgba(109,94,252,.95);
      }

      /* buttons + inputs */
      .stButton > button {
        border-radius: 11px; border: 1px solid var(--line); background: #fff;
        color: var(--ink); font-weight: 600; padding: 8px 14px; box-shadow:none;
      }
      .stButton > button:hover { border-color:#cfc7f2; background:#faf9ff; }
      .stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {
        background: linear-gradient(120deg,#6d5efc,#b44be8); color:#fff; border:0;
        box-shadow: 0 14px 24px -18px rgba(109,94,252,.9);
      }
      .stTextInput input, .stTextArea textarea, .stNumberInput input, .stSelectbox div[data-baseweb="select"] > div {
        border-radius: 10px !important; border-color: var(--line) !important; background:#fff !important;
      }
      .stTextInput input:focus, .stTextArea textarea:focus { border-color:#b9aefc !important; box-shadow:0 0 0 3px rgba(109,94,252,.12); }
      div[data-testid="stForm"] { background:#fff; border:1px solid var(--line); border-radius:18px; padding:18px; }

      /* html components */
      .to-brand { display:flex; align-items:center; gap:10px; padding: 2px 2px 12px; }
      .to-mark { width:36px; height:36px; border-radius:11px; display:grid; place-items:center;
        background:linear-gradient(135deg,#6d5efc,#b44be8 55%,#ff5fa2); color:#fff; font-weight:800; font-size:13px; }
      .to-name { font-weight:700; font-size:14px; letter-spacing:-.02em; color:var(--ink); line-height:1.1; }
      .to-sub { font-size:9.5px; letter-spacing:.16em; text-transform:uppercase; color:#8b95ab; }
      .to-profile { display:flex; align-items:center; gap:11px; padding:11px 12px; border-radius:16px;
        background:linear-gradient(135deg,rgba(109,94,252,.12),rgba(255,95,162,.08));
        border:1px solid #ece9f9; margin: 0 0 14px; }
      .to-ava { width:42px; height:42px; border-radius:14px; display:grid; place-items:center; color:#fff;
        font-weight:800; font-size:13px; background:linear-gradient(135deg,#6d5efc,#b44be8 55%,#ff5fa2); }
      .to-pname { font-weight:650; font-size:13px; color:var(--ink); }
      .to-prole { font-size:10.5px; color:#8b95ab; }

      .to-kpis { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:16px; margin:18px 0 18px; }
      .to-kpi { position:relative; overflow:hidden; background:#fff; border:1px solid var(--line);
        border-radius:18px; padding:17px 18px; box-shadow:0 24px 44px -38px rgba(40,45,90,.55); }
      .to-kpi:before { content:""; position:absolute; right:-36px; top:-42px; width:120px; height:120px;
        border-radius:50%; background:linear-gradient(135deg,rgba(109,94,252,.16),transparent 70%); }
      .to-ktop { display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; }
      .to-kicon { width:35px; height:35px; border-radius:12px; display:grid; place-items:center; font-size:15px;
        background:rgba(109,94,252,.12); color:#6d5efc; }
      .to-kpi.pink .to-kicon { background:rgba(255,95,162,.14); color:#ef4d93; }
      .to-kpi.violet .to-kicon { background:rgba(167,139,250,.16); color:#8b5cf6; }
      .to-kpi.mint .to-kicon { background:rgba(52,195,143,.14); color:#18a06e; }
      .to-klabel { font-size:10px; letter-spacing:.14em; text-transform:uppercase; color:#8b95ab; font-weight:700; }
      .to-kval { font-size:30px; font-weight:750; letter-spacing:-.04em; color:var(--ink); line-height:1.05; }
      .to-kfoot { font-size:11px; color:#6b7488; margin-top:3px; }
      .to-chip { font-size:10px; font-weight:700; border-radius:99px; padding:3px 8px; background:#f1effc; color:#6d5efc; }
      .to-chip.ok { background:rgba(52,195,143,.14); color:#127a58; }
      .to-chip.warn { background:rgba(239,177,85,.16); color:#8a5a10; }

      .to-grid2 { display:grid; grid-template-columns:1.6fr .9fr; gap:16px; align-items:stretch; margin-bottom:16px; }
      .to-grid3 { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:16px; margin-bottom:16px; }
      .to-card { background:#fff; border:1px solid var(--line); border-radius:18px; padding:18px;
        box-shadow:0 24px 44px -40px rgba(40,45,90,.5); }
      .to-card.chart { background:linear-gradient(155deg,#eef0ff 0%,#fdf3fa 62%,#ffffff 100%); }
      .to-card.spot { background:linear-gradient(150deg,#7b5cf6 0%,#b44be8 52%,#ff5fa2 100%);
        border:0; color:#fff; box-shadow:0 30px 60px -38px rgba(123,92,246,.9); }
      .to-card.spot .to-klabel, .to-card.spot .to-kfoot { color:rgba(255,255,255,.75); }
      .to-cardhead { display:flex; justify-content:space-between; align-items:flex-start; gap:10px; margin-bottom:8px; }
      .to-title { font-size:12px; color:#6b7488; font-weight:600; }
      .to-h { font-size:19px; font-weight:700; letter-spacing:-.03em; color:var(--ink); margin:0; }
      .to-h.white { color:#fff; }
      .to-sub2 { font-size:11px; color:#8b95ab; }
      .to-spotrow { display:flex; align-items:center; gap:10px; background:rgba(255,255,255,.15);
        border:1px solid rgba(255,255,255,.16); border-radius:13px; padding:9px 10px; margin-top:8px; }
      .to-spoticon { width:28px; height:28px; border-radius:50%; display:grid; place-items:center;
        background:rgba(255,255,255,.22); font-size:12px; }
      .to-spott { font-size:12px; font-weight:650; color:#fff; }
      .to-spotm { font-size:10px; color:rgba(255,255,255,.75); }

      .to-legend { display:flex; gap:24px; margin-top:8px; flex-wrap:wrap; }
      .to-legdot { width:8px; height:8px; border-radius:50%; display:inline-block; margin-right:6px; }
      .to-legn { font-size:17px; font-weight:750; color:var(--ink); letter-spacing:-.02em; }
      .to-legl { font-size:10px; color:#8b95ab; }

      .to-funnel { display:flex; flex-direction:column; gap:9px; margin-top:6px; }
      .to-frow { display:grid; grid-template-columns:110px 1fr 40px; align-items:center; gap:10px; font-size:11.5px; }
      .to-ftrack { height:24px; border-radius:9px; background:#f1f2fb; overflow:hidden; }
      .to-ffill { height:100%; border-radius:9px; }
      .to-fnum { text-align:right; font-variant-numeric:tabular-nums; color:#6b7488; }

      .to-table { width:100%; border-collapse:collapse; }
      .to-table th { text-align:left; font-size:9.5px; letter-spacing:.12em; text-transform:uppercase;
        color:#8b95ab; padding:9px 8px; border-bottom:1px solid #eef0fa; font-weight:650; }
      .to-table td { padding:10px 8px; border-bottom:1px solid #f2f3fb; font-size:12px; color:var(--ink); }
      .to-table tr:last-child td { border-bottom:0; }
      .to-ava-sm { width:30px; height:30px; border-radius:50%; display:grid; place-items:center;
        background:rgba(109,94,252,.12); color:#6d5efc; font-size:10px; font-weight:750; }
      @media (max-width:1100px) {
        .to-kpis { grid-template-columns:repeat(2,minmax(0,1fr)); }
        .to-grid2, .to-grid3 { grid-template-columns:1fr; }
      }
      @media (max-width:700px) { .to-kpis { grid-template-columns:1fr; } h1 { font-size:32px; } }
    </style>
    """,
    unsafe_allow_html=True,
)

ACCESS_CODE = _secret("ACCESS_CODE", "")
if ACCESS_CODE and not st.session_state.get("access_ok"):
    st.markdown("### TalentOrigin")
    st.caption("Private preview — enter the access code shared with you.")
    code = st.text_input("Access code", type="password")
    if st.button("Enter", type="primary"):
        if code == ACCESS_CODE:
            st.session_state.access_ok = True
            st.rerun()
        else:
            st.error("Incorrect code")
    st.stop()

with st.sidebar:
    st.markdown(
        '<div class="to-brand"><div class="to-mark">TO</div>'
        '<div><div class="to-name">TalentOrigin</div><div class="to-sub">Talent OS</div></div></div>',
        unsafe_allow_html=True,
    )
    require_login()
    user = st.session_state.get("user") or {}
    st.markdown(
        f"""<div class="to-profile"><div class="to-ava">{_initials(user.get('name', ''))}</div>
        <div><div class="to-pname">{_esc(user.get('name', '—'))}</div>
        <div class="to-prole">{_esc(user.get('designation') or 'Member')}</div></div></div>""",
        unsafe_allow_html=True,
    )
    page = st.radio(
        "Navigate",
        ["Talent Intelligence Hub", "Requisitions", "Approvals", "Candidates", "Job boards", "Workflows"],
        label_visibility="collapsed",
    )
    st.divider()
    st.caption("Live sourcing · HN + CSV")
    if st.button("Sign out"):
        st.session_state.token = ""
        st.rerun()

if page == "Talent Intelligence Hub":
    page_hub()
elif page == "Requisitions":
    page_requisitions()
elif page == "Approvals":
    page_approvals()
elif page == "Candidates":
    page_candidates()
elif page == "Job boards":
    page_boards()
else:
    page_runs()
