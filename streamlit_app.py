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
def page_hub() -> None:
    st.title("Talent Intelligence Hub")
    st.caption("Live sourcing, gates and pipeline health from the same event stream the agents write.")
    data = api("GET", "/analytics/summary", token=token())
    pending = api("GET", "/approvals?status=pending", token=token()).get("items", [])
    runs = api("GET", "/workflows/runs", token=token()).get("items", [])
    sources = {row["key"]: row for row in api("GET", "/sourcing/connectors", token=token())["items"]}

    open_reqs = sum(
        data["requisitions"].get(key, 0)
        for key in ("draft", "pending_approval", "sourcing", "shortlisting", "approved", "outreach")
    )
    sourced = data["funnel"][0]["count"] if data.get("funnel") else 0
    shortlisted = data["funnel"][2]["count"] if len(data.get("funnel", [])) > 2 else 0
    hires = data.get("stages", {}).get("hired", 0)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Open requisitions", open_reqs)
    c2.metric("Candidates sourced", sourced)
    c3.metric("Shortlisted", shortlisted)
    c4.metric("Hired", hires)

    left, right = st.columns([1.6, 1])
    with left:
        st.subheader("Funnel")
        for row in data.get("funnel", []):
            total = max(1, data["funnel"][0]["count"] if data.get("funnel") else 1)
            st.progress(min(1.0, row["count"] / total), text=f"{row['stage'].title()} · {row['count']}")
        st.subheader("Recent runs")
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
                    for run in runs[:12]
                ],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("No runs yet — launch a requisition.")

    with right:
        st.subheader("Needs attention")
        if pending:
            for approval in pending[:5]:
                st.warning(f"{approval['title']} · {approval.get('subject_label') or approval['kind']}")
        else:
            st.success("Nothing waiting — agents are inside policy.")
        st.subheader("Sources")
        for key, row in sources.items():
            state = "enabled" if row["enabled"] else "off"
            st.caption(
                f"**{key}** · {row['mode']} · {state}"
                + (f" · last test {row['last_test_status']}" if row.get("last_test_status") else "")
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
      .block-container { padding-top: 2rem; max-width: 1300px; }
      [data-testid="stSidebar"] { background: linear-gradient(180deg,#ffffff,#f6f4ff); border-right:1px solid #ece8fa; }
      h1, h2, h3 { letter-spacing: -0.03em; }
      div[data-testid="stMetric"] { background:#fff; border:1px solid #e8e5f7; border-radius:16px; padding:14px; box-shadow:0 12px 30px -28px rgba(50,40,120,.5); }
      .to-brand { display:flex; align-items:center; gap:10px; margin-bottom:6px; }
      .to-mark { width:34px; height:34px; border-radius:11px; display:grid; place-items:center;
        background:linear-gradient(135deg,#6d5efc,#b44be8 55%,#ff5fa2); color:#fff; font-weight:800; font-size:13px; }
      .to-sub { font-size:10px; letter-spacing:.16em; text-transform:uppercase; color:#8b90a8; }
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
        '<div class="to-brand"><div class="to-mark">TO</div><div><b>TalentOrigin</b>'
        '<div class="to-sub">Talent OS</div></div></div>',
        unsafe_allow_html=True,
    )
    require_login()
    user = st.session_state.get("user") or {}
    st.caption(f"{user.get('name', '')} · {user.get('designation', '')}")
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
