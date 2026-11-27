import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, Progress, StatusBadge } from "../components/ui";
import { PageHead } from "../components/Layout";

const STATUSES = ["", "running", "waiting_approval", "waiting_signal", "waiting_children", "completed", "failed", "cancelled"];
const DEFINITIONS = ["", "requisition_pipeline", "candidate_screening", "candidate_outreach", "offer_pipeline"];

export function Workflows() {
  const [status, setStatus] = useState("");
  const [definition, setDefinition] = useState("");
  const list = useAsync(() => api.runs({ status: status || undefined, definition: definition || undefined }), [status, definition]);
  const navigate = useNavigate();

  const counts = list.data?.counts ?? {};

  return (
    <>
      <div className="topbar">
        <div className="crumb">Workspace / Agent runs</div>
        <div className="right row">
          <button className="btn sm ghost" onClick={list.reload}>Refresh</button>
        </div>
      </div>
      <div className="content">
        <PageHead
          title="Orchestration runs"
          sub="Every run is durable state: pinned definition version, append-only events, idempotent steps. Kill the process and it resumes where it stopped."
        />

        <div className="grid-4">
          {(["running", "waiting_approval", "completed", "failed"] as const).map((key) => (
            <div className="card kpi" key={key}>
              <div className="kpi-label">{key.replace(/_/g, " ")}</div>
              <div className="kpi-value" style={{ fontSize: 24, color: key === "failed" && counts[key] ? "var(--bad)" : undefined }}>
                {counts[key] ?? 0}
              </div>
              <div className="kpi-foot">runs</div>
            </div>
          ))}
        </div>

        <div className="row wrap">
          {STATUSES.map((value) => (
            <button
              key={value || "all"}
              className={`btn sm ${status === value ? "primary" : "ghost"}`}
              onClick={() => setStatus(value)}
            >
              {value ? value.replace(/_/g, " ") : "All statuses"}
            </button>
          ))}
          <select
            className="select"
            style={{ maxWidth: 220, marginLeft: "auto" }}
            value={definition}
            onChange={(event) => setDefinition(event.target.value)}
          >
            {DEFINITIONS.map((value) => (
              <option key={value || "all"} value={value}>
                {value || "All workflows"}
              </option>
            ))}
          </select>
        </div>

        {list.loading && !list.data ? (
          <Loading />
        ) : (
          <Card bodyClass="tight">
            {list.error ? (
              <Empty>{list.error}</Empty>
            ) : (list.data?.items.length ?? 0) === 0 ? (
              <Empty>No runs match this filter.</Empty>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Workflow</th>
                    <th>Subject</th>
                    <th>Status</th>
                    <th>Node</th>
                    <th>Steps</th>
                    <th>Cost</th>
                    <th>Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {list.data!.items.map((run) => (
                    <tr key={run.id} className="clickable" onClick={() => navigate(`/workflows/${run.id}`)}>
                      <td>
                        <div style={{ fontWeight: 550 }}>{run.definition_key.replace(/_/g, " ")}</div>
                        <div className="tiny muted-2 mono">{run.id} · v{run.definition_version}</div>
                      </td>
                      <td className="small muted" style={{ maxWidth: 260 }}>
                        {run.subject?.label ?? run.subject_id}
                      </td>
                      <td><StatusBadge status={run.status} /></td>
                      <td className="mono tiny muted">{run.current_node}</td>
                      <td className="mono">{run.usage.steps ?? 0}</td>
                      <td className="mono">${(run.usage.cost_usd ?? 0).toFixed(3)}</td>
                      <td className="tiny muted-2">{timeAgo(run.finished_at ?? run.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
        )}
      </div>
    </>
  );
}
