import { useEffect, useId, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Application, type FeedbackInput } from "../lib/api";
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

const SCORE_FIELDS: { key: keyof FeedbackInput["scores"]; label: string }[] = [
  { key: "technical", label: "Technical" },
  { key: "communication", label: "Communication" },
  { key: "domain", label: "Domain" },
];

const OUTCOMES: FeedbackInput["outcome"][] = ["proceed", "hold", "reject"];

type ScoreMap = Record<keyof FeedbackInput["scores"], number>;

export interface NormalizedFeedback {
  scores: { label: string; value: number }[];
  outcome?: string;
  notes?: string;
  summary?: string;
}

export function outcomeTone(outcome?: string): string {
  if (!outcome) return "";
  const value = outcome.toLowerCase();
  if (["proceed", "recommend", "recommended", "approve", "approved"].includes(value)) return "ok";
  if (["reject", "rejected", "decline", "declined"].includes(value)) return "bad";
  return "warn";
}

function scoreBarTone(value: number): string {
  if (value >= 4) return "ok";
  if (value >= 3) return "";
  return "warn";
}

function normalizeFeedback(raw: unknown): NormalizedFeedback | null {
  if (!raw || typeof raw !== "object") return null;
  const source = raw as Record<string, any>;
  let scores: { label: string; value: number }[] = [];
  if (Array.isArray(source.scores)) {
    scores = source.scores
      .filter((entry: any) => entry && typeof entry.value === "number" && Number.isFinite(entry.value))
      .map((entry: any) => ({ label: String(entry.label ?? "score"), value: entry.value }));
  } else if (source.scores && typeof source.scores === "object") {
    scores = Object.entries(source.scores)
      .filter(([, value]) => typeof value === "number" && Number.isFinite(value))
      .map(([label, value]) => ({ label: label.replace(/_/g, " "), value: value as number }));
  }
  const outcome = typeof source.outcome === "string" && source.outcome ? source.outcome : undefined;
  const notes = typeof source.notes === "string" && source.notes.trim() ? source.notes.trim() : undefined;
  const summary = typeof source.summary === "string" && source.summary.trim() ? source.summary.trim() : undefined;
  if (scores.length === 0 && !outcome && !notes && !summary) return null;
  return { scores, outcome, notes, summary };
}

/** Accepts an interview row ({feedback, scorecard}), an application, or a raw feedback payload. */
export function feedbackFrom(source: unknown): NormalizedFeedback | null {
  if (!source || typeof source !== "object") return null;
  const record = source as Record<string, any>;
  return (
    normalizeFeedback(record.feedback) ??
    normalizeFeedback(record.scorecard) ??
    normalizeFeedback(record)
  );
}

export function InterviewFeedbackSummary({ feedback }: { feedback: any }) {
  const data = feedbackFrom(feedback);
  if (!data) return <p className="small muted-2" style={{ margin: 0 }}>No feedback recorded yet.</p>;
  const average = data.scores.length
    ? data.scores.reduce((total, score) => total + score.value, 0) / data.scores.length
    : null;
  return (
    <div
      style={{
        padding: 12,
        border: "1px solid var(--border-soft)",
        borderRadius: 10,
        background: "var(--surface-2)",
        display: "grid",
        gap: 9,
      }}
    >
      <div className="row wrap">
        {data.outcome ? <Badge tone={outcomeTone(data.outcome)}>outcome: {data.outcome}</Badge> : null}
        {average != null ? <span className="tiny muted-2 right">avg {average.toFixed(1)}/5</span> : null}
      </div>
      {data.scores.map((score) => (
        <div key={score.label}>
          <div className="row small" style={{ marginBottom: 3 }}>
            <span style={{ textTransform: "capitalize" }}>{score.label}</span>
            <span className="mono right">{score.value}/5</span>
          </div>
          <Progress value={(score.value / 5) * 100} tone={scoreBarTone(score.value)} />
        </div>
      ))}
      {data.summary ? (
        <p className="small muted" style={{ margin: 0, whiteSpace: "pre-wrap" }}>{data.summary}</p>
      ) : null}
      {data.notes ? (
        <p className="small" style={{ margin: 0, whiteSpace: "pre-wrap" }}>{data.notes}</p>
      ) : null}
    </div>
  );
}

export function InterviewFeedbackForm({
  onSubmit,
  busy = false,
  error,
}: {
  onSubmit: (input: FeedbackInput) => void;
  busy?: boolean;
  error?: string | null;
}) {
  const uid = useId();
  const [scores, setScores] = useState<ScoreMap>({ technical: 0, communication: 0, domain: 0 });
  const [outcome, setOutcome] = useState<FeedbackInput["outcome"] | "">("");
  const [notes, setNotes] = useState("");

  const complete = SCORE_FIELDS.every(({ key }) => scores[key] >= 1 && scores[key] <= 5);
  const valid = complete && outcome !== "";

  return (
    <div className="col" style={{ gap: 10 }}>
      <div className="grid-3" style={{ gap: 10 }}>
        {SCORE_FIELDS.map((field) => (
          <div className="field" key={field.key}>
            <label htmlFor={`${uid}-${field.key}`}>{field.label} (1–5)</label>
            <select
              id={`${uid}-${field.key}`}
              className="select"
              value={scores[field.key] || ""}
              disabled={busy}
              onChange={(event) =>
                setScores((current) => ({ ...current, [field.key]: Number(event.target.value) }))
              }
            >
              <option value="">—</option>
              {[1, 2, 3, 4, 5].map((value) => (
                <option key={value} value={value}>{value}</option>
              ))}
            </select>
          </div>
        ))}
      </div>
      <div className="field">
        <label htmlFor={`${uid}-outcome`}>Panel outcome</label>
        <select
          id={`${uid}-outcome`}
          className="select"
          value={outcome}
          disabled={busy}
          onChange={(event) => setOutcome(event.target.value as FeedbackInput["outcome"] | "")}
        >
          <option value="">Select an outcome</option>
          {OUTCOMES.map((value) => (
            <option key={value} value={value}>{value}</option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor={`${uid}-notes`}>Notes (optional)</label>
        <textarea
          id={`${uid}-notes`}
          className="textarea"
          style={{ minHeight: 76 }}
          value={notes}
          disabled={busy}
          onChange={(event) => setNotes(event.target.value)}
          placeholder="Signals from the panel, concerns to probe before the hiring decision…"
        />
      </div>
      {error ? (
        <div className="badge bad" style={{ padding: "8px 10px", whiteSpace: "pre-wrap" }}>{error}</div>
      ) : null}
      <div className="row" style={{ gap: 10 }}>
        <button
          className="btn primary"
          disabled={!valid || busy}
          onClick={() =>
            onSubmit({
              outcome: outcome as FeedbackInput["outcome"],
              scores: { technical: scores.technical, communication: scores.communication, domain: scores.domain },
              notes: notes.trim() || undefined,
            })
          }
        >
          {busy ? <Spinner /> : null}
          {busy ? "Saving…" : "Record feedback"}
        </button>
        <span className="tiny muted-2 right">
          {valid
            ? "Recorded against this interview and written to the audit trail."
            : "All three scores and an outcome are required."}
        </span>
      </div>
    </div>
  );
}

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
  const [feedbackBusy, setFeedbackBusy] = useState(false);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);
  const [localFeedback, setLocalFeedback] = useState<FeedbackInput | null>(null);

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
    setFeedbackError(null);
    setLocalFeedback(null);
  }, [applicationId]);

  const app = detail.data?.application;
  const candidate = app?.candidate;
  const match = app?.match ?? {};
  const interviews: any[] = detail.data?.interviews ?? [];
  const activeInterview: any | undefined = [...interviews]
    .filter((interview) => ["scheduled", "completed"].includes(interview?.status))
    .sort((a, b) => String(b?.starts_at ?? "").localeCompare(String(a?.starts_at ?? "")))[0];
  const existingFeedback =
    feedbackFrom(localFeedback) ??
    interviews.map((interview) => feedbackFrom(interview)).find((value) => value !== null) ??
    feedbackFrom((app as any)?.feedback) ??
    feedbackFrom((app as any)?.outcome) ??
    null;

  const submitFeedback = async (input: FeedbackInput) => {
    if (!app) return;
    setFeedbackBusy(true);
    setFeedbackError(null);
    try {
      await api.recordFeedback(app.id, input);
      setLocalFeedback(input);
      toast.show(`Feedback recorded — ${input.outcome}`);
      detail.reload();
      onChanged?.();
    } catch (err) {
      const message = err instanceof Error ? err.message : "Could not record feedback";
      setFeedbackError(message);
      toast.show(message, true);
    } finally {
      setFeedbackBusy(false);
    }
  };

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
            {interviews.length === 0 && (
              <Link className="btn sm ghost" to="/interviews" onClick={onClose}>
                Scheduling →
              </Link>
            )}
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

          {interviews.length > 0 && (
            <div>
              <div className="row" style={{ marginBottom: 8 }}>
                <h3>Interviews</h3>
                <Link className="tiny right" to="/interviews" onClick={onClose}>
                  Scheduling →
                </Link>
              </div>
              {interviews.map((interview: any) => (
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

          {(interviews.length > 0 || existingFeedback) && (
            <div>
              <div className="row" style={{ marginBottom: 8 }}>
                <h3>Interview feedback</h3>
                {activeInterview && (
                  <span className="tiny muted-2 right">
                    round {activeInterview.round_no ?? 1} · {dateTime(activeInterview.starts_at)}
                  </span>
                )}
              </div>
              {existingFeedback ? (
                <InterviewFeedbackSummary feedback={existingFeedback} />
              ) : activeInterview ? (
                <div className="col" style={{ gap: 10 }}>
                  <p className="small muted" style={{ margin: 0 }}>
                    No scorecard recorded yet. Capture the panel's 1–5 scores and outcome to unlock the hiring
                    decision gate.
                  </p>
                  <InterviewFeedbackForm
                    key={app.id}
                    busy={feedbackBusy}
                    error={feedbackError}
                    onSubmit={submitFeedback}
                  />
                </div>
              ) : (
                <p className="small muted-2" style={{ margin: 0 }}>
                  Feedback is captured once an interview is scheduled — use the Interviews page to propose or
                  confirm a slot.
                </p>
              )}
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
