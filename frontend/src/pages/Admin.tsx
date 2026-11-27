import { useState } from "react";
import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, Tabs, useToast } from "../components/ui";
import { PageHead } from "../components/Layout";

const TABS = [
  { key: "flags", label: "Feature flags" },
  { key: "users", label: "Users & roles" },
  { key: "audit", label: "Audit log" },
];

export function Admin() {
  const [tab, setTab] = useState("flags");
  const toast = useToast();

  return (
    <>
      <div className="topbar">
        <div className="crumb">Workspace / Administration</div>
        <div className="right">
          <Badge tone="info">config-driven</Badge>
        </div>
      </div>
      <div className="content">
        <PageHead
          title="Administration"
          sub="Capabilities ship behind flags. A flag that is off means the agent must ask a human, and every override is attributed."
        />
        <Card bodyClass="tight">
          <Tabs tabs={TABS} active={tab} onChange={setTab} />
          <div style={{ paddingTop: 14 }}>
            {tab === "flags" && <FlagsPanel notify={toast.show} />}
            {tab === "users" && <UsersPanel />}
            {tab === "audit" && <AuditPanel />}
          </div>
        </Card>
      </div>
      {toast.node}
    </>
  );
}

function FlagsPanel({ notify }: { notify: (message: string, bad?: boolean) => void }) {
  const flags = useAsync(() => api.flags(), []);

  if (flags.loading && !flags.data) return <Loading />;
  if (!flags.data) return <Empty>{flags.error ?? "No flags"}</Empty>;

  const toggle = async (key: string, enabled: boolean) => {
    try {
      await api.setFlag(key, enabled);
      notify(`${key} → ${enabled ? "on" : "off"}`);
      flags.reload();
    } catch (err) {
      notify(err instanceof Error ? err.message : "Only platform admins can override flags", true);
    }
  };

  return (
    <div className="col" style={{ gap: 0 }}>
      {flags.data.items.map((flag) => (
        <div
          key={flag.key}
          className="row"
          style={{ padding: "12px 6px", borderBottom: "1px solid var(--border-soft)", gap: 12 }}
        >
          <div style={{ flex: 1, minWidth: 0 }}>
            <div className="row" style={{ gap: 8 }}>
              <span className="mono" style={{ fontSize: 12.5 }}>{flag.key}</span>
              {flag.tenant_override != null && <Badge tone="violet">tenant override</Badge>}
              {flag.enabled !== flag.config_default && <Badge tone="warn">differs from config</Badge>}
            </div>
            <div className="tiny muted-2" style={{ marginTop: 3 }}>
              {flag.description} · owner {flag.owner}
            </div>
          </div>
          <span className={`badge ${flag.enabled ? "ok" : ""}`}>{flag.enabled ? "on" : "off"}</span>
          <button className="btn sm" onClick={() => toggle(flag.key, !flag.enabled)}>
            {flag.enabled ? "Disable" : "Enable"}
          </button>
        </div>
      ))}
    </div>
  );
}

function UsersPanel() {
  const users = useAsync(() => api.users(), []);
  if (users.loading && !users.data) return <Loading />;
  if (!users.data) return <Empty>{users.error ?? "No users"}</Empty>;
  return (
    <table className="table">
      <thead>
        <tr>
          <th>Name</th>
          <th>Email</th>
          <th>Roles</th>
          <th>Last login</th>
        </tr>
      </thead>
      <tbody>
        {users.data.items.map((user: any) => (
          <tr key={user.id}>
            <td style={{ fontWeight: 550 }}>{user.name}</td>
            <td className="muted small">{user.email}</td>
            <td>
              <div className="row wrap" style={{ gap: 4 }}>
                {user.roles.map((role: string) => (
                  <Badge key={role} tone={role === "platform_admin" ? "violet" : role === "recruiter" ? "info" : ""}>
                    {role.replace(/_/g, " ")}
                  </Badge>
                ))}
              </div>
            </td>
            <td className="tiny muted-2">{user.last_login_at ? timeAgo(user.last_login_at) : "never"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function AuditPanel() {
  const audit = useAsync(() => api.audit(), []);
  if (audit.loading && !audit.data) return <Loading />;
  if (!audit.data) return <Empty>{audit.error ?? "No audit entries"}</Empty>;
  return (
    <table className="table">
      <thead>
        <tr>
          <th>When</th>
          <th>Action</th>
          <th>Entity</th>
          <th>Actor</th>
          <th>Before → After</th>
          <th>Trace</th>
        </tr>
      </thead>
      <tbody>
        {audit.data.items.map((entry: any) => (
          <tr key={entry.id}>
            <td className="tiny muted-2">{timeAgo(entry.created_at)}</td>
            <td className="small">{entry.action}</td>
            <td className="tiny muted-2 mono">
              {entry.entity_type}
              <div className="tiny muted-2">{entry.entity_id?.slice(-10)}</div>
            </td>
            <td className="tiny muted-2 mono">{entry.actor_id ?? "system"}</td>
            <td className="tiny muted-2 mono">
              {(entry.before_hash ?? "—").slice(0, 8)} → {(entry.after_hash ?? "—").slice(0, 8)}
            </td>
            <td className="tiny muted-2 mono">{entry.trace_id?.slice(0, 10) ?? "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
