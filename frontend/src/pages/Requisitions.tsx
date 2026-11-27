import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, type Requisition } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, Modal, StatusBadge, useToast } from "../components/ui";
import { EmptyState, FilterChips, PageHeader } from "../components/PageKit";

const STATUS_FILTERS = [
  { key: "", label: "All" },
  { key: "draft", label: "Draft" },
  { key: "pending_approval", label: "Awaiting approval" },
  { key: "sourcing", label: "Sourcing" },
  { key: "outreach", label: "Outreach" },
  { key: "closed", label: "Closed" },
];

export function Requisitions() {
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [creating, setCreating] = useState(false);
  const list = useAsync(() => api.requisitions({ status: status || undefined, q: q || undefined }), [status, q]);
  const toast = useToast();

  const items = list.data?.items ?? [];
  const filters = useMemo(
    () =>
      STATUS_FILTERS.map((filter) => ({
        ...filter,
        count: filter.key ? items.filter((item) => item.status === filter.key).length : items.length,
      })),
    [items],
  );
  const openPositions = items
    .filter((item) => item.status !== "closed")
    .reduce((sum, item) => sum + (item.positions ?? 0), 0);

  return (
    <div className="content">
      <PageHeader
        eyebrow="Hiring"
        title="Requisitions"
        description="A requirement is the entry point for the whole pipeline. Launch it once and the orchestrator drives JD drafting, sourcing, screening and outreach."
        actions={
          <>
            <Link className="btn sm" to="/simulation">▶ Simulate</Link>
            <button className="btn sm primary" onClick={() => setCreating(true)}>+ New requirement</button>
          </>
        }
      />

      <div className="toolbar" style={{ justifyContent: "space-between" }}>
        <FilterChips options={filters} value={status} onChange={setStatus} />
        <div className="row" style={{ gap: 8 }}>
          <span className="tiny muted-2">{openPositions} positions open</span>
          <input
            className="input"
            style={{ maxWidth: 240 }}
            placeholder="Search title, client, city…"
            value={q}
            onChange={(event) => setQ(event.target.value)}
            aria-label="Search requisitions"
          />
        </div>
      </div>

      {list.loading && !list.data ? (
        <Loading />
      ) : list.error ? (
        <Card><Empty>{list.error}</Empty></Card>
      ) : items.length === 0 ? (
        <Card>
          <EmptyState
            icon="briefcase"
            title={q || status ? "No requisitions match this filter" : "No requisitions yet"}
            body={
              q || status
                ? "Clear the filters, or create a new requirement to start a pipeline."
                : "Paste a job description; the intake agent extracts skills, seniority and screening criteria before a human approves the JD."
            }
            action={<button className="btn sm primary" onClick={() => setCreating(true)}>+ New requirement</button>}
          />
        </Card>
      ) : (
        <Card bodyClass="tight">
          <table className="table">
            <thead>
              <tr>
                <th>Role</th>
                <th>Client</th>
                <th>Location</th>
                <th>Experience</th>
                <th>Sourced</th>
                <th>Progress</th>
                <th>Status</th>
                <th>Updated</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {items.map((req) => (
                <RequisitionRow key={req.id} req={req} />
              ))}
            </tbody>
          </table>
        </Card>
      )}

      <NewRequisition
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={() => {
          list.reload();
          toast.show("Requisition created as a draft");
        }}
      />
      {toast.node}
    </div>
  );
}

function RequisitionRow({ req }: { req: Requisition }) {
  const navigate = useNavigate();
  const sourced = req.sourced ?? 0;
  const shortlisted = req.shortlisted ?? 0;
  const interviewing = req.interview ?? 0;
  return (
    <tr className="clickable" onClick={() => navigate(`/requisitions/${req.id}`)}>
      <td>
        <div style={{ fontWeight: 600 }}>{req.title}</div>
        <div className="tiny muted-2 mono">{req.id}</div>
      </td>
      <td className="muted small">{req.client || "Internal"}</td>
      <td className="muted small">
        {req.location} <span className="tiny muted-2">· {req.work_mode}</span>
      </td>
      <td className="mono">{req.min_experience}–{req.max_experience}y</td>
      <td className="mono">{sourced}</td>
      <td style={{ minWidth: 160 }}>
        <div className="row" style={{ gap: 6 }}>
          <Badge tone={shortlisted ? "ok" : ""}>{shortlisted} short</Badge>
          <Badge tone={interviewing ? "info" : ""}>{interviewing} int</Badge>
          {(req.offer ?? 0) > 0 && <Badge tone="violet">{req.offer} offer</Badge>}
        </div>
      </td>
      <td><StatusBadge status={req.status} /></td>
      <td className="tiny muted-2">{timeAgo(req.updated_at ?? req.created_at)}</td>
      <td className="right muted-2">›</td>
    </tr>
  );
}

const JP = `We are hiring a Senior Java Full Stack Developer for a BFSI client in Hyderabad.

Required (must have):
- 5-8 years of hands-on Java development
- Spring Boot and Microservices in production
- AWS experience
- Strong SQL and REST API design

Preferred (nice to have):
- Kafka, Docker, Kubernetes
- Banking / BFSI domain exposure

Notice period up to 60 days preferred.`;

function NewRequisition({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (req: Requisition) => void;
}) {
  const navigate = useNavigate();
  const [form, setForm] = useState({
    title: "Java Full Stack Developer",
    client: "NorthBank",
    location: "Hyderabad",
    work_mode: "hybrid",
    min_experience: 5,
    max_experience: 8,
    positions: 2,
    notice_preference: 60,
    description: JP,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const set = (key: string, value: string | number) =>
    setForm((current) => ({ ...current, [key]: value }));

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const created = await api.createRequisition(form);
      onCreated(created);
      onClose();
      navigate(`/requisitions/${created.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create requisition");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="New requirement"
      footer={
        <>
          <button className="btn ghost" onClick={onClose}>Cancel</button>
          <button className="btn primary" onClick={submit} disabled={busy || !form.title}>
            {busy ? "Creating…" : "Create draft"}
          </button>
        </>
      }
    >
      <div className="grid-2">
        <div className="field">
          <label>Job title</label>
          <input className="input" value={form.title} onChange={(e) => set("title", e.target.value)} />
        </div>
        <div className="field">
          <label>Client / business unit</label>
          <input className="input" value={form.client} onChange={(e) => set("client", e.target.value)} />
        </div>
        <div className="field">
          <label>Location</label>
          <input className="input" value={form.location} onChange={(e) => set("location", e.target.value)} />
        </div>
        <div className="field">
          <label>Work mode</label>
          <select className="select" value={form.work_mode} onChange={(e) => set("work_mode", e.target.value)}>
            <option value="hybrid">Hybrid</option>
            <option value="onsite">Onsite</option>
            <option value="remote">Remote</option>
          </select>
        </div>
        <div className="field">
          <label>Min experience (years)</label>
          <input className="input" type="number" value={form.min_experience} onChange={(e) => set("min_experience", Number(e.target.value))} />
        </div>
        <div className="field">
          <label>Max experience (years)</label>
          <input className="input" type="number" value={form.max_experience} onChange={(e) => set("max_experience", Number(e.target.value))} />
        </div>
        <div className="field">
          <label>Positions</label>
          <input className="input" type="number" value={form.positions} onChange={(e) => set("positions", Number(e.target.value))} />
        </div>
        <div className="field">
          <label>Notice preference (days)</label>
          <input className="input" type="number" value={form.notice_preference} onChange={(e) => set("notice_preference", Number(e.target.value))} />
        </div>
      </div>
      <div className="field">
        <label>Job description — the intake agent extracts skills, seniority and screening criteria</label>
        <textarea
          className="textarea"
          style={{ minHeight: 160 }}
          value={form.description}
          onChange={(e) => set("description", e.target.value)}
        />
      </div>
      {error && <div className="badge bad" style={{ padding: "8px 10px" }}>{error}</div>}
      <div className="tiny muted-2">
        Created as a draft. Launching starts intake → JD → hiring-manager approval → sourcing.
      </div>
    </Modal>
  );
}
