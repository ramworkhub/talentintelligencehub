import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { pct, timeAgo } from "../lib/format";
import { Card, Empty, Loading, Progress } from "../components/ui";
import { PageHeader, StatCard } from "../components/PageKit";

function TrendChart({ points }: { points: { date: string; count: number }[] }) {
  if (points.length === 0) return <Empty>No sourcing activity in the window.</Empty>;
  const width = 560;
  const height = 120;
  const max = Math.max(1, ...points.map((point) => point.count));
  const step = points.length > 1 ? width / (points.length - 1) : width;
  const path = points
    .map((point, index) => `${index === 0 ? "M" : "L"}${(index * step).toFixed(1)},${(height - (point.count / max) * (height - 12)).toFixed(1)}`)
    .join(" ");
  const area = `${path} L${width},${height} L0,${height} Z`;
  return (
    <div>
      <svg viewBox={`0 0 ${width} ${height}`} width="100%" height={height} preserveAspectRatio="none" role="img" aria-label="Applications sourced per day">
        <defs>
          <linearGradient id="trend" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="rgba(91,140,255,0.35)" />
            <stop offset="100%" stopColor="rgba(91,140,255,0)" />
          </linearGradient>
        </defs>
        <path d={area} fill="url(#trend)" />
        <path d={path} fill="none" stroke="#5b8cff" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
      </svg>
      <div className="row tiny muted-2" style={{ marginTop: 6 }}>
        <span>{points[0]?.date}</span>
        <span className="right">{points[points.length - 1]?.date}</span>
      </div>
    </div>
  );
}

export function Analytics() {
  const summary = useAsync(() => api.analytics(), []);
  if (summary.loading && !summary.data) return <Loading />;
  if (!summary.data) return <Card><Empty>{summary.error ?? "No data"}</Empty></Card>;

  const data = summary.data;
  const maxStage = Math.max(1, ...Object.values(data.stages));
  const maxAgent = Math.max(1, ...data.agents.map((agent) => agent.steps));
  const maxSource = Math.max(1, ...Object.values(data.sources));
  const stageAges = Object.entries(data.stage_age_days).sort((a, b) => b[1] - a[1]);

  return (
    <div className="content">
      <PageHeader
        eyebrow="Insight"
        title="Recruitment intelligence"
        description="Productivity, quality and where time is actually spent. Conversion is measured against recruiter decisions, not model confidence."
        actions={<Link className="btn sm ghost" to="/admin">Audit log →</Link>}
      />

      <div className="grid-4">
        <StatCard
          label="Shortlist rate"
          value={data.shortlist_rate != null ? pct(data.shortlist_rate) : "—"}
          foot="approved ÷ recommended"
        />
        <StatCard
          label="Time to shortlist"
          value={data.time_to_shortlist_days != null ? `${data.time_to_shortlist_days}d` : "—"}
          foot="requisition launch → approval"
        />
        <StatCard label="Pending approvals" value={data.pending_approvals} foot="human queue depth" />
        <StatCard
          label="Failed runs"
          value={data.failed_runs}
          tone={data.failed_runs ? "var(--bad)" : undefined}
          foot="needs operator attention"
        />
      </div>

      <div className="grid-2" style={{ gridTemplateColumns: "1.4fr 1fr", alignItems: "start" }}>
        <Card title="Sourcing trend" subtitle="Applications created per day (last 14 days present in the data)">
          <TrendChart points={data.trend} />
        </Card>
        <Card title="Stage age" subtitle="Average days applications have sat in their current stage">
          {stageAges.length === 0 ? (
            <Empty>No staged applications yet.</Empty>
          ) : (
            <div className="col" style={{ gap: 9 }}>
              {stageAges.slice(0, 6).map(([stage, days]) => (
                <div key={stage}>
                  <div className="row small" style={{ marginBottom: 4 }}>
                    <span style={{ textTransform: "capitalize" }}>{stage.replace(/_/g, " ")}</span>
                    <span className="mono right">{days.toFixed(1)}d</span>
                  </div>
                  <Progress value={Math.min(100, (days / 10) * 100)} tone={days > 7 ? "warn" : ""} />
                </div>
              ))}
            </div>
          )}
        </Card>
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

        <Card title="Source mix" subtitle="Profiles retained after identity resolution">
          {Object.keys(data.sources).length === 0 ? (
            <Empty>No sourced profiles yet.</Empty>
          ) : (
            <div className="col" style={{ gap: 10 }}>
              {Object.entries(data.sources)
                .sort((a, b) => b[1] - a[1])
                .map(([channel, count]) => (
                  <div key={channel}>
                    <div className="row small" style={{ marginBottom: 4 }}>
                      <span style={{ textTransform: "capitalize" }}>{channel}</span>
                      <span className="mono right">{count}</span>
                    </div>
                    <Progress value={(count / maxSource) * 100} />
                  </div>
                ))}
            </div>
          )}
        </Card>
      </div>

      <Card title="By requisition" subtitle="Volume and conversion per open or recently closed role" bodyClass="tight">
        {data.by_requisition.length === 0 ? (
          <Empty>No requisitions yet.</Empty>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Role</th>
                <th>Status</th>
                <th>Sourced</th>
                <th>Shortlisted</th>
                <th>Interview</th>
                <th>Offer</th>
                <th>Conversion</th>
              </tr>
            </thead>
            <tbody>
              {data.by_requisition.map((row) => (
                <tr key={row.id}>
                  <td>
                    <Link to={`/requisitions/${row.id}`} style={{ fontWeight: 550 }}>{row.title}</Link>
                  </td>
                  <td className="small muted">{row.status.replace(/_/g, " ")}</td>
                  <td className="mono">{row.sourced}</td>
                  <td className="mono">{row.shortlisted}</td>
                  <td className="mono">{row.interview}</td>
                  <td className="mono">{row.offer}</td>
                  <td style={{ minWidth: 120 }}>
                    <Progress value={row.sourced ? (row.offer / row.sourced) * 100 : 0} tone="ok" />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <div className="grid-2" style={{ alignItems: "start" }}>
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
                      {agent.steps} steps · {agent.avg_ms}ms avg · ${agent.cost_usd.toFixed(3)}
                    </span>
                  </div>
                  <Progress value={(agent.steps / maxAgent) * 100} />
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card title="Recent audit events" subtitle="Append-only, hash-linked" actions={<Link className="btn sm ghost" to="/admin">All →</Link>}>
          <div className="col" style={{ gap: 0 }}>
            {data.activity.slice(0, 10).map((entry) => (
              <div key={entry.id} className="row" style={{ padding: "8px 2px", borderBottom: "1px solid var(--border-soft)", gap: 8 }}>
                <span className="tiny muted-2" style={{ width: 58 }}>{timeAgo(entry.created_at)}</span>
                <span className="small" style={{ flex: 1 }}>{entry.action}</span>
                <span className="tiny muted-2">{entry.entity_type}</span>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
