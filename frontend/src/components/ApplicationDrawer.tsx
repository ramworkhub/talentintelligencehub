import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Application } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { dateTime, money, pct, scoreTone, timeAgo } from "../lib/format";
import { Badge, Drawer, Empty, Loading, Progress, Spinner, StatusBadge, useToast } from "./ui";
import { ConfirmDialog } from "./PageKit";

const REPLIES = [
  {
    label: "Interested",
    text: "Thanks, I am interested. I can join in 30 days, current CTC is 22 LPA and I am looking for 28 LPA. Happy to speak this week.",
  },
  {
    label: "Negotiating",
    text: "Interested, but my notice period is 60 days and I would need 34 LPA to make the move.",
  },
  { label: "Not interested", text: "Thanks for reaching out, but I am not looking for a change right now." },
];

export function ApplicationDrawer({
  applicationId,
  onClose,
  onChanged,
}: {
  applicationId: string | null;
  onClose: () => void;
  onChanged?: () => void;
}) {
  const detail = useAsync(
    () => (applicationId ? api.application(applicationId) : Promise.resolve(null)),
    [applicationId],
  );
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [custom, setCustom] = useState("");
  const [confirmStage, setConfirmStage] = useState<"rejected" | "withdrawn" | null>(null);

  const setStage = async () => {
    if (!app || !confirmStage) return;
    setBusy("stage");
    try {
      await api.setStage(app.id, confirmStage, `manual ${confirmStage} from candidate drawer`);
      toast.show(`Application marked ${confirmStage}`);
      setConfirmStage(null);
      detail.reload();
      onChanged?.();
    } catch (err) {
      toast.show(err instanceof Error ? err.message : "Could not update stage", true);
    } finally {
      setBusy(null);
    }
  };

  useEffect(() => {
    setCustom("");
  }, [applicationId]);

  const app = detail.data?.application;
  const candidate = app?.candidate;
  const match = app?.match ?? {};

  const act = async (label: string, fn: () => Promise<unknown>) => {
    setBusy(label);
    try {
      await fn();
      toast.show(`${label} sent to the orchestration engine`);
      detail.reload();
      onChanged?.();
    } catch (err) {
      toast.show(err instanceof Error ? err.message : "Action failed", true);
    } finally {
      setBusy(null);
    }
  };

  return (
    <Drawer
      open={Boolean(applicationId)}
      onClose={onClose}
      title={candidate?.full_name ?? "Candidate"}
      subtitle={
        app ? (
          <span className="row" style={{ gap: 8 }}>
            <StatusBadge status={app.stage} />
            <span>{candidate?.current_title}</span>
            <span className="muted-2">· {candidate?.location}</span>
          </span>
        ) : null
      }
    >
      {detail.loading && !detail.data ? (
        <Loading label="Loading profile" />
      ) : !detail.data || !app ? (
        <Empty>{detail.error ?? "Not found"}</Empty>
      ) : (
        <>
          <div className="row">
            <Link className="btn sm" to={`/candidates/${app.candidate_id}`} onClick={onClose}>
              Open full profile →
            </Link>
            <span className="tiny muted-2 right">application {app.id.slice(-10)}</span>
          </div>

          <div className="grid-3" style={{ gap: 10 }}>
            <div className="kpi" style={{ padding: 0 }}>
              <div className="kpi-label">Match</div>
              <div className="kpi-value" style={{ fontSize: 24 }}>
                {app.match_score != null ? Math.round(app.match_score) : "—"}
                <span className="small muted-2">/100</span>
              </div>
            </div>
            <div>
              <div className="kpi-label">Experience</div>
              <div style={{ fontWeight: 600, marginTop: 4 }}>{candidate?.total_experience}y</div>
            </div>
            <div>
              <div className="kpi-label">Notice</div>
              <div style={{ fontWeight: 600, marginTop: 4 }}>{candidate?.notice_days} days</div>
            </div>
          </div>

          <div className="row wrap small muted">
            <span>{candidate?.current_employer || "—"}</span>
            <span>·</span>
            <span>{candidate?.email}</span>
            {candidate?.expected_ctc ? (
              <>
                <span>·</span>
                <span>expects {money(candidate.expected_ctc)}</span>
              </>
            ) : null}
          </div>

          {match.summary && (
            <div
              style={{
                padding: 12,
                border: "1px solid var(--border-soft)",
                borderRadius: 10,
                background: "var(--surface-2)",
              }}
            >
              <div className="row" style={{ marginBottom: 6 }}>
                <Badge tone={match.recommendation === "strong_match" ? "ok" : match.recommendation === "match" ? "info" : "warn"}>
                  {(match.recommendation ?? "unscored").replace("_", " ")}
                </Badge>
                <span className="tiny muted-2">confidence {pct(match.confidence)}</span>
              </div>
              <p className="small">{match.summary}</p>
            </div>
          )}

          {match.breakdown && (
            <div className="col" style={{ gap: 9 }}>
              <div className="row">
                <h3>Evidence coverage</h3>
                <span className="tiny muted-2 right">weighted score, not hire probability</span>
              </div>
              {Object.entries(match.breakdown).map(([key, value]) => (
                <div key={key}>
                  <div className="row small" style={{ marginBottom: 4 }}>
                    <span style={{ textTransform: "capitalize" }}>{key.replace(/_/g, " ")}</span>
                    <span className="muted-2 tiny">×{value.weight}</span>
                    <span className="mono right">{Math.round(value.score)}</span>
                  </div>
                  <Progress value={value.score} tone={value.score >= 75 ? "ok" : value.score >= 50 ? "" : "warn"} />
                  {value.evidence?.length > 0 && (
                    <div className="tiny muted-2" style={{ marginTop: 3 }}>
                      {value.evidence.slice(0, 3).join(" · ")}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          <div className="grid-2" style={{ gap: 10 }}>
            <div>
              <div className="kpi-label" style={{ marginBottom: 6 }}>Matched must-haves</div>
              <div className="skill-tags">
                {(match.matched_skills ?? []).map((skill) => (
                  <span key={skill} className="skill-tag" style={{ color: "#8fe8c4" }}>{skill}</span>
                ))}
                {(match.matched_skills ?? []).length === 0 && <span className="tiny muted-2">none</span>}
              </div>
            </div>
            <div>
              <div className="kpi-label" style={{ marginBottom: 6 }}>Not evidenced</div>
              <div className="skill-tags">
                {(match.missing_skills ?? []).map((skill) => (
                  <span key={skill} className="skill-tag" style={{ color: "#ffb3ba" }}>{skill}</span>
                ))}
                {(match.missing_skills ?? []).length === 0 && <span className="tiny muted-2">none</span>}
              </div>
            </div>
          </div>

          {app.screening && (
            <div>
              <h3 style={{ marginBottom: 8 }}>Screening</h3>
              <div className="row wrap" style={{ marginBottom: 6 }}>
                <Badge tone={app.screening.passed ? "ok" : "bad"}>
                  {app.screening.passed ? "passed" : "did not pass"}
                </Badge>
                {app.screening.needs_review && <Badge tone="warn">needs review</Badge>}
                {(app.screening.flags ?? []).slice(0, 4).map((flag) => (
                  <Badge key={flag}>{flag.replace(/_/g, " ")}</Badge>
                ))}
              </div>
              <p className="small muted">{app.screening.summary}</p>
            </div>
          )}

          {detail.data.communications.length > 0 && (
            <div>
              <h3 style={{ marginBottom: 8 }}>Conversation</h3>
              <div className="col" style={{ gap: 8 }}>
                {detail.data.communications.map((item: any) => (
                  <div
                    key={item.id}
                    style={{
                      padding: 10,
                      borderRadius: 10,
                      border: "1px solid var(--border-soft)",
                      background: item.direction === "inbound" ? "rgba(91,140,255,0.06)" : "var(--surface-2)",
                    }}
                  >
                    <div className="row tiny muted-2">
                      <span>{item.direction === "inbound" ? "Candidate" : "Recruiter agent"}</span>
                      <span>· {item.channel}</span>
                      <span>· {item.status}</span>
                      <span className="right">{timeAgo(item.sent_at ?? item.created_at)}</span>
                    </div>
                    <div className="small" style={{ fontWeight: 550, marginTop: 4 }}>{item.subject}</div>
                    <p className="small muted" style={{ marginTop: 4, whiteSpace: "pre-wrap" }}>
                      {item.body?.slice(0, 600)}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {detail.data.interviews.length > 0 && (
            <div>
              <h3 style={{ marginBottom: 8 }}>Interviews</h3>
              {detail.data.interviews.map((interview: any) => (
                <div key={interview.id} className="row small" style={{ padding: "6px 0" }}>
                  <Badge tone={interview.status === "scheduled" ? "ok" : "warn"}>{interview.status}</Badge>
                  <span>{dateTime(interview.starts_at)}</span>
                  <span className="muted-2">{interview.mode}</span>
                  {interview.meeting_link && (
                    <a className="tiny right" href={interview.meeting_link} target="_blank" rel="noreferrer">
                      join link
                    </a>
                  )}
                </div>
              ))}
            </div>
          )}

          {detail.data.offers.length > 0 && (
            <div>
              <h3 style={{ marginBottom: 8 }}>Offer</h3>
              {detail.data.offers.map((offer: any) => (
                <div key={offer.id} className="small">
                  <div className="row">
                    <Badge tone={offer.status === "released" ? "ok" : "warn"}>{offer.status}</Badge>
                    <span>{money(offer.ctc)}</span>
                  </div>
                </div>
              ))}
            </div>
          )}

          <div
            style={{
              borderTop: "1px solid var(--border-soft)",
              paddingTop: 14,
              display: "flex",
              flexDirection: "column",
              gap: 10,
            }}
          >
            <div className="row">
              <h3>Simulated candidate reply</h3>
              <span className="tiny muted-2 right">dev-only signal injection</span>
            </div>
            <div className="row wrap">
              {REPLIES.map((reply) => (
                <button
                  key={reply.label}
                  className="btn sm"
                  disabled={busy !== null}
                  onClick={() => act(`Reply (${reply.label})`, () => api.simulateReply(app.id, reply.text))}
                >
                  {busy === `Reply (${reply.label})` ? <Spinner /> : null}
                  {reply.label}
                </button>
              ))}
            </div>
            <div className="row">
              <input
                className="input"
                placeholder="Or type the candidate's reply…"
                value={custom}
                onChange={(event) => setCustom(event.target.value)}
              />
              <button
                className="btn"
                disabled={!custom.trim() || busy !== null}
                onClick={() => act("Reply", () => api.simulateReply(app.id, custom))}
              >
                Send
              </button>
            </div>
            {["interview", "responded", "approved", "contacted"].includes(app.stage) && (
              <button
                className="btn ok"
                disabled={busy !== null}
                onClick={() =>
                  act("Offer drafted", () => api.startOffer(app.id, candidate?.expected_ctc ?? undefined))
                }
              >
                {busy === "Offer drafted" ? <Spinner /> : null}
                Draft offer for approval
              </button>
            )}
            <div className="row wrap" style={{ gap: 8 }}>
              {["screened", "approved", "contacted", "responded", "interview"].includes(app.stage) && (
                <button className="btn sm danger" disabled={busy !== null} onClick={() => setConfirmStage("rejected")}>
                  Reject
                </button>
              )}
              {["sourced", "screened", "approved", "contacted", "responded", "interview", "offer"].includes(app.stage) && (
                <button className="btn sm" disabled={busy !== null} onClick={() => setConfirmStage("withdrawn")}>
                  Mark withdrawn
                </button>
              )}
            </div>
            <div className="tiny muted-2">
              Replies are treated as untrusted input: they can update intent, never grant a tool. Manual stage changes
              are audited and cancel any active conversation run.
            </div>
          </div>
        </>
      )}
      <ConfirmDialog
        open={confirmStage !== null}
        title={confirmStage === "rejected" ? "Reject this application?" : "Mark this application withdrawn?"}
        body="This is recorded against your user in the audit trail, and any active outreach run is cancelled."
        confirmLabel={confirmStage === "rejected" ? "Reject" : "Mark withdrawn"}
        busy={busy === "stage"}
        onConfirm={setStage}
        onClose={() => setConfirmStage(null)}
      />
      {toast.node}
    </Drawer>
  );
}
