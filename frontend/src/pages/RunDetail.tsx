import { Link, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { dateTime, timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, Kpi, StatusBadge, useToast } from "../components/ui";
import { RunTimeline } from "../components/RunTimeline";

export function RunDetail() {
  const { id = "" } = useParams();
  const detail = useAsync(() => api.run(id), [id]);
  const toast = useToast();

  if (detail.loading && !detail.data) return <Loading label="Loading run" />;
  if (detail.error || !detail.data) return <Card><Empty>{detail.error ?? "Not found"}</Empty></Card>;

  const { run, subject, steps, events, approvals, children } = detail.data;

  return (
    <>
      <div className="content">
        <div className="page-head">
          <div>
            <Link to="/workflows" className="crumb">← Agent runs</Link>
            <div className="page-eyebrow" style={{ marginTop: 6 }}>
              {run.definition_key} · version {run.definition_version}
            </div>
            <h1 style={{ marginTop: 3 }}>{subject?.label ?? run.subject_id}</h1>
            <p className="page-sub">
              Started {timeAgo(run.started_at ?? run.created_at)} · current node{" "}
              <span className="mono">{run.current_node}</span>
              {run.waiting_for && <> · waiting for <span className="mono">{run.waiting_for}</span></>}
            </p>
            <div className="tiny muted-2 mono" style={{ marginTop: 4 }}>{run.id}</div>
          </div>
          <div className="row wrap">
            <StatusBadge status={run.status} />
            {run.status === "failed" && (
              <button
                className="btn sm"
                onClick={async () => {
                  try {
                    await api.retryRun(run.id);
                    toast.show("Run rescheduled");
                    detail.reload();
                  } catch (err) {
                    toast.show(err instanceof Error ? err.message : "Retry failed", true);
                  }
                }}
              >
                Retry run
              </button>
            )}
          </div>
        </div>

        <div className="grid-4">
          <Kpi label="Steps" value={run.usage.steps ?? 0} foot={`${steps.length} step records`} />
          <Kpi label="Retries" value={run.usage.retries ?? 0} foot="bounded by max_attempts" />
          <Kpi label="Tokens" value={(run.usage.tokens ?? 0).toLocaleString()} foot="metered per step" />
          <Kpi label="Cost" value={`$${(run.usage.cost_usd ?? 0).toFixed(4)}`} foot="budget-capped" />
        </div>

        {run.error && (
          <div className="card" style={{ borderColor: "rgba(240,97,111,0.4)" }}>
            <div className="card-body">
              <div className="row">
                <Badge tone="bad">{run.error.kind}</Badge>
                <span style={{ fontWeight: 550 }}>{run.error.message}</span>
              </div>
              <p className="small muted" style={{ marginTop: 6 }}>
                Terminal failures stop the run rather than retrying blindly. Fix the cause, then retry —
                committed steps are never re-applied.
              </p>
            </div>
          </div>
        )}

        <div className="grid-2" style={{ gridTemplateColumns: "1.4fr 1fr", alignItems: "start" }}>
          <Card title="Execution timeline" subtitle="Committed steps and the append-only event stream that produced them">
            <RunTimeline steps={steps} events={events} />
          </Card>

          <div className="col">
            <Card title="Approvals" subtitle="Gates crossed by this run">
              {approvals.length === 0 ? (
                <Empty>No gates in this run.</Empty>
              ) : (
                <div className="col" style={{ gap: 8 }}>
                  {approvals.map((approval) => (
                    <div key={approval.id} className="row" style={{ gap: 8 }}>
                      <div style={{ flex: 1 }}>
                        <div className="small" style={{ fontWeight: 550 }}>{approval.title}</div>
                        <div className="tiny muted-2">
                          {approval.kind} · {approval.decided_at ? `decided ${timeAgo(approval.decided_at)}` : `due ${dateTime(approval.due_at)}`}
                        </div>
                      </div>
                      <Badge tone={approval.status === "approved" ? "ok" : approval.status === "rejected" ? "bad" : "warn"}>
                        {approval.status}
                      </Badge>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card title="Child runs" subtitle={`${children.length} spawned by fan-out`}>
              {children.length === 0 ? (
                <Empty>No child runs.</Empty>
              ) : (
                <div className="col" style={{ gap: 6 }}>
                  {children.slice(0, 12).map((child) => (
                    <Link key={child.id} to={`/workflows/${child.id}`} className="row small" style={{ gap: 8 }}>
                      <StatusBadge status={child.status} />
                      <span className="mono tiny muted-2">{child.id.slice(-8)}</span>
                      <span className="right tiny muted-2">{(child.usage.steps ?? 0)} steps</span>
                    </Link>
                  ))}
                  {children.length > 12 && (
                    <div className="tiny muted-2">+{children.length - 12} more</div>
                  )}
                </div>
              )}
            </Card>
          </div>
        </div>

        <Card title="Run context" subtitle="Snapshot persisted with the run — the replay source of truth">
          <details>
            <summary className="small muted" style={{ cursor: "pointer" }}>
              Show context JSON
            </summary>
            <pre className="mono" style={{ marginTop: 10, maxHeight: 320, overflow: "auto", background: "var(--surface-2)", padding: 12, borderRadius: 10 }}>
              {JSON.stringify(run.context ?? {}, null, 2)}
            </pre>
          </details>
        </Card>
      </div>
      {toast.node}
    </>
  );
}
