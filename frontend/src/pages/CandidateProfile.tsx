import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { dateTime, initials, money, timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, StatusBadge, Tabs } from "../components/ui";
import { PageHeader, StatCard } from "../components/PageKit";

const TABS = [
  { key: "overview", label: "Overview" },
  { key: "applications", label: "Applications" },
  { key: "conversation", label: "Conversation" },
  { key: "interviews", label: "Interviews" },
  { key: "resume", label: "Resume" },
];

export function CandidateProfile() {
  const { id = "" } = useParams();
  const detail = useAsync(() => api.candidate(id), [id]);
  const [tab, setTab] = useState("overview");

  if (detail.loading && !detail.data) return <Loading label="Loading candidate" />;
  if (detail.error || !detail.data)
    return <Card><Empty>{detail.error ?? "Candidate not found"}</Empty></Card>;

  const { candidate, applications, communications, interviews, sources, resume } = detail.data;
  const best = Math.max(0, ...applications.map((app: any) => app.match_score ?? 0));
  const current = applications[0];

  return (
    <>
      <div className="content">
        <div className="page-head">
          <div className="row" style={{ gap: 14, alignItems: "flex-start" }}>
            <div className="avatar" style={{ width: 52, height: 52, fontSize: 18, borderRadius: 14 }}>
              {initials(candidate.full_name)}
            </div>
            <div>
              <div className="page-eyebrow">Candidate profile</div>
              <h1 style={{ marginTop: 2 }}>{candidate.full_name}</h1>
              <div className="row wrap small muted" style={{ marginTop: 4 }}>
                <span>{candidate.current_title}</span>
                {candidate.current_employer && <span>· {candidate.current_employer}</span>}
                <span>· {candidate.location}</span>
                <span>· {candidate.total_experience}y total</span>
              </div>
              <div className="row wrap" style={{ gap: 6, marginTop: 8 }}>
                <Badge tone={candidate.consent?.basis ? "ok" : "warn"}>
                  consent: {String(candidate.consent?.basis ?? "unknown")}
                </Badge>
                {candidate.domains.map((domain: string) => (
                  <Badge key={domain} tone="violet">{domain}</Badge>
                ))}
                <Badge>{candidate.status}</Badge>
              </div>
            </div>
          </div>
          <div className="row wrap">
            <a className="btn sm" href={`mailto:${candidate.email}`}>Email</a>
            {current && (
              <Link className="btn sm primary" to={`/requisitions/${current.requisition_id}`}>
                Open requisition →
              </Link>
            )}
          </div>
        </div>

        <div className="grid-4">
          <StatCard label="Best match" value={best ? Math.round(best) : "—"} foot="evidence coverage" />
          <StatCard label="Applications" value={applications.length} foot="across requisitions" />
          <StatCard label="Notice period" value={`${candidate.notice_days}d`} foot="declared on profile" />
          <StatCard label="Expected CTC" value={money(candidate.expected_ctc)} foot={`current ${money(candidate.current_ctc)}`} />
        </div>

        <Card bodyClass="tight">
          <Tabs tabs={TABS} active={tab} onChange={setTab} />
          <div style={{ padding: 16 }}>
            {tab === "overview" && (
              <div className="grid-2" style={{ alignItems: "start" }}>
                <div className="col" style={{ gap: 16 }}>
                  <div>
                    <div className="kpi-label" style={{ marginBottom: 6 }}>Skills</div>
                    <div className="skill-tags">
                      {candidate.skills.map((skill: string) => (
                        <span key={skill} className="skill-tag" style={{ padding: "3px 8px" }}>{skill}</span>
                      ))}
                    </div>
                  </div>
                  <div>
                    <div className="kpi-label" style={{ marginBottom: 6 }}>Education</div>
                    {candidate.education.length === 0 && <div className="small muted-2">Not extracted.</div>}
                    {candidate.education.map((entry: any, index: number) => (
                      <div key={index} className="small muted">• {entry.raw ?? `${entry.degree} ${entry.field ?? ""}`}</div>
                    ))}
                  </div>
                  <div>
                    <div className="kpi-label" style={{ marginBottom: 6 }}>Contact</div>
                    <div className="small muted">{candidate.email}</div>
                    <div className="small muted">{candidate.phone}</div>
                  </div>
                </div>
                <div className="col" style={{ gap: 16 }}>
                  <div>
                    <div className="kpi-label" style={{ marginBottom: 6 }}>Source provenance</div>
                    {sources.length === 0 && <div className="small muted-2">No source records.</div>}
                    {sources.map((source: any, index: number) => (
                      <div key={index} className="row small" style={{ padding: "4px 0" }}>
                        <Badge tone="info">{source.channel}</Badge>
                        <span className="tiny muted-2 mono">{source.external_id}</span>
                        <span className="tiny muted-2 right">{timeAgo(source.retrieved_at)}</span>
                      </div>
                    ))}
                  </div>
                  <div>
                    <div className="kpi-label" style={{ marginBottom: 6 }}>Consent & privacy</div>
                    <div className="small muted">
                      Purpose: {String(candidate.consent?.purpose ?? "—")} · channel{" "}
                      {String(candidate.consent?.channel ?? "—")} · granted{" "}
                      {String(candidate.consent?.granted_at ?? "—")}
                    </div>
                    <div className="tiny muted-2" style={{ marginTop: 6 }}>
                      Protected attributes (age, gender, caste, photo, marital status) are not stored and cannot
                      be used in matching. Viewing this profile is written to the audit log.
                    </div>
                  </div>
                </div>
              </div>
            )}

            {tab === "applications" && (
              <table className="table">
                <thead>
                  <tr>
                    <th>Requisition</th>
                    <th>Score</th>
                    <th>Stage</th>
                    <th>Intent</th>
                    <th>Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {applications.map((app: any) => (
                    <tr key={app.id}>
                      <td>
                        <Link to={`/requisitions/${app.requisition_id}`} style={{ fontWeight: 550 }}>
                          {app.requisition_title || app.requisition_id}
                        </Link>
                      </td>
                      <td className="mono">{app.match_score != null ? Math.round(app.match_score) : "—"}</td>
                      <td><StatusBadge status={app.stage} /></td>
                      <td className="small muted">{app.outcome?.intent?.replace(/_/g, " ") ?? "—"}</td>
                      <td className="tiny muted-2">{timeAgo(app.stage_changed_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {tab === "conversation" && (
              <div className="col" style={{ gap: 12 }}>
                {communications.length === 0 && <Empty>No messages exchanged yet.</Empty>}
                {communications.map((message: any) => (
                  <div key={message.id}>
                    <div className="row tiny muted-2" style={{ marginBottom: 4 }}>
                      <span>{message.direction === "inbound" ? candidate.full_name : "Talent agent"}</span>
                      <span>· {message.channel}</span>
                      <span>· {message.status}</span>
                      <span className="right">{dateTime(message.sent_at ?? message.created_at)}</span>
                    </div>
                    <div className={`bubble ${message.direction === "inbound" ? "inbound" : "outbound"}`}>
                      {message.subject && <div style={{ fontWeight: 600, marginBottom: 6 }}>{message.subject}</div>}
                      {message.body}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {tab === "interviews" && (
              <table className="table">
                <thead>
                  <tr>
                    <th>When</th>
                    <th>Round</th>
                    <th>Mode</th>
                    <th>Status</th>
                    <th>Panel</th>
                  </tr>
                </thead>
                <tbody>
                  {interviews.length === 0 && (
                    <tr><td colSpan={5}><Empty>No interviews scheduled for this candidate.</Empty></td></tr>
                  )}
                  {interviews.map((interview: any) => (
                    <tr key={interview.id}>
                      <td className="small">{dateTime(interview.starts_at)}</td>
                      <td className="mono">{interview.round_no}</td>
                      <td className="small muted">{interview.mode}</td>
                      <td><StatusBadge status={interview.status} /></td>
                      <td className="tiny muted-2">{interview.interviewer_ids.join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {tab === "resume" && (
              <div>
                <div className="row small muted" style={{ marginBottom: 8 }}>
                  <span>{resume?.filename ?? "no file"}</span>
                  <span className="right tiny muted-2">stored as text in simulation</span>
                </div>
                <pre
                  className="small"
                  style={{
                    margin: 0,
                    whiteSpace: "pre-wrap",
                    fontFamily: "var(--mono)",
                    color: "var(--muted)",
                    maxHeight: 480,
                    overflowY: "auto",
                    background: "var(--surface-2)",
                    padding: 14,
                    borderRadius: 10,
                  }}
                >
                  {resume?.text || "No resume text stored."}
                </pre>
              </div>
            )}
          </div>
        </Card>
      </div>
    </>
  );
}
