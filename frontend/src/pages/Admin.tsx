import { useMemo, useState } from "react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useAsync } from "../lib/useAsync";
import { timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, Modal, Progress, Tabs, useToast } from "../components/ui";
import { EmptyState, PageHeader } from "../components/PageKit";

const TABS = [
  { key: "flags", label: "Feature flags" },
  { key: "users", label: "Users & roles" },
  { key: "connectors", label: "Connectors" },
  { key: "audit", label: "Audit log" },
];

const ROLES = ["recruiter", "ta_lead", "hiring_manager", "interviewer", "auditor", "platform_admin"];

export function Admin() {
  const [tab, setTab] = useState("flags");
  const toast = useToast();
  const { user } = useAuth();
  const canAdmin =
    user?.permissions.includes("*") || user?.permissions.includes("flag:read");

  if (!canAdmin) {
    return (
      <div className="content">
        <PageHeader
          eyebrow="Control"
          title="Administration"
          description="Workspace configuration is restricted to administrators and TA leads."
        />
        <Card>
          <EmptyState
            icon="shield"
            title="Admin access required"
            body="Your role can run the hiring pipeline but cannot change flags, connectors or users. Sign in as a platform admin or TA lead to review this area."
          />
        </Card>
      </div>
    );
  }

  return (
    <div className="content">
      <PageHeader
        eyebrow="Control"
        title="Administration"
        description="Capabilities ship behind flags; users are role-bound; every override is attributed. A flag that is off makes the agent ask a human instead."
        actions={<Badge tone="info">tenant: acme</Badge>}
      />
      <Card bodyClass="tight">
        <Tabs tabs={TABS} active={tab} onChange={setTab} />
        <div style={{ paddingTop: 14 }}>
          {tab === "flags" && <FlagsPanel notify={toast.show} />}
          {tab === "users" && <UsersPanel notify={toast.show} />}
          {tab === "connectors" && <ConnectorsPanel notify={toast.show} />}
          {tab === "audit" && <AuditPanel />}
        </div>
      </Card>
      {toast.node}
    </div>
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
      <p className="small muted" style={{ padding: "0 4px 10px" }}>
        Resolution order: config file → environment → per-tenant override. Env wins over config; a tenant override
        wins over both for that tenant only.
      </p>
      {flags.data.items.map((flag) => (
        <div key={flag.key} className="row" style={{ padding: "12px 6px", borderBottom: "1px solid var(--border-soft)", gap: 12 }}>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div className="row wrap" style={{ gap: 6 }}>
              <span className="mono" style={{ fontSize: 12.5 }}>{flag.key}</span>
              {flag.tenant_override != null && <Badge tone="violet">tenant override</Badge>}
              {flag.enabled !== flag.config_default && <Badge tone="warn">differs from config</Badge>}
            </div>
            <div className="tiny muted-2" style={{ marginTop: 3 }}>
              {flag.description} · owner {flag.owner}
            </div>
          </div>
          <span className={`badge ${flag.enabled ? "ok" : ""}`}>{flag.enabled ? "on" : "off"}</span>
          <button
            className={`switch ${flag.enabled ? "on" : ""}`}
            onClick={() => toggle(flag.key, !flag.enabled)}
            aria-label={`Toggle ${flag.key}`}
            aria-pressed={flag.enabled}
          />
        </div>
      ))}
    </div>
  );
}

function UsersPanel({ notify }: { notify: (message: string, bad?: boolean) => void }) {
  const users = useAsync(() => api.users(), []);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ email: "", full_name: "", role: "recruiter" });
  const [tempPassword, setTempPassword] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<any | null>(null);
  const [editRoles, setEditRoles] = useState<string[]>([]);
  const [editActive, setEditActive] = useState(true);
  const { user: me } = useAuth();

  if (users.loading && !users.data) return <Loading />;
  if (!users.data) return <Empty>{users.error ?? "No users"}</Empty>;

  const create = async () => {
    setBusy(true);
    try {
      const result = await api.createUser({ ...form, roles: [form.role] });
      setTempPassword(result.temporary_password);
      setForm({ email: "", full_name: "", role: "recruiter" });
      users.reload();
      notify("User created — share the temporary password once");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Could not create user", true);
    } finally {
      setBusy(false);
    }
  };

  const patch = async (id: string, body: { roles?: string[]; is_active?: boolean }) => {
    try {
      await api.updateUser(id, body);
      users.reload();
      notify("User updated");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Update failed", true);
    }
  };

  return (
    <>
      <div className="row" style={{ padding: "0 4px 10px" }}>
        <span className="small muted">{users.data.items.length} users in this tenant</span>
        <button className="btn sm primary right" onClick={() => { setCreating(true); setTempPassword(null); }}>
          + Add user
        </button>
      </div>
      <table className="table">
        <thead>
          <tr>
            <th>Name</th>
            <th>Email</th>
            <th>Roles</th>
            <th>Status</th>
            <th>Last login</th>
            <th />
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
              <td>
                <Badge tone={user.is_active ? "ok" : "bad"}>{user.is_active ? "active" : "disabled"}</Badge>
              </td>
              <td className="tiny muted-2">{user.last_login_at ? timeAgo(user.last_login_at) : "never"}</td>
              <td className="right">
                <button
                  className="btn sm ghost"
                  onClick={() => {
                    setEditing(user);
                    setEditRoles(user.roles);
                    setEditActive(user.is_active);
                  }}
                >
                  Manage
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <Modal
        open={creating}
        onClose={() => setCreating(false)}
        title="Add a user"
        footer={
          <>
            <button className="btn ghost" onClick={() => setCreating(false)}>Close</button>
            <button className="btn primary" onClick={create} disabled={busy || !form.email || !form.full_name}>
              {busy ? "Creating…" : "Create user"}
            </button>
          </>
        }
      >
        <div className="field">
          <label>Full name</label>
          <input className="input" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
        </div>
        <div className="field">
          <label>Work email</label>
          <input className="input" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        </div>
        <div className="field">
          <label>Initial role</label>
          <select className="select" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
            {ROLES.map((role) => (
              <option key={role} value={role}>{role.replace(/_/g, " ")}</option>
            ))}
          </select>
        </div>
        {tempPassword && (
          <div className="card" style={{ padding: 12, borderColor: "rgba(52,195,143,.4)" }}>
            <div className="tiny muted-2">Temporary password (shown once)</div>
            <div className="mono" style={{ marginTop: 4 }}>{tempPassword}</div>
          </div>
        )}
        <p className="tiny muted-2">Passwords are hashed with scrypt. Users can be disabled, never deleted, so the audit trail stays intact.</p>
      </Modal>

      <Modal
        open={editing !== null}
        onClose={() => setEditing(null)}
        title={editing ? `Manage ${editing.name}` : "Manage user"}
        footer={
          <>
            <button className="btn ghost" onClick={() => setEditing(null)}>Cancel</button>
            <button
              className="btn primary"
              onClick={async () => {
                if (!editing) return;
                await patch(editing.id, {
                  roles: editRoles,
                  is_active: editing.id === me?.id ? true : editActive,
                });
                setEditing(null);
              }}
            >
              Save changes
            </button>
          </>
        }
      >
        {editing && (
          <>
            <div className="tiny muted-2">{editing.email}</div>
            <div>
              <div className="kpi-label" style={{ marginBottom: 8 }}>Roles</div>
              <div className="col" style={{ gap: 6 }}>
                {ROLES.map((role) => (
                  <label key={role} className="row small" style={{ gap: 8, cursor: "pointer" }}>
                    <input
                      type="checkbox"
                      checked={editRoles.includes(role)}
                      disabled={editing.id === me?.id}
                      onChange={(event) =>
                        setEditRoles((current) =>
                          event.target.checked
                            ? [...current, role]
                            : current.filter((value) => value !== role),
                        )
                      }
                    />
                    <span style={{ textTransform: "capitalize" }}>{role.replace(/_/g, " ")}</span>
                    {role === "platform_admin" && <Badge tone="violet">full access</Badge>}
                  </label>
                ))}
              </div>
            </div>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div>
                <div className="small" style={{ fontWeight: 550 }}>Account active</div>
                <div className="tiny muted-2">
                  {editing.id === me?.id ? "You cannot deactivate your own account." : "Disabled users cannot sign in."}
                </div>
              </div>
              <button
                className={`switch ${editActive ? "on" : ""}`}
                disabled={editing.id === me?.id}
                onClick={() => setEditActive((value) => !value)}
                aria-label="Toggle account active"
              />
            </div>
          </>
        )}
      </Modal>
    </>
  );
}

function ConnectorsPanel({ notify }: { notify: (message: string, bad?: boolean) => void }) {
  const list = useAsync(() => api.connectors(), []);
  if (list.loading && !list.data) return <Loading />;
  if (!list.data) return <Empty>{list.error ?? "No connectors"}</Empty>;

  const toggle = async (key: string, enabled: boolean) => {
    try {
      await api.toggleConnector(key, enabled);
      notify(`${key} ${enabled ? "enabled" : "disabled"}`);
      list.reload();
    } catch (err) {
      notify(err instanceof Error ? err.message : "Could not update connector", true);
    }
  };

  return (
    <>
      <div className="row" style={{ padding: "0 4px 10px" }}>
        <span className="small muted">
          Estimated spend ${list.data.estimated_spend_usd.toFixed(2)} · {list.data.items.length} adapters
        </span>
      </div>
      <table className="table">
        <thead>
          <tr>
            <th>Connector</th>
            <th>Mode</th>
            <th>Quota today</th>
            <th>Cost / profile</th>
            <th>Last sync</th>
            <th>Enabled</th>
          </tr>
        </thead>
        <tbody>
          {list.data.items.map((connector) => (
            <tr key={connector.key}>
              <td>
                <div style={{ fontWeight: 550 }}>{connector.display_name}</div>
                <div className="tiny muted-2 mono">{connector.key}</div>
              </td>
              <td>
                <Badge tone={connector.mode === "live" ? "ok" : "info"}>{connector.mode}</Badge>
              </td>
              <td style={{ minWidth: 140 }}>
                <div className="row tiny muted-2" style={{ marginBottom: 3 }}>
                  <span>{connector.used_today} / {connector.quota_per_day}</span>
                </div>
                <Progress value={connector.quota_per_day ? (connector.used_today / connector.quota_per_day) * 100 : 0} />
              </td>
              <td className="mono">${connector.cost_per_profile.toFixed(2)}</td>
              <td className="tiny muted-2">{connector.last_sync_at ? timeAgo(connector.last_sync_at) : "never"}</td>
              <td>
                <button
                  className={`switch ${connector.enabled ? "on" : ""}`}
                  onClick={() => toggle(connector.key, !connector.enabled)}
                  aria-label={`Toggle ${connector.key}`}
                  aria-pressed={connector.enabled}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function AuditPanel() {
  const audit = useAsync(() => api.audit(), []);
  const [filter, setFilter] = useState("");
  const items = useMemo(() => {
    const term = filter.toLowerCase();
    return (audit.data?.items ?? []).filter((entry: any) => !term || entry.action.includes(term) || entry.entity_type.includes(term));
  }, [audit.data, filter]);

  if (audit.loading && !audit.data) return <Loading />;
  if (!audit.data) return <Empty>{audit.error ?? "No audit entries"}</Empty>;

  return (
    <>
      <div className="row" style={{ padding: "0 4px 10px" }}>
        <input className="input" style={{ maxWidth: 280 }} placeholder="Filter by action or entity…" value={filter} onChange={(event) => setFilter(event.target.value)} />
        <span className="tiny muted-2 right">{items.length} entries</span>
      </div>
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
          {items.map((entry: any) => (
            <tr key={entry.id}>
              <td className="tiny muted-2">{timeAgo(entry.created_at)}</td>
              <td className="small">{entry.action}</td>
              <td className="tiny muted-2 mono">
                {entry.entity_type}
                <div>{entry.entity_id?.slice(-10)}</div>
              </td>
              <td className="tiny muted-2 mono">{entry.actor_id ?? "system"}</td>
              <td className="tiny muted-2 mono">
                {(entry.before_hash ?? "—").slice(0, 8)} → {(entry.after_hash ?? "—").slice(0, 8)}
              </td>
              <td className="tiny muted-2 mono">{entry.trace_id?.slice(0, 10) ?? "—"}</td>
            </tr>
          ))}
          {items.length === 0 && (
            <tr><td colSpan={6}><EmptyState icon="file" title="No matching entries" body="Try a different action name." /></td></tr>
          )}
        </tbody>
      </table>
    </>
  );
}
