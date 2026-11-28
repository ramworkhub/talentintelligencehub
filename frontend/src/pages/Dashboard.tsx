import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { dateTime, initials, timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, Progress, StatusBadge } from "../components/ui";
import { EmptyState } from "../components/PageKit";
import { Icon } from "../components/Icon";
import { AreaChart, Donut } from "../components/charts";

const FUNNEL_COLOURS = [
  ["#6d5efc", "#8b7bff"],
  ["#7c5cff", "#9d7bff"],
  ["#9a5cf5", "#b98cff"],
  ["#b44be8", "#d07bf5"],
  ["#d64bcf", "#ef7fe4"],
  ["#ef4d93", "#ff8fb8"],
];

function shortDate(value: string): string {
  return new Date(value).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function FunnelBar({ value, max, from, to }: { value: number; max: number; from: string; to: string }) {
  return (
    <div className="funnel-track">
      <div
        className="funnel-fill"
        style={{
          width: `${Math.max(3, (value / max) * 100)}%`,
          background: `linear-gradient(90deg, ${from}, ${to})`,
        }}
      />
    </div>
  );
}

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

  const trend = data.trend.slice(-14);
  const chartData = trend.map((point) => ({ label: shortDate(point.date), value: point.count }));
  const lastWeek = trend.slice(-7).reduce((sum, point) => sum + point.count, 0);
  const priorWeek = trend.slice(0, Math.max(0, trend.length - 7)).reduce((sum, point) => sum + point.count, 0);
  const weekDelta = priorWeek === 0 ? (lastWeek > 0 ? 100 : 0) : Math.round(((lastWeek - priorWeek) / priorWeek) * 100);

  const funnel = data.funnel;
  const sourced = funnel[0]?.count ?? 0;
  const recommended = funnel[1]?.count ?? 0;
  const shortlisted = funnel[2]?.count ?? 0;
  const interviews = data.stages.interview ?? 0;
  const offers = (data.stages.offer ?? 0) + (data.stages.hired ?? 0);
  const hired = data.stages.hired ?? 0;
  const maxFunnel = Math.max(1, ...funnel.map((row) => row.count));
  const stageSeries = funnel.map((row) => ({
    label: row.stage.charAt(0).toUpperCase() + row.stage.slice(1),
    value: row.count,
  }));
  const useTimeSeries = trend.filter((point) => point.count > 0).length >= 3;
  const series = useTimeSeries ? chartData : stageSeries;
  const recommendedShare = sourced > 0 ? Math.round((recommended / sourced) * 100) : 0;

  const sources = Object.entries(data.sources).sort((a, b) => b[1] - a[1]);
  const sourceTotal = Math.max(1, sources.reduce((sum, [, value]) => sum + value, 0));
  const topSource = sources[0];
  const topShare = topSource ? Math.round((topSource[1] / sourceTotal) * 100) : 0;

  const shortlistRate = data.shortlist_rate != null ? Math.round(data.shortlist_rate * 100) : 0;
  const offerConversion = offers > 0 ? Math.round((hired / Math.max(1, offers)) * 100) : 0;
  const responseRate = funnel[3]?.count ? Math.round(((funnel[4]?.count ?? 0) / funnel[3].count) * 100) : 0;

  const approvalsCount = data.pending_approvals ?? approvals.data?.items.length ?? 0;
  const replies = conversations.data?.total ?? 0;
  const attention = approvalsCount + data.failed_runs + replies;
  const recentActivity = (data.activity ?? []).slice(0, 6);

  return (
    <div className="content">
      <div className="page-head">
        <div style={{ minWidth: 0 }}>
          <div className="page-eyebrow">Overview</div>
          <h1 style={{ marginTop: 3 }}>Talent Intelligence Hub</h1>
          <p className="page-sub">
            Good to see you, Ramkee. Here is where your hiring stands today — sourced, screened and
            waiting on a human.
          </p>
        </div>
        <div className="row wrap">
          <Link className="btn sm" to="/simulation"><Icon name="play" size={13} /> Simulation</Link>
          <Link className="btn sm primary" to="/requisitions"><Icon name="plus" size={13} /> New requirement</Link>
        </div>
      </div>

      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-top">
            <span className="kpi-icon"><Icon name="briefcase" size={17} /></span>
            <span className="delta flat">{data.active_runs} run{data.active_runs === 1 ? "" : "s"} active</span>
          </div>
          <div>
            <div className="kpi-label">Open requisitions</div>
            <div className="kpi-value">{openReqs}</div>
          </div>
          <div className="kpi-foot">{data.requisitions.sourcing ?? 0} sourcing · {data.requisitions.closed ?? 0} closed</div>
        </div>

        <div className="kpi-card violet">
          <div className="kpi-top">
            <span className="kpi-icon"><Icon name="users" size={17} /></span>
            <span className={`delta ${weekDelta >= 0 ? "up" : "down"}`}>{weekDelta >= 0 ? "+" : ""}{weekDelta}% wk</span>
          </div>
          <div>
            <div className="kpi-label">Candidates sourced</div>
            <div className="kpi-value">{sourced}</div>
          </div>
          <div className="kpi-foot">{recommended} above the evidence floor</div>
        </div>

        <div className="kpi-card pink">
          <div className="kpi-top">
            <span className="kpi-icon"><Icon name="target" size={17} /></span>
            <span className="delta up">{shortlistRate}% rate</span>
          </div>
          <div>
            <div className="kpi-label">Shortlisted</div>
            <div className="kpi-value">{shortlisted}</div>
          </div>
          <div className="kpi-foot">
            {data.time_to_shortlist_days != null
              ? `${data.time_to_shortlist_days} days to shortlist`
              : "human-approved to contact"}
          </div>
        </div>

        <div className={`kpi-card ${approvalsCount > 0 ? "mint" : ""}`}>
          <div className="kpi-top">
            <span className="kpi-icon"><Icon name="calendar" size={17} /></span>
            {approvalsCount > 0 ? <Badge tone="warn">{approvalsCount} waiting</Badge> : <span className="delta up">clear</span>}
          </div>
          <div>
            <div className="kpi-label">Interviews / offers</div>
            <div className="kpi-value">{interviews} <span style={{ opacity: 0.4, fontWeight: 500 }}>/</span> {offers}</div>
          </div>
          <div className="kpi-foot">{hired} hired this cycle</div>
        </div>
      </div>

      <div className="dash-hero">
        <Card className="chart-card" bodyClass="tight">
          <div className="chart-head">
            <div>
              <div className="kpi-label">{useTimeSeries ? "Hiring velocity" : "Pipeline flow"}</div>
              <div className="chart-value">{useTimeSeries ? lastWeek || sourced : sourced}</div>
              <div className="tiny muted-2">
                {useTimeSeries ? "profiles sourced in the last 7 days" : "profiles across current stages"}
              </div>
            </div>
            <div className="row" style={{ gap: 6 }}>
              <span className="chip active">{useTimeSeries ? "14 days" : "This cycle"}</span>
              <Link className="btn sm ghost" to="/analytics">Details <Icon name="chevronRight" size={12} /></Link>
            </div>
          </div>
          <div style={{ padding: "8px 10px 4px" }}>
            {series.length === 0 ? (
              <Empty>No sourcing activity yet — launch a requisition to see the curve.</Empty>
            ) : (
              <AreaChart data={series} />
            )}
          </div>
          <div className="chart-legend" style={{ padding: "0 18px 18px" }}>
            <div className="legend-item">
              <span className="legend-dot" style={{ background: "var(--accent)" }} />
              <div>
                <div className="legend-label">Sourced</div>
                <div className="legend-num">{sourced}</div>
              </div>
            </div>
            <div className="legend-item">
              <span className="legend-dot" style={{ background: "var(--accent-2)" }} />
              <div>
                <div className="legend-label">Above evidence floor</div>
                <div className="legend-num">{recommended} <span className="tiny muted-2">{recommendedShare}%</span></div>
              </div>
            </div>
            <div className="legend-item" style={{ marginLeft: "auto" }}>
              <div>
                <div className="legend-label">Time to shortlist</div>
                <div className="legend-num">{data.time_to_shortlist_days ?? "—"}<span className="tiny muted-2"> days</span></div>
              </div>
            </div>
          </div>
        </Card>

        <Card
          className="spot-card"
          title={<span style={{ color: "#fff" }}>Needs attention</span>}
          subtitle={<span style={{ color: "rgba(255,255,255,.75)" }}>{attention === 0 ? "Nothing blocking — agents are inside policy" : `${attention} ${attention === 1 ? "item" : "items"} waiting on a human`}</span>}
          actions={<span className="spot-icon">{attention}</span>}
        >
          <Link className="spot-row" to="/approvals">
            <span className="spot-icon"><Icon name="shield" size={14} /></span>
            <div style={{ flex: 1 }}>
              <div className="spot-title">Approvals blocking runs</div>
              <div className="spot-meta">{approvalsCount} role-bound decisions</div>
            </div>
            <Icon name="chevronRight" size={14} />
          </Link>
          <Link className="spot-row" to="/communications">
            <span className="spot-icon"><Icon name="message" size={14} /></span>
            <div style={{ flex: 1 }}>
              <div className="spot-title">Candidate replies</div>
              <div className="spot-meta">{replies} conversation{replies === 1 ? "" : "s"} open</div>
            </div>
            <Icon name="chevronRight" size={14} />
          </Link>
          <Link className="spot-row" to="/workflows?status=failed">
            <span className="spot-icon"><Icon name="alert" size={14} /></span>
            <div style={{ flex: 1 }}>
              <div className="spot-title">Failed runs</div>
              <div className="spot-meta">{data.failed_runs} need a retry or config fix</div>
            </div>
            <Icon name="chevronRight" size={14} />
          </Link>
          <Link className="btn spot-cta" to="/approvals" style={{ marginTop: 4 }}>
            Open approval inbox <Icon name="arrowRight" size={14} />
          </Link>
        </Card>
      </div>

      <div className="dash-trio">
        <Card title="Hiring funnel" subtitle="Current stage counts, same rows as the pipeline">
          <div className="funnel">
            {funnel.map((row, index) => (
              <div key={row.stage} className="funnel-row">
                <span className="muted small" style={{ textTransform: "capitalize" }}>{row.stage}</span>
                <FunnelBar
                  value={row.count}
                  max={maxFunnel}
                  from={FUNNEL_COLOURS[index % FUNNEL_COLOURS.length][0]}
                  to={FUNNEL_COLOURS[index % FUNNEL_COLOURS.length][1]}
                />
                <span className="mono" style={{ textAlign: "right" }}>{row.count}</span>
              </div>
            ))}
          </div>
          <div className="row wrap" style={{ gap: 18, marginTop: 16 }}>
            <div>
              <div className="tiny muted-2">Response rate</div>
              <div style={{ fontWeight: 650 }}>{responseRate}%</div>
            </div>
            <div>
              <div className="tiny muted-2">Offer conversion</div>
              <div style={{ fontWeight: 650 }}>{offerConversion}%</div>
            </div>
            <Link className="btn sm ghost right" to="/analytics">Open analytics</Link>
          </div>
        </Card>

        <Card title="Source mix" subtitle="Profiles retained after identity resolution" actions={<Link className="btn sm ghost" to="/sourcing">Boards</Link>}>
          {sources.length === 0 ? (
            <Empty>No sourced profiles yet.</Empty>
          ) : (
            <div className="row" style={{ gap: 18, alignItems: "center" }}>
              <Donut value={topShare} caption={topSource?.[0] ?? "—"} display={`${topShare}%`} tone="var(--accent)" />
              <div style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", gap: 8 }}>
                {sources.slice(0, 4).map(([channel, count], index) => (
                  <div key={channel}>
                    <div className="row tiny" style={{ marginBottom: 4 }}>
                      <span className="legend-dot" style={{ background: FUNNEL_COLOURS[index % FUNNEL_COLOURS.length][0] }} />
                      <span style={{ textTransform: "capitalize" }}>{channel}</span>
                      <span className="mono right">{count}</span>
                    </div>
                    <Progress value={(count / sourceTotal) * 100} />
                  </div>
                ))}
              </div>
            </div>
          )}
        </Card>

        <Card title="Pipeline health" subtitle="Conversion inside the current cycle">
          <div className="health-row">
            <Donut value={shortlistRate} caption="shortlist" size={92} stroke={9} tone="var(--accent)" />
            <div className="health-meta">
              <div className="health-title">{shortlisted} shortlisted</div>
              <div className="health-sub">{recommended} met the evidence floor</div>
            </div>
          </div>
          <div className="health-row">
            <Donut value={offerConversion} caption="offers" size={92} stroke={9} tone="var(--accent-2)" />
            <div className="health-meta">
              <div className="health-title">{hired} hired of {offers} offers</div>
              <div className="health-sub">{interviews} interviews in flight</div>
            </div>
          </div>
        </Card>
      </div>

      <div className="dash-split">
        <Card
          title="Approvals waiting"
          subtitle={`${approvals.data?.items.length ?? 0} decisions reserved for humans`}
          actions={<Link className="btn sm" to="/approvals">Open inbox</Link>}
        >
          {(approvals.data?.items.length ?? 0) === 0 ? (
            <EmptyState icon="shield" title="Nothing waiting" body="Agents are running inside their policy envelope." />
          ) : (
            <div>
              {approvals.data!.items.slice(0, 5).map((approval) => (
                <Link key={approval.id} to="/approvals" className="list-row">
                  <span className="ava soft">{initials(approval.subject_label || approval.title)}</span>
                  <div className="grow">
                    <div className="list-title">{approval.title}</div>
                    <div className="list-meta">{approval.subject_label || approval.kind} · due {dateTime(approval.due_at)}</div>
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
          title="Recent activity"
          subtitle="Audited events from the same stream agents write"
          actions={<Link className="btn sm ghost" to="/workflows">All runs</Link>}
        >
          {recentActivity.length > 0 ? (
            <div>
              {recentActivity.map((event) => (
                <div key={event.id} className="list-row">
                  <span className="tl-dot ok"><Icon name="check" size={10} /></span>
                  <div className="grow">
                    <div className="list-title" style={{ textTransform: "capitalize" }}>{event.action.replace(/[._]/g, " ")}</div>
                    <div className="list-meta">{event.entity_type} · {event.entity_id.slice(0, 12)}</div>
                  </div>
                  <span className="list-time">{timeAgo(event.created_at)}</span>
                </div>
              ))}
            </div>
          ) : runs.loading && !runs.data ? (
            <Loading />
          ) : (
            <div>
              {(runs.data?.items ?? []).slice(0, 6).map((run) => (
                <Link key={run.id} to={`/workflows/${run.id}`} className="list-row">
                  <StatusBadge status={run.status} />
                  <div className="grow">
                    <div className="list-title">{run.definition_key.replace(/_/g, " ")}</div>
                    <div className="list-meta">{run.subject?.label ?? run.subject_id}</div>
                  </div>
                  <span className="list-time">{timeAgo(run.created_at)}</span>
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
    </div>
  );
}
