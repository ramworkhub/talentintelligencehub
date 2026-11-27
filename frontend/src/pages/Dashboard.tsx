import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { dateTime, pct, timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, Progress, StatusBadge } from "../components/ui";
import { EmptyState, PageHeader, StatCard } from "../components/PageKit";

const FUNNEL_COLOURS = ["#5b8cff", "#7b8cff", "#9686ff", "#b087ff", "#c58cff", "#d991f0", "#e59cd0"];

export function Dashboard() {
  const summary = useAsync(() => api.analytics(), []);
  const approvals = useAsync(() => api.approvals("pending"), []);
  const runs = useAsync(() => api.runs({}), []);
  const conversations = useAsync(() => api.conversations(), []);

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
  const spark = data.trend.map((point) => point.count);
  const activeRuns = runs.data?.items.filter((run) =>
    ["running", "waiting_approval", "waiting_children", "waiting_signal"].includes(run.status),
  ) ?? [];
  const sourceTotal = Math.max(1, Object.values(data.sources).reduce((sum, value) => sum + value, 0));

  return (
    <div className="content">
      <PageHeader
        eyebrow="Overview"
        title="Recruitment control tower"
        description="What the agents are doing, what is waiting on a human, and where the pipeline is leaking — all read from the same event stream that drives execution."
        actions={
          <>
            <Link className="btn sm" to="/simulation">▶ Simulation</Link>
            <Link className="btn sm primary" to="/requisitions">+ New requirement</Link>
          </>
        }
      />

      <div className="grid-4">
        <StatCard
          label="Open requisitions"
          value={openReqs}
          foot={`${data.requisitions.closed ?? 0} closed · ${data.active_runs} runs active`}
        />
        <StatCard
          label="Candidates sourced"
          value={data.funnel[0]?.count ?? 0}
          spark={spark}
          foot={`${data.funnel[1]?.count ?? 0} above evidence floor`}
        />
        <StatCard
          label="Shortlisted"
          value={data.funnel[2]?.count ?? 0}
          foot={`${data.shortlist_rate != null ? pct(data.shortlist_rate) : "—"} of recommended`}
        />
        <StatCard
          label="Interviews / offers"
          value={`${interviews} / ${offers}`}
          foot={`${data.pending_approvals} approvals waiting`}
          tone={data.pending_approvals > 0 ? "var(--warn)" : undefined}
        />
      </div>

      {(data.pending_approvals > 0 || data.failed_runs > 0 || (conversations.data?.total ?? 0) > 0) && (
        <Card title="Needs attention" subtitle="Gates, failures and open reply windows" bodyClass="tight">
          <div className="row wrap" style={{ gap: 8 }}>
            {data.pending_approvals > 0 && (
              <Link to="/approvals" className="chip" style={{ padding: "7px 11px" }}>
                <span className="badge warn"><span className="pip" /></span>
                {data.pending_approvals} approvals blocking runs
                <strong>→</strong>
              </Link>
            )}
            {data.failed_runs > 0 && (
              <Link to="/workflows?status=failed" className="chip" style={{ padding: "7px 11px" }}>
                <span className="badge bad"><span className="pip" /></span>
                {data.failed_runs} failed runs
                <strong>→</strong>
              </Link>
            )}
            {(conversations.data?.total ?? 0) > 0 && (
              <Link to="/communications" className="chip" style={{ padding: "7px 11px" }}>
                <span className="badge info"><span className="pip" /></span>
                {conversations.data!.total} candidate replies pending
                <strong>→</strong>
              </Link>
            )}
          </div>
        </Card>
      )}

      <div className="grid-2" style={{ gridTemplateColumns: "1.4fr 1fr", alignItems: "start" }}>
        <Card
          title="Hiring funnel"
          subtitle="Stage counts are current state; conversion is calculated from the same rows"
          actions={<Link className="btn sm ghost" to="/analytics">Details →</Link>}
        >
          <div className="funnel">
            {data.funnel.map((row, index) => (
              <div key={row.stage} className="funnel-row">
                <span className="muted" style={{ textTransform: "capitalize" }}>{row.stage}</span>
                <div className="funnel-track">
                  <div
                    className="funnel-fill"
                    style={{
                      width: `${Math.max(3, (row.count / maxFunnel) * 100)}%`,
                      background: `linear-gradient(90deg, ${FUNNEL_COLOURS[index % FUNNEL_COLOURS.length]}cc, ${FUNNEL_COLOURS[index % FUNNEL_COLOURS.length]}66)`,
                    }}
                  />
                </div>
                <span className="mono" style={{ textAlign: "right" }}>{row.count}</span>
              </div>
            ))}
          </div>
          <div className="row wrap" style={{ marginTop: 18, gap: 22 }}>
            <div>
              <div className="tiny muted-2">Time to shortlist</div>
              <div style={{ fontWeight: 600 }}>
                {data.time_to_shortlist_days != null ? `${data.time_to_shortlist_days} days` : "—"}
              </div>
            </div>
            <div>
              <div className="tiny muted-2">Response rate</div>
              <div style={{ fontWeight: 600 }}>
                {data.funnel[3]?.count ? pct((data.funnel[4]?.count ?? 0) / data.funnel[3].count) : "—"}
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
          title="Source mix"
          subtitle="Profiles retained per channel after identity resolution"
          actions={<Link className="btn sm ghost" to="/sourcing">Connectors →</Link>}
        >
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
                    <Progress value={(count / sourceTotal) * 100} />
                  </div>
                ))}
              <div className="tiny muted-2" style={{ marginTop: 4 }}>
                Cross-channel duplicates are merged under one candidate identity, with provenance kept per source.
              </div>
            </div>
          )}
        </Card>
      </div>

      <div className="grid-2" style={{ alignItems: "start" }}>
        <Card
          title="Approvals waiting"
          subtitle={`${approvals.data?.items.length ?? 0} decisions reserved for humans`}
          actions={<Link className="btn sm" to="/approvals">Open inbox</Link>}
        >
          {(approvals.data?.items.length ?? 0) === 0 ? (
            <EmptyState icon="shield" title="Nothing waiting" body="Agents are running inside their policy envelope." />
          ) : (
            <div className="col" style={{ gap: 8 }}>
              {approvals.data!.items.slice(0, 5).map((approval) => (
                <Link
                  key={approval.id}
                  to="/approvals"
                  className="row"
                  style={{ padding: "10px 12px", border: "1px solid var(--border-soft)", borderRadius: 10, background: "var(--surface-2)", gap: 10 }}
                >
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div className="small" style={{ fontWeight: 550 }}>{approval.title}</div>
                    <div className="tiny muted-2" style={{ marginTop: 2 }}>
                      {approval.subject_label || approval.kind} · due {dateTime(approval.due_at)}
                    </div>
                  </div>
                  <Badge tone={approval.status === "escalated" ? "bad" : "warn"}>
                    {approval.required_role.replace("_", " ")}
                  </Badge>
                </Link>
              ))}
            </div>
          )}
        </Card>

        <Card
          title="Recent runs"
          subtitle="Durable orchestration, newest first"
          actions={<Link className="btn sm ghost" to="/workflows">All runs →</Link>}
        >
          {runs.loading && !runs.data ? (
            <Loading />
          ) : (
            <div className="col" style={{ gap: 0 }}>
              {(runs.data?.items ?? []).slice(0, 6).map((run) => (
                <Link
                  key={run.id}
                  to={`/workflows/${run.id}`}
                  className="row"
                  style={{ padding: "9px 2px", borderBottom: "1px solid var(--border-soft)", gap: 10 }}
                >
                  <StatusBadge status={run.status} />
                  <span className="small" style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {run.definition_key.replace(/_/g, " ")} · {run.subject?.label ?? run.subject_id}
                  </span>
                  <span className="tiny muted-2">{timeAgo(run.created_at)}</span>
                </Link>
              ))}
              {(runs.data?.items.length ?? 0) === 0 && <Empty>No runs yet.</Empty>}
            </div>
          )}
        </Card>
      </div>

      <Card title="Agent performance" subtitle="Steps, latency and metered cost per agent" bodyClass="tight">
        {data.agents.length === 0 ? (
          <Empty>No agent activity yet — launch a requisition to start the pipeline.</Empty>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Agent</th>
                <th>Steps</th>
                <th>Avg latency</th>
                <th>Cost</th>
                <th style={{ width: "30%" }}>Share of steps</th>
              </tr>
            </thead>
            <tbody>
              {data.agents.map((row) => {
                const total = Math.max(1, data.agents.reduce((sum, agent) => sum + agent.steps, 0));
                return (
                  <tr key={row.agent}>
                    <td style={{ textTransform: "capitalize" }}>{row.agent.replace(/_/g, " ")}</td>
                    <td className="mono">{row.steps}</td>
                    <td className="mono">{row.avg_ms}ms</td>
                    <td className="mono">${row.cost_usd.toFixed(3)}</td>
                    <td><Progress value={(row.steps / total) * 100} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Card>

      {activeRuns.length > 0 && (
        <div className="tiny muted-2" style={{ display: "none" }} aria-hidden="true">
          {activeRuns.length} active
        </div>
      )}
    </div>
  );
}
