import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { initials } from "../lib/format";

const NAV = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/requisitions", label: "Requisitions" },
  { to: "/candidates", label: "Candidates" },
  { to: "/approvals", label: "HITL Inbox", count: true },
  { to: "/sourcing", label: "Sourcing Hub" },
  { to: "/workflows", label: "Agent Runs" },
  { to: "/analytics", label: "Analytics" },
  { to: "/admin", label: "Administration" },
];

export function Layout() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const [pending, setPending] = useState(0);
  const [env, setEnv] = useState<string>("dev");

  useEffect(() => {
    let cancelled = false;
    const load = () => {
      api
        .approvals("pending")
        .then((result) => !cancelled && setPending(result.items.length))
        .catch((err) => {
          if (err instanceof ApiError && err.status === 401) return;
        });
    };
    load();
    const timer = window.setInterval(load, 15000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [location.pathname]);

  useEffect(() => {
    api
      .meta()
      .then((meta) => setEnv(meta.env))
      .catch(() => undefined);
  }, []);

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">HA</div>
          <div>
            <div className="brand-name">Hiring Agents</div>
            <div className="brand-sub">Talent OS</div>
          </div>
        </div>

        <nav className="nav">
          <div className="nav-label">Workspace</div>
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
            >
              <span className="dot" />
              <span>{item.label}</span>
              {item.count && pending > 0 && <span className="nav-count">{pending}</span>}
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-foot">
          <div className="row small" style={{ padding: "0 8px 10px" }}>
            <span className="badge ok" title="Integrations are simulated — no external calls">
              <span className="pip" /> {env === "prod" ? "Live" : "Simulated"}
            </span>
            <span className="tiny muted-2 right">v0.1</span>
          </div>
          <div className="user-chip">
            <div className="avatar">{initials(user?.name)}</div>
            <div style={{ minWidth: 0, flex: 1 }}>
              <div className="user-name" style={{ overflow: "hidden", textOverflow: "ellipsis" }}>
                {user?.name ?? "—"}
              </div>
              <div className="user-role">{user?.roles?.[0]?.replace(/_/g, " ")}</div>
            </div>
            <button className="btn sm ghost" onClick={logout} title="Sign out">
              ⎋
            </button>
          </div>
        </div>
      </aside>

      <main className="main">
        <Outlet />
      </main>
    </div>
  );
}

export function PageHead({
  title,
  sub,
  crumb,
  actions,
}: {
  title: string;
  sub?: string;
  crumb?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="page-head">
      <div>
        {crumb && <div className="crumb">{crumb}</div>}
        <h1>{title}</h1>
        {sub && <p className="page-sub">{sub}</p>}
      </div>
      {actions && <div className="row">{actions}</div>}
    </div>
  );
}

export function TopBar({ left }: { left?: React.ReactNode }) {
  return <div className="topbar">{left}</div>;
}
