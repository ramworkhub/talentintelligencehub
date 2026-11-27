import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, StatusBadge, useToast } from "../components/ui";
import { PageHeader, StatCard } from "../components/PageKit";

const REPLIES = [
  ["Interested", "Thanks, I am interested. I can join in 30 days, current CTC is 22 LPA and I am looking for 28 LPA."],
  ["Negotiating", "Interested, but my notice period is 60 days and I would need 34 LPA to make the move."],
  ["Not interested", "Thanks for reaching out, but I am not looking for a change right now."],
];

export function Simulation() {
  const meta = useAsync(() => api.meta(), []);
  const requisitions = useAsync(() => api.requisitions(), []);
  const runs = useAsync(() => api.runs({}), []);
  const waiting = useAsync(() => api.conversations(), []);
  const [requisition, setRequisition] = useState("req_java_bfsi");
  const [shortlist, setShortlist] = useState(3);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<any>(null);
  const toast = useToast();

  const run = async () => {
    setBusy(true);
    try {
      const summary = await api.runScenario(requisition);
      setResult(summary);
      toast.show("Scenario completed — dashboard has fresh data");
      runs.reload();
      waiting.reload();
    } catch (err) {
      toast.show(err instanceof Error ? err.message : "Scenario failed", true);
    } finally {
      setBusy(false);
    }
  };

  const reply = async (applicationId: string, message: string) => {
    try {
      await api.simulateReply(applicationId, message);
      toast.show("Signal delivered — the run advanced");
      runs.reload();
      waiting.reload();
    } catch (err) {
      toast.show(err instanceof Error ? err.message : "Could not deliver reply", true);
    }
  };

  return (
    <div className="content">
      <PageHeader
        eyebrow="Automation"
        title="Simulation console"
        description="Exercise the full pipeline without any external account: sourcing, screening, outreach, replies, interviews and offers. Every run is the real engine, only the transport is simulated."
        actions={<Badge tone="violet">{meta.data?.simulation?.clock ?? "real"} clock · seed {meta.data?.simulation?.seed ?? "—"}</Badge>}
      />

      <div className="grid-4">
        <StatCard label="Runs" value={runs.data?.items.length ?? 0} foot="all definitions" />
        <StatCard label="Running" value={runs.data?.counts?.running ?? 0} foot="claimed by scheduler" />
        <StatCard label="Awaiting reply" value={waiting.data?.total ?? 0} foot="signal windows open" />
        <StatCard label="Seed" value={meta.data?.simulation?.seed ?? "—"} foot="deterministic corpus" />
      </div>

      <div className="grid-2" style={{ alignItems: "start" }}>
        <Card title="Run the end-to-end scenario" subtitle="Requirement → sourcing → shortlist → outreach → interview → offer">
          <div className="col" style={{ gap: 12 }}>
            <div className="field">
              <label>Requisition</label>
              <select className="select" value={requisition} onChange={(event) => setRequisition(event.target.value)}>
                {(requisitions.data?.items ?? []).map((req) => (
                  <option key={req.id} value={req.id}>
                    {req.title} · {req.status}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Shortlist size (approved at the gate)</label>
              <input
                className="input"
                type="number"
                min={1}
                max={8}
                value={shortlist}
                onChange={(event) => setShortlist(Number(event.target.value))}
              />
            </div>
            <button className="btn primary" onClick={run} disabled={busy}>
              {busy ? "Running scenario…" : "▶ Run scenario"}
            </button>
            <div className="tiny muted-2">
              Uses the same public services as the UI. It launches the requisition, auto-decides gates as the
              correct role, injects three candidate replies, and starts an offer.
            </div>
          </div>
        </Card>

        <Card title="Last result" subtitle={result ? "Stage counts after the scenario" : "Nothing run yet in this session"}>
          {!result ? (
            <Empty>Run the scenario to see the resulting application stages.</Empty>
          ) : (
            <div className="col" style={{ gap: 10 }}>
              <div className="row wrap" style={{ gap: 6 }}>
                {Object.entries(result.stages ?? {}).map(([stage, count]) => (
                  <span key={stage} className="badge info">
                    {stage.replace(/_/g, " ")} {String(count)}
                  </span>
                ))}
              </div>
              <div className="row small muted">
                <span>{result.applications} applications</span>
                <span>· {result.runs} runs</span>
                <span>· {result.steps} steps</span>
                <span className="right">${Number(result.cost_usd ?? 0).toFixed(4)}</span>
              </div>
              <Link className="btn sm" to={`/requisitions/${requisition}`}>
                Open requisition →
              </Link>
            </div>
          )}
        </Card>
      </div>

      <Card title="Inject a candidate reply" subtitle="Signals are the only way a waiting run resumes">
        {waiting.loading && !waiting.data ? (
          <Loading label="Loading conversations" />
        ) : (waiting.data?.items.length ?? 0) === 0 ? (
          <Empty>No runs are waiting for a reply. Run the scenario first.</Empty>
        ) : (
          <div className="col" style={{ gap: 8 }}>
            {waiting.data!.items.slice(0, 4).map((item) => (
              <div
                key={item.application_id}
                className="row wrap"
                style={{ padding: 10, border: "1px solid var(--border-soft)", borderRadius: 10, background: "var(--surface-2)", gap: 8 }}
              >
                <div style={{ minWidth: 180, flex: 1 }}>
                  <div className="small" style={{ fontWeight: 600 }}>{item.candidate.name}</div>
                  <div className="tiny muted-2">{item.requisition.title} · timeout {timeAgo(item.reply_deadline)}</div>
                </div>
                {REPLIES.map(([label, text]) => (
                  <button key={label} className="btn sm" onClick={() => reply(item.application_id, text)}>
                    {label}
                  </button>
                ))}
              </div>
            ))}
          </div>
        )}
      </Card>

      <Card title="Recent runs" subtitle="Every scenario exercise is a real, auditable run" bodyClass="tight">
        {runs.loading && !runs.data ? (
          <Loading />
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Workflow</th>
                <th>Status</th>
                <th>Node</th>
                <th>Steps</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {(runs.data?.items ?? []).slice(0, 10).map((run) => (
                <tr key={run.id}>
                  <td>
                    <Link to={`/workflows/${run.id}`} style={{ fontWeight: 550 }}>
                      {run.definition_key.replace(/_/g, " ")}
                    </Link>
                    <div className="tiny muted-2 mono">{run.id.slice(-10)}</div>
                  </td>
                  <td><StatusBadge status={run.status} /></td>
                  <td className="mono tiny muted">{run.current_node}</td>
                  <td className="mono">{run.usage.steps ?? 0}</td>
                  <td className="tiny muted-2">{timeAgo(run.finished_at ?? run.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
      {toast.node}
    </div>
  );
}
