import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type Application, type Run } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { STAGES, STAGE_LABEL, dateTime, initials, pct, scoreTone, timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, Progress, StatusBadge, Tabs, useToast } from "../components/ui";
import { PageHead } from "../components/Layout";
import { ApplicationDrawer } from "../components/ApplicationDrawer";
import { RunTimeline } from "../components/RunTimeline";

const TABS = [
  { key: "pipeline", label: "Pipeline" },
  { key: "shortlist", label: "Shortlist" },
  { key: "brief", label: "Brief & criteria" },
  { key: "run", label: "Agent run" },
  { key: "approvals", label: "Approvals" },
];

export function RequisitionDetail() {
  const { id = "" } = useParams();
  const detail = useAsync(() => api.requisition(id), [id]);
  const runDetail = useAsync(
    () => (detail.data?.run ? api.run(detail.data.run.id) : Promise.resolve(null)),
    [detail.data?.run?.id],
  );
  const toast = useToast();
  const [tab, setTab] = useState("pipeline");
  const [selected, setSelected] = useState<string | null>(null);
  const [launching, setLaunching] = useState(false);

  const run = detail.data?.run;
  const active = run && ["created", "running", "waiting_children", "waiting_signal", "waiting_approval", "paused_budget"].includes(run.status);

  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => {
      detail.reload();
      runDetail.reload();
    }, 4000);
    return () => window.clearInterval(timer);
  }, [active, detail.reload, runDetail.reload]);

  const applications = detail.data?.applications ?? [];
  const grouped = useMemo(() => {
    const map: Record<string, Application[]> = {};
    STAGES.forEach((stage) => (map[stage] = []));
    applications.forEach((app) => {
      const key = app.stage === "approved" || app.shortlisted ? "approved" : app.stage;
      if (map[key]) map[key].push(app);
    });
    Object.values(map).forEach((list) => list.sort((a, b) => (b.match_score ?? 0) - (a.match_score ?? 0)));
    return map;
  }, [applications]);

  if (detail.loading && !detail.data) return <Loading label="Loading requisition" />;
  if (detail.error || !detail.data) return <Card><Empty>{detail.error ?? "Not found"}</Empty></Card>;

  const req = detail.data.requisition;
  const approvals = detail.data.approvals;
  const pendingApproval = approvals.find((approval) => approval.status === "pending");

  const launch = async () => {
    setLaunching(true);
    try {
      await api.launchRequisition(req.id);
      toast.show("Pipeline launched — intake and JD agents are running");
      detail.reload();
    } catch (err) {
      toast.show(err instanceof Error ? err.message : "Launch failed", true);
    } finally {
      setLaunching(false);
    }
  };

  return (
    <>
      <div className="topbar">
        <Link to="/requisitions" className="crumb">← Requisitions</Link>
        <span className="muted-2">/</span>
        <span className="crumb">{req.title}</span>
        <div className="right row">
          {active && (
            <span className="badge info">
              <span className="pip" /> live · {run?.current_node?.replace(/_/g, " ")}
            </span>
          )}
          <button className="btn sm ghost" onClick={() => { detail.reload(); runDetail.reload(); }}>
            Refresh
          </button>
          {req.status === "draft" && (
            <button className="btn sm primary" onClick={launch} disabled={launching}>
              {launching ? "Launching…" : "Launch pipeline"}
            </button>
          )}
          {pendingApproval && (
            <Link className="btn sm" to="/approvals">
              Review approval →
            </Link>
          )}
        </div>
      </div>

      <div className="content">
        <PageHead
          title={req.title}
          crumb={`${req.client || "Internal"} · ${req.location} · ${req.work_mode}`}
          sub={req.description?.slice(0, 220)}
          actions={<StatusBadge status={req.status} />}
        />

        <div className="grid-4">
          <div className="card kpi">
            <div className="kpi-label">Sourced</div>
            <div className="kpi-value">{applications.length}</div>
            <div className="kpi-foot">
              {Object.entries(detail.data.sourcing)
                .map(([channel, count]) => `${channel} ${count}`)
                .join(" · ") || "no channel data"}
            </div>
          </div>
          <div className="card kpi">
            <div className="kpi-label">Shortlisted</div>
            <div className="kpi-value">{applications.filter((app) => app.shortlisted).length}</div>
            <div className="kpi-foot">human-approved to contact</div>
          </div>
          <div className="card kpi">
            <div className="kpi-label">In conversation</div>
            <div className="kpi-value">
              {applications.filter((app) => ["contacted", "responded", "interview"].includes(app.stage)).length}
            </div>
            <div className="kpi-foot">
              {applications.filter((app) => app.outcome?.intent === "interested").length} interested
            </div>
          </div>
          <div className="card kpi">
            <div className="kpi-label">Pipeline</div>
            <div className="kpi-value" style={{ fontSize: 20 }}>
              {run ? run.status.replace(/_/g, " ") : "not launched"}
            </div>
            <div className="kpi-foot">{run ? `${run.current_node} · v${run.definition_version}` : "draft"}</div>
          </div>
        </div>

        <Card bodyClass="tight" className="card">
          <Tabs tabs={TABS} active={tab} onChange={setTab} />
          <div style={{ paddingTop: 14 }}>
            {tab === "pipeline" && (
              <>
              <div className="row wrap" style={{ gap: 6, paddingBottom: 12 }}>
                {STAGES.map((stage) => (
                  <span key={stage} className={`badge ${(grouped[stage] ?? []).length > 0 ? "info" : ""}`}>
                    {STAGE_LABEL[stage]} {(grouped[stage] ?? []).length}
                  </span>
                ))}
              </div>
              <div className="kanban">
                {STAGES.filter((stage) => (grouped[stage] ?? []).length > 0).map((stage) => (
                  <div key={stage} className="column">
                    <div className="column-head">
                      <span className="column-title">{STAGE_LABEL[stage]}</span>
                      <span className="tiny muted-2">{(grouped[stage] ?? []).length}</span>
                    </div>
                    {(grouped[stage] ?? []).map((app) => (
                      <div key={app.id} className="candidate-card" onClick={() => setSelected(app.id)}>
                        <div className="cc-top">
                          <div style={{ minWidth: 0 }}>
                            <div className="cc-name">{app.candidate?.full_name}</div>
                            <div className="cc-meta">
                              {app.candidate?.current_title?.slice(0, 34)} · {app.candidate?.total_experience}y
                            </div>
                          </div>
                          <span className={`score-pill ${scoreTone(app.match_score)}`}>
                            {app.match_score != null ? Math.round(app.match_score) : "—"}
                          </span>
                        </div>
                        <div className="skill-tags">
                          {(app.match?.matched_skills ?? []).slice(0, 3).map((skill) => (
                            <span key={skill} className="skill-tag">{skill}</span>
                          ))}
                        </div>
                        <div className="row tiny muted-2">
                          <span>{app.candidate?.location}</span>
                          <span>·</span>
                          <span>{app.candidate?.notice_days}d notice</span>
                          {app.screening?.needs_review && <span className="right badge warn">review</span>}
                        </div>
                      </div>
                    ))}
                  </div>
                ))}
                {applications.length === 0 && (
                  <Empty>
                    No candidates yet. {req.status === "draft" ? "Launch the pipeline to source from the simulated connectors." : "Sourcing is in progress."}
                  </Empty>
                )}
              </div>
              </>
            )}

            {tab === "shortlist" && (
              <table className="table">
                <thead>
                  <tr>
                    <th>Candidate</th>
                    <th>Score</th>
                    <th>Must-haves matched</th>
                    <th>Gaps</th>
                    <th>Stage</th>
                    <th>Intent</th>
                  </tr>
                </thead>
                <tbody>
                  {applications.filter((app) => app.shortlisted).length === 0 ? (
                    <tr><td colSpan={6}><Empty>The shortlist gate has not been approved yet.</Empty></td></tr>
                  ) : (
                    applications
                      .filter((app) => app.shortlisted)
                      .map((app) => (
                        <tr key={app.id} className="clickable" onClick={() => setSelected(app.id)}>
                          <td>
                            <div style={{ fontWeight: 600 }}>{app.candidate?.full_name}</div>
                            <div className="tiny muted-2">{app.candidate?.current_title}</div>
                          </td>
                          <td className="mono">{Math.round(app.match_score ?? 0)}</td>
                          <td className="tiny muted">{(app.match?.matched_skills ?? []).join(", ") || "—"}</td>
                          <td className="tiny" style={{ color: "var(--warn)" }}>
                            {(app.match?.gaps ?? []).slice(0, 2).join("; ") || "—"}
                          </td>
                          <td><StatusBadge status={app.stage} /></td>
                          <td className="tiny muted">{app.outcome?.intent?.replace(/_/g, " ") ?? "—"}</td>
                        </tr>
                      ))
                  )}
                </tbody>
              </table>
            )}

            {tab === "brief" && (
              <div className="grid-2" style={{ alignItems: "start" }}>
                <div className="col">
                  <h3>Job description</h3>
                  <p className="small muted" style={{ whiteSpace: "pre-wrap" }}>
                    {req.jd?.summary || "The JD agent has not run yet."}
                  </p>
                  {req.jd?.responsibilities && (
                    <ul className="small muted" style={{ margin: 0, paddingLeft: 18 }}>
                      {req.jd.responsibilities.map((item) => <li key={item}>{item}</li>)}
                    </ul>
                  )}
                  <div className="row wrap" style={{ marginTop: 6 }}>
                    {(req.jd?.must_have ?? []).map((skill) => (
                      <span key={skill} className="skill-tag" style={{ color: "#b8cdff" }}>{skill}</span>
                    ))}
                  </div>
                </div>
                <div className="col">
                  <h3>Screening criteria</h3>
                  <div className="small muted">
                    Experience {req.min_experience}–{req.max_experience}y · notice ≤ {req.notice_preference}d ·{" "}
                    {req.positions} positions
                  </div>
                  <div>
                    <div className="kpi-label" style={{ marginBottom: 6 }}>Knockouts</div>
                    {(req.criteria.knockouts as string[] | undefined)?.map((item) => (
                      <div key={item} className="small muted" style={{ padding: "3px 0" }}>• {item}</div>
                    )) ?? <div className="tiny muted-2">Generated when intake completes.</div>}
                  </div>
                  <div>
                    <div className="kpi-label" style={{ marginBottom: 6 }}>Screening questions</div>
                    {(req.criteria.screening_questions as string[] | undefined)?.map((item) => (
                      <div key={item} className="small muted" style={{ padding: "3px 0" }}>• {item}</div>
                    ))}
                  </div>
                  {typeof req.criteria.boolean === "string" && req.criteria.boolean && (
                    <div>
                      <div className="kpi-label" style={{ marginBottom: 4 }}>Boolean query</div>
                      <code className="mono" style={{ display: "block", padding: 10, background: "var(--surface-2)", borderRadius: 8 }}>
                        {req.criteria.boolean as string}
                      </code>
                    </div>
                  )}
                </div>
              </div>
            )}

            {tab === "run" && (
              <div className="col" style={{ gap: 14 }}>
                {run ? (
                  <>
                    <div className="row wrap">
                      <Badge tone={run.status === "completed" ? "ok" : run.status === "failed" ? "bad" : "info"}>
                        {run.status.replace(/_/g, " ")}
                      </Badge>
                      <span className="mono tiny muted-2">{run.id}</span>
                      <span className="tiny muted-2">
                        {run.usage.steps ?? 0} steps · {run.usage.retries ?? 0} retries · $
                        {(run.usage.cost_usd ?? 0).toFixed(4)}
                      </span>
                      <Link className="btn sm ghost right" to={`/workflows/${run.id}`}>
                        Open in run explorer
                      </Link>
                    </div>
                    {run.error && (
                      <div className="badge bad" style={{ padding: "8px 10px" }}>
                        {run.error.kind}: {run.error.message}
                      </div>
                    )}
                    {runDetail.data ? (
                      <RunTimeline steps={runDetail.data.steps} events={runDetail.data.events} />
                    ) : (
                      <Loading label="Loading steps" />
                    )}
                  </>
                ) : (
                  <Empty>This requisition has no agent run yet. Launch it to start.</Empty>
                )}
              </div>
            )}

            {tab === "approvals" && (
              <div className="col" style={{ gap: 8 }}>
                {approvals.length === 0 ? (
                  <Empty>No approvals raised yet.</Empty>
                ) : (
                  approvals.map((approval) => (
                    <div
                      key={approval.id}
                      className="row"
                      style={{
                        padding: 12,
                        border: "1px solid var(--border-soft)",
                        borderRadius: 10,
                        background: "var(--surface-2)",
                        gap: 10,
                      }}
                    >
                      <div style={{ flex: 1 }}>
                        <div style={{ fontWeight: 550 }}>{approval.title}</div>
                        <div className="tiny muted-2">
                          {approval.kind} · {approval.required_role.replace("_", " ")} ·{" "}
                          {approval.decided_at ? `decided ${timeAgo(approval.decided_at)}` : `due ${dateTime(approval.due_at)}`}
                        </div>
                      </div>
                      <Badge tone={approval.status === "approved" ? "ok" : approval.status === "rejected" ? "bad" : "warn"}>
                        {approval.status}
                      </Badge>
                      {approval.status === "pending" && <Link className="btn sm" to="/approvals">Decide</Link>}
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        </Card>
      </div>

      <ApplicationDrawer
        applicationId={selected}
        onClose={() => setSelected(null)}
        onChanged={() => {
          detail.reload();
          runDetail.reload();
        }}
      />
      {toast.node}
    </>
  );
}
