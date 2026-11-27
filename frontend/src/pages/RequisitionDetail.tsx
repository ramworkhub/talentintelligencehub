import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type Application } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { STAGES, STAGE_LABEL, dateTime, initials, money, scoreTone, timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, StatusBadge, Tabs, useToast } from "../components/ui";
import { ConfirmDialog, EmptyState, FilterChips, PageHeader, StatCard } from "../components/PageKit";
import { ApplicationDrawer } from "../components/ApplicationDrawer";
import { RunTimeline } from "../components/RunTimeline";

const TABS = [
  { key: "pipeline", label: "Pipeline" },
  { key: "applications", label: "Applications" },
  { key: "interviews", label: "Interviews" },
  { key: "offers", label: "Offers" },
  { key: "brief", label: "Brief & criteria" },
  { key: "run", label: "Agent run" },
  { key: "approvals", label: "Approvals" },
];

const ACTIVE = ["created", "running", "waiting_children", "waiting_signal", "waiting_approval", "paused_budget"];

export function RequisitionDetail() {
  const { id = "" } = useParams();
  const detail = useAsync(() => api.requisition(id), [id]);
  const runDetail = useAsync(
    () => (detail.data?.run ? api.run(detail.data.run.id) : Promise.resolve(null)),
    [detail.data?.run?.id],
  );
  const interviewList = useAsync(() => api.interviews({ requisition_id: id }), [id]);
  const offerList = useAsync(() => api.offers(), [id]);
  const toast = useToast();
  const [tab, setTab] = useState("pipeline");
  const [stageFilter, setStageFilter] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [launching, setLaunching] = useState(false);
  const [confirmClose, setConfirmClose] = useState(false);

  const run = detail.data?.run;
  const live = run ? ACTIVE.includes(run.status) : false;

  useEffect(() => {
    if (!live) return;
    const timer = window.setInterval(() => {
      detail.reload();
      runDetail.reload();
    }, 4000);
    return () => window.clearInterval(timer);
  }, [live, detail.reload, runDetail.reload]);

  const applications = detail.data?.applications ?? [];
  const grouped = useMemo(() => {
    const map: Record<string, Application[]> = {};
    STAGES.forEach((stage) => (map[stage] = []));
    applications.forEach((app) => {
      // `shortlisted` stays true after a candidate advances; only screened candidates belong in
      // the approved bucket. Stage is the source of truth for everything past that point.
      const key = app.stage === "screened" && app.shortlisted ? "approved" : app.stage;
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
  const offers = (offerList.data?.items ?? []).filter((offer) => offer.requisition.id === req.id);
  const interviews = interviewList.data?.items ?? [];
  const filteredApps = stageFilter
    ? applications.filter((app) => app.stage === stageFilter || (stageFilter === "approved" && app.shortlisted))
    : applications;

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

  const close = async () => {
    try {
      await api.closeRequisition(req.id, "closed from requisition page");
      toast.show("Requisition closed; active runs cancelled");
      setConfirmClose(false);
      detail.reload();
    } catch (err) {
      toast.show(err instanceof Error ? err.message : "Close failed", true);
    }
  };

  return (
    <>
      <div className="content">
        <div className="page-head">
          <div style={{ minWidth: 0 }}>
            <div className="row" style={{ gap: 8 }}>
              <Link to="/requisitions" className="crumb">← Requisitions</Link>
              {live && (
                <span className="badge info">
                  <span className="pip" /> live · {run?.current_node?.replace(/_/g, " ")}
                </span>
              )}
              {req.priority === "high" && <Badge tone="warn">priority</Badge>}
            </div>
            <h1 style={{ marginTop: 6 }}>{req.title}</h1>
            <div className="row wrap small muted" style={{ marginTop: 4 }}>
              <span>{req.client || "Internal"}</span>
              <span>· {req.location} · {req.work_mode}</span>
              <span>· {req.min_experience}–{req.max_experience} years</span>
              <span>· {req.positions} position{req.positions === 1 ? "" : "s"}</span>
              <span>· created {timeAgo(req.created_at)}</span>
            </div>
          </div>
          <div className="row wrap">
            <StatusBadge status={req.status} />
            <button className="btn sm ghost" onClick={() => { detail.reload(); runDetail.reload(); }}>Refresh</button>
            {req.status === "draft" && (
              <button className="btn sm primary" onClick={launch} disabled={launching}>
                {launching ? "Launching…" : "Launch pipeline"}
              </button>
            )}
            {pendingApproval && <Link className="btn sm" to="/approvals">Review approval →</Link>}
            {req.status !== "closed" && req.status !== "draft" && (
              <button className="btn sm danger" onClick={() => setConfirmClose(true)}>Close</button>
            )}
          </div>
        </div>

        <div className="grid-4">
          <StatCard
            label="Sourced"
            value={applications.length}
            foot={Object.entries(detail.data.sourcing).map(([key, count]) => `${key} ${count}`).join(" · ") || "no channel data"}
          />
          <StatCard label="Shortlisted" value={(grouped["approved"] ?? []).length} foot="human-approved, not yet contacted" />
          <StatCard
            label="In conversation"
            value={applications.filter((app) => ["contacted", "responded", "interview"].includes(app.stage)).length}
            foot={`${applications.filter((app) => app.outcome?.intent === "interested").length} interested`}
          />
          <StatCard
            label="Pipeline"
            value={run ? run.status.replace(/_/g, " ") : "not launched"}
            foot={run ? `${run.current_node} · v${run.definition_version}` : "draft"}
            tone={run?.status === "failed" ? "var(--bad)" : undefined}
          />
        </div>

        <Card bodyClass="tight">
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
                {applications.length === 0 ? (
                  <EmptyState
                    icon="users"
                    title={req.status === "draft" ? "Pipeline not launched" : "Sourcing in progress"}
                    body={
                      req.status === "draft"
                        ? "Launch the pipeline to extract criteria, get JD approval, and source from the simulated connectors."
                        : "The sourcing agent is querying connectors; candidates appear here as they are normalised."
                    }
                    action={
                      req.status === "draft" ? (
                        <button className="btn sm primary" onClick={launch} disabled={launching}>
                          Launch pipeline
                        </button>
                      ) : undefined
                    }
                  />
                ) : (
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
                  </div>
                )}
              </>
            )}

            {tab === "applications" && (
              <>
                <div style={{ paddingBottom: 10 }}>
                  <FilterChips
                    options={[
                      { key: "", label: "All", count: applications.length },
                      ...STAGES.map((stage) => ({
                        key: stage,
                        label: STAGE_LABEL[stage],
                        count: (grouped[stage] ?? []).length,
                      })),
                    ]}
                    value={stageFilter}
                    onChange={setStageFilter}
                  />
                </div>
                <table className="table">
                  <thead>
                    <tr>
                      <th>Candidate</th>
                      <th>Score</th>
                      <th>Stage</th>
                      <th>Must-haves</th>
                      <th>Gaps</th>
                      <th>Notice</th>
                      <th>Updated</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {filteredApps.map((app) => (
                      <tr key={app.id}>
                        <td>
                          <Link to={`/candidates/${app.candidate_id}`} style={{ fontWeight: 600 }}>
                            {app.candidate?.full_name}
                          </Link>
                          <div className="tiny muted-2">{app.candidate?.current_title}</div>
                        </td>
                        <td><span className={`score-pill ${scoreTone(app.match_score)}`}>{Math.round(app.match_score ?? 0)}</span></td>
                        <td><StatusBadge status={app.stage} /></td>
                        <td className="tiny muted">{(app.match?.matched_skills ?? []).slice(0, 4).join(", ") || "—"}</td>
                        <td className="tiny" style={{ color: "var(--warn)", maxWidth: 220 }}>
                          {(app.match?.gaps ?? []).slice(0, 2).join("; ") || "—"}
                        </td>
                        <td className="mono">{app.candidate?.notice_days}d</td>
                        <td className="tiny muted-2">{timeAgo(app.stage_changed_at)}</td>
                        <td className="right">
                          <button className="btn sm ghost" onClick={() => setSelected(app.id)}>Review</button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}

            {tab === "interviews" && (
              <div className="col" style={{ gap: 8 }}>
                {interviewList.loading && !interviewList.data ? (
                  <Loading />
                ) : interviews.length === 0 ? (
                  <EmptyState icon="calendar" title="No interviews for this requisition" body="Interviews are created when a candidate replies interested and a slot is confirmed." />
                ) : (
                  interviews.map((interview) => (
                    <div key={interview.id} className="interview-row">
                      <div className="interview-time">
                        {new Date(interview.starts_at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}
                        <span>{new Date(interview.starts_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}</span>
                      </div>
                      <div>
                        <div className="row" style={{ gap: 8 }}>
                          <Link to={`/candidates/${interview.candidate.id}`} style={{ fontWeight: 600 }}>
                            {interview.candidate.name}
                          </Link>
                          <StatusBadge status={interview.status} />
                        </div>
                        <div className="tiny muted-2">{interview.candidate.title} · round {interview.round_no}</div>
                      </div>
                      <Link className="btn sm ghost row-actions" to="/interviews">Open →</Link>
                    </div>
                  ))
                )}
              </div>
            )}

            {tab === "offers" && (
              <div className="col" style={{ gap: 8 }}>
                {offerList.loading && !offerList.data ? (
                  <Loading />
                ) : offers.length === 0 ? (
                  <EmptyState icon="dollar" title="No offers yet" body="Draft an offer from a candidate profile once an interview has taken place." />
                ) : (
                  offers.map((offer) => (
                    <div key={offer.id} className="row" style={{ padding: 12, border: "1px solid var(--border-soft)", borderRadius: 10, background: "var(--surface-2)", gap: 10 }}>
                      <div style={{ flex: 1 }}>
                        <Link to={`/candidates/${offer.candidate.id}`} style={{ fontWeight: 600 }}>
                          {offer.candidate.name}
                        </Link>
                        <div className="tiny muted-2">{money(offer.ctc)} · {offer.candidate.title}</div>
                      </div>
                      <StatusBadge status={offer.status} />
                      {offer.approval?.status === "pending" && <Link className="btn sm" to="/approvals">Approve →</Link>}
                    </div>
                  ))
                )}
              </div>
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
                      <code className="mono" style={{ display: "block", padding: 10, background: "var(--surface-2)", borderRadius: 8, overflowX: "auto" }}>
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
                        {run.usage.steps ?? 0} steps · {run.usage.retries ?? 0} retries · ${(run.usage.cost_usd ?? 0).toFixed(4)}
                      </span>
                      <Link className="btn sm ghost right" to={`/workflows/${run.id}`}>Open in run explorer</Link>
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
                  <EmptyState icon="workflow" title="No run yet" body="Launch the requisition to start intake, JD drafting and sourcing." />
                )}
              </div>
            )}

            {tab === "approvals" && (
              <div className="col" style={{ gap: 8 }}>
                {approvals.length === 0 ? (
                  <EmptyState icon="shield" title="No approvals raised" body="Gates appear when the run reaches a decision reserved for a human." />
                ) : (
                  approvals.map((approval) => (
                    <div key={approval.id} className="row" style={{ padding: 12, border: "1px solid var(--border-soft)", borderRadius: 10, background: "var(--surface-2)", gap: 10 }}>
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

        <div className="tiny muted-2">
          Looking for the original brief? The full description stays on the requisition; the agent never rewrites it
          in place — JD versions are separate artefacts.
        </div>
      </div>

      <ApplicationDrawer
        applicationId={selected}
        onClose={() => setSelected(null)}
        onChanged={() => {
          detail.reload();
          runDetail.reload();
        }}
      />

      <ConfirmDialog
        open={confirmClose}
        title="Close this requisition?"
        body="Active runs will be cancelled. Applications and history are retained for audit."
        confirmLabel="Close requisition"
        busy={false}
        onConfirm={close}
        onClose={() => setConfirmClose(false)}
      />
      {toast.node}
    </>
  );
}
