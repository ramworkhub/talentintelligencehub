import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { ALL_NAV, NAV_GROUPS, navLabel } from "../lib/navigation";
import { useTheme } from "../lib/theme";
import { initials, timeAgo } from "../lib/format";
import { Icon } from "./Icon";
import { CommandPalette } from "./CommandPalette";

export function Layout() {
  const { user, logout } = useAuth();
  const { mode, setMode, toggle } = useTheme();
  const location = useLocation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("hiring.nav.collapsed") === "1");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [bellOpen, setBellOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [pending, setPending] = useState(0);
  const [failed, setFailed] = useState(0);
  const [notifications, setNotifications] = useState<
    { id: string; title: string; meta: string; to: string; tone: string }[]
  >([]);

  const crumb = navLabel(location.pathname);

  useEffect(() => {
    localStorage.setItem("hiring.nav.collapsed", collapsed ? "1" : "0");
  }, [collapsed]);

  useEffect(() => {
    setMobileOpen(false);
    setBellOpen(false);
    setMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    let cancelled = false;
    const load = () => {
      Promise.all([api.approvals("pending"), api.runs({ status: "failed" })])
        .then(([approvals, runs]) => {
          if (cancelled) return;
          setPending(approvals.items.length);
          setFailed(runs.items.length);
          setNotifications([
            ...approvals.items.map((approval) => ({
              id: approval.id,
              title: approval.title,
              meta: `${approval.subject_label || approval.kind} · due ${timeAgo(approval.due_at)}`,
              to: "/approvals",
              tone: approval.status === "escalated" ? "bad" : "warn",
            })),
            ...runs.items.slice(0, 4).map((run) => ({
              id: run.id,
              title: `Run failed · ${run.definition_key.replace(/_/g, " ")}`,
              meta: run.error?.message ?? "needs operator attention",
              to: `/workflows/${run.id}`,
              tone: "bad",
            })),
          ]);
        })
        .catch(() => undefined);
    };
    load();
    const timer = window.setInterval(load, 20000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [location.pathname]);

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((value) => !value);
      } else if (
        event.key === "/" &&
        !["INPUT", "TEXTAREA", "SELECT"].includes((event.target as HTMLElement).tagName)
      ) {
        event.preventDefault();
        setPaletteOpen(true);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  const inboxCount = pending + failed;

  return (
    <div className={`shell ${collapsed ? "collapsed" : ""} ${mobileOpen ? "nav-open" : ""}`}>
      {mobileOpen && <div className="nav-scrim" onClick={() => setMobileOpen(false)} />}
      <aside className="sidebar">
        <div className="sidebar-top">
          <Link to="/" className="brand" style={{ padding: 0 }}>
            <div className="brand-mark">TO</div>
            <div className="brand-copy">
              <div className="brand-name">TalentOrigin</div>
              <div className="brand-sub">Talent OS</div>
            </div>
          </Link>

          <button
            className="sidebar-collapse"
            onClick={() => setCollapsed((value) => !value)}
            aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
            title={collapsed ? "Expand" : "Collapse"}
          >
            <Icon name={collapsed ? "chevronRight" : "chevronLeft"} size={13} />
          </button>
        </div>

        <div className="side-profile">
          <span className="ava lg">{initials(user?.name)}</span>
          <div className="who">
            <strong>{user?.name ?? "—"}</strong>
            <span>{user?.designation || user?.roles?.[0]?.replace(/_/g, " ") || "Member"}</span>
          </div>
        </div>

        <div className="sidebar-scroll">
          {NAV_GROUPS.map((group) => (
            <div className="nav-section" key={group.label}>
              <div className="nav-label">{group.label}</div>
              {group.items
                .filter(
                  (item) =>
                    !item.permission ||
                    user?.permissions.includes("*") ||
                    user?.permissions.includes(item.permission),
                )
                .map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
                  title={collapsed ? item.label : undefined}
                >
                  <Icon name={item.icon} className="nav-icon" />
                  <span className="nav-text">{item.label}</span>
                  {item.badge === "approvals" && pending > 0 && (
                    <span className="nav-count">{pending}</span>
                  )}
                </NavLink>
              ))}
            </div>
          ))}
        </div>

        <div className="sidebar-foot">
          <div className="theme-switch" role="group" aria-label="Colour theme">
            <button
              type="button"
              className={mode === "light" ? "on" : ""}
              aria-pressed={mode === "light"}
              onClick={() => setMode("light")}
              title="Light theme"
            >
              <Icon name="sun" size={13} />
              <span className="nav-text">Light</span>
            </button>
            <button
              type="button"
              className={mode === "dark" ? "on" : ""}
              aria-pressed={mode === "dark"}
              onClick={() => setMode("dark")}
              title="Dark theme"
            >
              <Icon name="moon" size={13} />
              <span className="nav-text">Dark</span>
            </button>
          </div>
          <div className="row small" style={{ padding: "10px 6px 8px" }}>
            <span className="badge ok" title="Hacker News and CSV sourcing are live; partner boards need credentials">
              <span className="pip" /> Live sourcing
            </span>
            <span className="tiny muted-2 right nav-text">v0.2</span>
          </div>

        </div>
      </aside>

      <main className="main">
        <div className="topbar">
          <button
            className="iconbtn mobile-only"
            onClick={() => setMobileOpen(true)}
            aria-label="Open navigation"
          >
            <Icon name="menu" size={16} />
          </button>

          <div className="crumb" style={{ minWidth: 0, whiteSpace: "nowrap" }}>
            <Link to="/" style={{ color: "inherit" }}>{crumb.parent}</Link>
            <span style={{ margin: "0 7px", opacity: 0.4 }}>/</span>
            <span style={{ color: "var(--text)" }}>{crumb.label}</span>
          </div>

          <button className="searchbtn" onClick={() => setPaletteOpen(true)} aria-label="Search">
            <Icon name="search" size={15} />
            <span className="search-label">Search candidates, roles, runs…</span>
            <span className="kbd">⌘K</span>
          </button>

          <div className="right row" style={{ gap: 8 }}>
            <div className="menu-wrap">
              <button
                className="iconbtn"
                onClick={() => {
                  setBellOpen((value) => !value);
                  setMenuOpen(false);
                }}
                aria-label={`Notifications${inboxCount ? `, ${inboxCount} pending` : ""}`}
              >
                <Icon name="bell" size={16} />
                {inboxCount > 0 && <span className="dot-badge">{inboxCount}</span>}
              </button>
              {bellOpen && (
                <>
                  <div style={{ position: "fixed", inset: 0, zIndex: 40 }} onClick={() => setBellOpen(false)} />
                  <div className="popover" style={{ zIndex: 41 }}>
                    <div className="popover-head">
                      <strong style={{ fontSize: 12.5 }}>Needs attention</strong>
                      <span className="tiny muted-2">{notifications.length} items</span>
                    </div>
                    <div className="popover-body">
                      {notifications.length === 0 && (
                        <div className="popover-empty">Nothing waiting. Agents are inside policy.</div>
                      )}
                      {notifications.map((item) => (
                        <div
                          key={item.id}
                          className="popover-item"
                          onClick={() => {
                            navigate(item.to);
                            setBellOpen(false);
                          }}
                        >
                          <span className={`badge ${item.tone}`} style={{ height: 18, marginTop: 2 }}>
                            <span className="pip" />
                          </span>
                          <div style={{ minWidth: 0 }}>
                            <div className="small" style={{ fontWeight: 550 }}>{item.title}</div>
                            <div className="tiny muted-2" style={{ marginTop: 2 }}>{item.meta}</div>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </>
              )}
            </div>

            <button
              className="iconbtn"
              onClick={toggle}
              aria-label={mode === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              title={mode === "dark" ? "Switch to light theme" : "Switch to dark theme"}
            >
              <Icon name={mode === "dark" ? "sun" : "moon"} size={16} />
            </button>

            <div className="menu-wrap">
              <button
                className="avatar"
                style={{ width: 34, height: 34, cursor: "pointer", border: "1px solid var(--border)" }}
                onClick={() => {
                  setMenuOpen((value) => !value);
                  setBellOpen(false);
                }}
                aria-label="Account menu"
              >
                {initials(user?.name)}
              </button>
              {menuOpen && (
                <>
                  <div style={{ position: "fixed", inset: 0, zIndex: 40 }} onClick={() => setMenuOpen(false)} />
                  <div className="popover" style={{ width: 260, zIndex: 41 }}>
                    <div style={{ padding: 13, borderBottom: "1px solid var(--border-soft)" }}>
                      <div style={{ fontWeight: 600 }}>{user?.name}</div>
                      <div className="tiny muted-2">{user?.designation}</div>
                      <div className="tiny muted-2">{user?.email}</div>
                      <div className="row wrap" style={{ gap: 4, marginTop: 7 }}>
                        {user?.roles.map((role) => (
                          <span key={role} className="badge">{role.replace(/_/g, " ")}</span>
                        ))}
                      </div>
                    </div>
                    <div className="popover-item" onClick={() => navigate("/admin")}>
                      <Icon name="settings" size={15} /> <span className="small">Workspace settings</span>
                    </div>
                    <div className="popover-item" onClick={logout}>
                      <Icon name="logout" size={15} /> <span className="small">Sign out</span>
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>

        <Outlet />
      </main>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
    </div>
  );
}

/** Legacy export kept while older screens migrate to PageHeader. */
export function PageHead({
  title,
  sub,
  crumb,
  actions,
}: {
  title: string;
  sub?: string;
  crumb?: string;
  actions?: ReactNode;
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

export { ALL_NAV };
