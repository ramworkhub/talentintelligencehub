import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { pct, timeAgo } from "../lib/format";
import { Card, Empty, Kpi, Loading, Progress } from "../components/ui";
import { PageHead } from "../components/Layout";

export function Analytics() {
  const summary = useAsync(() => api.analytics(), []);
  if (summary.loading && !summary.data) return <Loading />;
  if (!summary.data) return <Card><Empty>{summary.error ?? "No data"}</Empty></Card>;

  const data = summary.data;
  const maxStage = Math.max(1, ...Object.values(data.stages));
  const maxAgent = Math.max(1, ...data.agents.map((agent) => agent.steps));

  return (
    <>
      <div className="topbar">
        <div className="crumb">Workspace / Analytics</div>
        <div className="right row">
          <span className="badge">{data.active_runs} active runs</span>
        </div>
      </div>
      <div className="content">
        <PageHead
          title="Recruitment intelligence"
          sub="Productivity and quality, not volume. Conversion is measured against recruiter decisions, not model confidence."
        />

        <div className="grid-4">
          <Kpi label="Shortlist rate" value={data.shortlist_rate != null ? pct(data.shortlist_rate) : "—"} foot="approved ÷ recommended" />
          <Kpi label="Time to shortlist" value={data.time_to_shortlist_days != null ? `${data.time_to_shortlist_days}d` : "—"} foot="requisition launch → approval" />
          <Kpi label="Pending approvals" value={data.pending_approvals} foot="human queue depth" />
          <Kpi label="Failed runs" value={data.failed_runs} foot="needs operator attention" />
        </div>

        <div className="grid-2" style={{ alignItems: "start" }}>
          <Card title="Stage distribution" subtitle="Where every application currently sits">
            {Object.keys(data.stages).length === 0 ? (
              <Empty>No applications yet.</Empty>
            ) : (
              <div className="col" style={{ gap: 10 }}>
                {Object.entries(data.stages)
                  .sort((a, b) => b[1] - a[1])
                  .map(([stage, count]) => (
                    <div key={stage}>
                      <div className="row small" style={{ marginBottom: 4 }}>
                        <span style={{ textTransform: "capitalize" }}>{stage.replace(/_/g, " ")}</span>
                        <span className="mono right">{count}</span>
                      </div>
                      <Progress value={(count / maxStage) * 100} tone={stage === "rejected" ? "bad" : ""} />
                    </div>
                  ))}
              </div>
            )}
          </Card>

          <Card title="Agent workload" subtitle="Steps executed per agent across all runs">
            {data.agents.length === 0 ? (
              <Empty>No agent steps yet.</Empty>
            ) : (
              <div className="col" style={{ gap: 10 }}>
                {data.agents.map((agent) => (
                  <div key={agent.agent}>
                    <div className="row small" style={{ marginBottom: 4 }}>
                      <span style={{ textTransform: "capitalize" }}>{agent.agent.replace(/_/g, " ")}</span>
                      <span className="tiny muted-2 right">
                        {agent.steps} steps · {agent.avg_ms}ms avg
                      </span>
                    </div>
                    <Progress value={(agent.steps / maxAgent) * 100} />
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>

        <Card title="Audit trail" subtitle="Every decision, with actor and hash of before/after state" bodyClass="tight">
          <table className="table">
            <thead>
              <tr>
                <th>When</th>
                <th>Action</th>
                <th>Entity</th>
                <th>Actor</th>
              </tr>
            </thead>
            <tbody>
              {data.activity.map((entry) => (
                <tr key={entry.id}>
                  <td className="tiny muted-2">{timeAgo(entry.created_at)}</td>
                  <td className="small">{entry.action}</td>
                  <td className="tiny muted-2 mono">{entry.entity_type}</td>
                  <td className="tiny muted-2 mono">{entry.actor_id ?? "system"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>
    </>
  );
}
