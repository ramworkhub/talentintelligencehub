import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { pct, timeAgo } from "../lib/format";
import { Card, Empty, Kpi, Loading, Progress, Badge, useToast } from "../components/ui";
import { PageHead } from "../components/Layout";

const FUNNEL_TONE = ["#5b8cff", "#7b8cff", "#9686ff", "#b087ff", "#c58cff", "#d991f0", "#e59cd0"];

export function Dashboard() {
  const summary = useAsync(() => api.analytics(), []);
  const approvals = useAsync(() => api.approvals("pending"), []);
  const toast = useToast();

  if (summary.loading && !summary.data) return <Loading label="Loading workspace" />;
  if (summary.error) return <Card><Empty>{summary.error}</Empty></Card>;
  if (!summary.data) return null;

  const data = summary.data;
  const openReqs =
    (data.requisitions.draft ?? 0) +
    (data.requisitions.pending_approval ?? 0) +
    (data.requisitions.sourcing ?? 0) +
    (data.requisitions.shortlisting ?? 0) +
    (data.requisitions.approved ?? 0) +
    (data.requisitions.outreach ?? 0);
  const maxFunnel = Math.max(1, ...data.funnel.map((row) => row.count));
  const interviews = data.stages.interview ?? 0;
  const offers = (data.stages.offer ?? 0) + (data.stages.hired ?? 0);

  return (
    <>
      <div className="topbar">
        <div className="crumb">Workspace</div>
        <span className="badge info">
          <span className="pip" /> {data.active_runs} {data.active_runs === 1 ? "run" : "runs"} active
        </span>
        {data.failed_runs > 0 && <span className="badge bad">{data.failed_runs} failed runs</span>}
        <div className="right row">
          <button
            className="btn sm"
            onClick={async () => {
              try {
                const result = await api.runScenario();
                toast.show(`Scenario complete · ${result.applications} candidates progressed`);
                summary.reload();
                approvals.reload();
              } catch (err) {
                toast.show(err instanceof Error ? err.message : "Scenario failed", true);
              }
            }}
            title="Runs the full simulated requisition-to-offer scenario"
          >
            ▶ Run simulation
          </button>
          <Link className="btn sm primary" to="/requisitions">
            + New requirement
          </Link>
        </div>
      </div>

      <div className="content">
        <PageHead
          title="Recruitment control tower"
          sub="Live view of everything the agents are doing, everything waiting on a human, and where the pipeline is leaking."
        />

        <div className="grid-4">
          <Kpi label="Open requisitions" value={openReqs} foot={`${data.requisitions.closed ?? 0} closed`} />
          <Kpi
            label="Candidates sourced"
            value={data.funnel[0]?.count ?? 0}
            foot={`${data.funnel[1]?.count ?? 0} above evidence floor`}
          />
          <Kpi
            label="Shortlisted"
            value={data.funnel[2]?.count ?? 0}
            foot={`${data.shortlist_rate ? pct(data.shortlist_rate) : "—"} of recommended`}
          />
          <Kpi
            label="Interviews / offers"
            value={`${interviews} / ${offers}`}
            foot={`${data.pending_approvals} approvals waiting`}
            tone={data.pending_approvals > 0 ? "#efb155" : undefined}
          />
        </div>

        <div className="grid-2" style={{ gridTemplateColumns: "1.35fr 1fr", alignItems: "start" }}>
          <Card
            title="Hiring funnel"
            subtitle="Every stage is measured from the same event stream that drives the workflow"
            actions={<Link className="btn sm ghost" to="/analytics">Details →</Link>}
          >
            <div className="funnel">
              {data.funnel.map((row, index) => (
                <div key={row.stage} className="funnel-row">
                  <span className="muted" style={{ textTransform: "capitalize" }}>
                    {row.stage}
                  </span>
                  <div className="funnel-track">
                    <div
                      className="funnel-fill"
                      style={{
                        width: `${Math.max(3, (row.count / maxFunnel) * 100)}%`,
                        background: `linear-gradient(90deg, ${FUNNEL_TONE[index % FUNNEL_TONE.length]}cc, ${FUNNEL_TONE[index % FUNNEL_TONE.length]}77)`,
                      }}
                    />
                  </div>
                  <span className="mono" style={{ textAlign: "right" }}>{row.count}</span>
                </div>
              ))}
            </div>
            <div className="row wrap" style={{ marginTop: 18, gap: 18 }}>
              <div>
                <div className="tiny muted-2">Time to shortlist</div>
                <div style={{ fontWeight: 600 }}>
                  {data.time_to_shortlist_days != null ? `${data.time_to_shortlist_days} days` : "—"}
                </div>
              </div>
              <div>
                <div className="tiny muted-2">Response rate</div>
                <div style={{ fontWeight: 600 }}>
                  {data.funnel[3]?.count
                    ? pct((data.funnel[4]?.count ?? 0) / data.funnel[3].count)
                    : "—"}
                </div>
              </div>
              <div>
                <div className="tiny muted-2">Offer conversion</div>
                <div style={{ fontWeight: 600 }}>
                  {data.funnel[4]?.count ? pct((data.funnel[5]?.count ?? 0) / data.funnel[4].count) : "—"}
                </div>
              </div>
            </div>
          </Card>

          <Card
            title="Needs a human"
            subtitle={`${approvals.data?.items.length ?? 0} decisions blocking agent progress`}
            actions={<Link className="btn sm" to="/approvals">Open inbox</Link>}
          >
            {(approvals.data?.items.length ?? 0) === 0 ? (
              <Empty>Nothing waiting. Agents are running within policy.</Empty>
            ) : (
              <div className="col" style={{ gap: 8 }}>
                {approvals.data!.items.slice(0, 5).map((approval) => (
                  <Link
                    key={approval.id}
                    to="/approvals"
                    className="row"
                    style={{
                      padding: "10px 12px",
                      border: "1px solid var(--border-soft)",
                      borderRadius: 10,
                      background: "var(--surface-2)",
                      gap: 10,
                    }}
                  >
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div className="small" style={{ fontWeight: 550 }}>{approval.title}</div>
                      <div className="tiny muted-2" style={{ marginTop: 2 }}>
                        {approval.subject_label || approval.kind} · due {timeAgo(approval.due_at)}
                      </div>
                    </div>
                    <Badge tone={approval.status === "escalated" ? "bad" : "warn"}>{approval.required_role.replace("_", " ")}</Badge>
                  </Link>
                ))}
              </div>
            )}
          </Card>
        </div>

        <div className="grid-2" style={{ gridTemplateColumns: "1fr 1.2fr", alignItems: "start" }}>
          <Card title="Agent performance" subtitle="Steps executed, latency and metered cost per run step">
            {data.agents.length === 0 ? (
              <Empty>No agent activity yet — launch a requisition to start the pipeline.</Empty>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Agent</th>
                    <th>Steps</th>
                    <th>Avg</th>
                    <th>Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {data.agents.map((row) => (
                    <tr key={row.agent}>
                      <td style={{ textTransform: "capitalize" }}>{row.agent.replace(/_/g, " ")}</td>
                      <td className="mono">{row.steps}</td>
                      <td className="mono">{row.avg_ms}ms</td>
                      <td className="mono">${row.cost_usd.toFixed(3)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>

          <Card title="Activity" subtitle="Append-only audit of decisions and state changes">
            {data.activity.length === 0 ? (
              <Empty>Nothing recorded yet.</Empty>
            ) : (
              <div className="col" style={{ gap: 0 }}>
                {data.activity.slice(0, 9).map((entry) => (
                  <div
                    key={entry.id}
                    className="row"
                    style={{ padding: "9px 2px", borderBottom: "1px solid var(--border-soft)", gap: 10 }}
                  >
                    <span className="mono muted-2" style={{ width: 58, flex: "0 0 auto" }}>
                      {timeAgo(entry.created_at)}
                    </span>
                    <span className="small" style={{ flex: 1 }}>
                      {entry.action.replace(/\./g, " › ")}
                    </span>
                    <span className="tiny muted-2">{entry.entity_type}</span>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>
      {toast.node}
    </>
  );
}
