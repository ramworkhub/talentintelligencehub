import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, type Requisition } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { dateTime, timeAgo } from "../lib/format";
import { Card, Empty, Loading, Modal, StatusBadge, useToast } from "../components/ui";
import { PageHead } from "../components/Layout";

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

  return (
    <>
      <div className="topbar">
        <div className="crumb">Workspace / Requisitions</div>
        <div className="right">
          <button className="btn sm primary" onClick={() => setCreating(true)}>
            + New requirement
          </button>
        </div>
      </div>
      <div className="content">
        <PageHead
          title="Requisitions"
          sub="A requirement is the entry point for the whole agent pipeline. Launch it and the orchestrator takes over from JD drafting to candidate outreach."
        />

        <div className="row wrap">
          {STATUS_FILTERS.map((filter) => (
            <button
              key={filter.key}
              className={`btn sm ${status === filter.key ? "primary" : "ghost"}`}
              onClick={() => setStatus(filter.key)}
            >
              {filter.label}
            </button>
          ))}
          <input
            className="input"
            style={{ maxWidth: 260, marginLeft: "auto" }}
            placeholder="Search title…"
            value={q}
            onChange={(event) => setQ(event.target.value)}
          />
        </div>

        {list.loading && !list.data ? (
          <Loading />
        ) : list.error ? (
          <Card><Empty>{list.error}</Empty></Card>
        ) : (
          <Card bodyClass="tight">
            {list.data!.items.length === 0 ? (
              <Empty>No requisitions match. Create one to start the pipeline.</Empty>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Role</th>
                    <th>Client</th>
                    <th>Location</th>
                    <th>Experience</th>
                    <th>Sourced</th>
                    <th>Status</th>
                    <th>Created</th>
                  </tr>
                </thead>
                <tbody>
                  {list.data!.items.map((req) => (
                    <RequisitionRow key={req.id} req={req} />
                  ))}
                </tbody>
              </table>
            )}
          </Card>
        )}
      </div>

      <NewRequisition
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={() => {
          list.reload();
          toast.show("Requisition created as draft");
        }}
      />
      {toast.node}
    </>
  );
}

function RequisitionRow({ req }: { req: Requisition }) {
  const navigate = useNavigate();
  const counts = req.counts ?? {};
  const sourced = req.sourced ?? Object.values(counts).reduce((sum, value) => sum + value, 0);
  return (
    <tr className="clickable" onClick={() => navigate(`/requisitions/${req.id}`)}>
      <td>
        <div style={{ fontWeight: 600 }}>{req.title}</div>
        <div className="tiny muted-2 mono">{req.id}</div>
      </td>
      <td className="muted">{req.client || "—"}</td>
      <td className="muted">
        {req.location} <span className="tiny muted-2">· {req.work_mode}</span>
      </td>
      <td className="mono">{req.min_experience}–{req.max_experience}y</td>
      <td>
        <div className="row" style={{ gap: 8 }}>
          <span className="mono">{sourced}</span>
          {sourced > 0 && (
            <span className="tiny muted-2">
              {counts.interview ? `${counts.interview} in interview` : `${counts.screened ?? 0} screened`}
            </span>
          )}
        </div>
      </td>
      <td><StatusBadge status={req.status} /></td>
      <td className="muted-2 tiny">{timeAgo(req.created_at)}</td>
    </tr>
  );
}

const JP = `We are hiring a Senior Java Full Stack Developer for a BFSI client in Hyderabad.

Required (must have):
- 5-8 years of hands-on Java development
- Spring Boot and Microservices in production
- AWS experience
- Strong SQL and REST API design

Preferred: Kafka, Docker, Kubernetes, banking domain exposure.
Notice period up to 60 days.`;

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
          <input
            className="input"
            type="number"
            value={form.min_experience}
            onChange={(e) => set("min_experience", Number(e.target.value))}
          />
        </div>
        <div className="field">
          <label>Max experience (years)</label>
          <input
            className="input"
            type="number"
            value={form.max_experience}
            onChange={(e) => set("max_experience", Number(e.target.value))}
          />
        </div>
        <div className="field">
          <label>Positions</label>
          <input
            className="input"
            type="number"
            value={form.positions}
            onChange={(e) => set("positions", Number(e.target.value))}
          />
        </div>
        <div className="field">
          <label>Notice preference (days)</label>
          <input
            className="input"
            type="number"
            value={form.notice_preference}
            onChange={(e) => set("notice_preference", Number(e.target.value))}
          />
        </div>
      </div>
      <div className="field">
        <label>Job description — the intake agent extracts skills, seniority and screening criteria</label>
        <textarea
          className="textarea"
          style={{ minHeight: 150 }}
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
