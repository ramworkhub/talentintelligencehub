import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, type FeedbackInput, type InterviewItem } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { dateTime, timeAgo } from "../lib/format";
import { Badge, Card, Drawer, Empty, Loading, StatusBadge, useToast } from "../components/ui";
import { InterviewFeedbackForm, InterviewFeedbackSummary, feedbackFrom } from "../components/ApplicationDrawer";
import { EmptyState, FilterChips, PageHeader, StatCard } from "../components/PageKit";

const FILTERS = [
  { key: "", label: "All" },
  { key: "scheduled", label: "Scheduled" },
  { key: "proposed", label: "Awaiting confirmation" },
  { key: "completed", label: "Completed" },
  { key: "cancelled", label: "Cancelled" },
];

function dayKey(iso: string): string {
  return new Date(iso).toISOString().slice(0, 10);
}

function dayLabel(iso: string): string {
  const date = new Date(iso);
  const today = new Date();
  const tomorrow = new Date(today.getTime() + 86400000);
  if (date.toDateString() === today.toDateString()) return "Today";
  if (date.toDateString() === tomorrow.toDateString()) return "Tomorrow";
  return date.toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });
}

export function Interviews() {
  const [status, setStatus] = useState("");
  const list = useAsync(() => api.interviews({ status: status || undefined }), [status]);
  const [selected, setSelected] = useState<InterviewItem | null>(null);
  const [saving, setSaving] = useState(false);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);
  const [recorded, setRecorded] = useState<Record<string, FeedbackInput>>({});
  const toast = useToast();

  const openInterview = (interview: InterviewItem) => {
    setSelected(interview);
    setFeedbackError(null);
  };

  const closeInterview = () => {
    setSelected(null);
    setFeedbackError(null);
  };

  const submitFeedback = async (input: FeedbackInput) => {
    if (!selected) return;
    setSaving(true);
    setFeedbackError(null);
    try {
      await api.recordFeedback(selected.application_id, input);
      setRecorded((current) => ({ ...current, [selected.id]: input }));
      toast.show(`Feedback recorded — ${input.outcome}`);
      list.reload();
    } catch (err) {
      setFeedbackError(err instanceof Error ? err.message : "Could not record feedback");
    } finally {
      setSaving(false);
    }
  };

  const groups = useMemo(() => {
    const map = new Map<string, InterviewItem[]>();
    (list.data?.items ?? []).forEach((interview) => {
      const key = dayKey(interview.starts_at);
      map.set(key, [...(map.get(key) ?? []), interview]);
    });
    return [...map.entries()].sort((a, b) => (a[0] < b[0] ? 1 : -1));
  }, [list.data]);

  const scheduled = list.data?.items.filter((item) => item.status === "scheduled").length ?? 0;
  const proposed = list.data?.items.filter((item) => item.status === "proposed").length ?? 0;
  const selectedFeedback = selected ? recorded[selected.id] ?? selected : null;
  const selectedIsClosed = selected ? ["cancelled", "no_show"].includes(selected.status) : false;

  return (
    <>
      <div className="content">
        <PageHeader
          eyebrow="Hiring"
          title="Interviews"
          description="Every slot proposed by the scheduling agent, and every confirmation waiting on a recruiter. Times are shown in your local timezone."
          actions={
            <>
              <Link className="btn sm" to="/workflows?definition=candidate_outreach">Conversation runs →</Link>
              <Link className="btn sm primary" to="/approvals">Confirmations →</Link>
            </>
          }
        />

        <div className="grid-4">
          <StatCard label="Scheduled" value={scheduled} foot="calendar events created" />
          <StatCard label="Awaiting confirmation" value={proposed} tone={proposed ? "var(--warn)" : undefined} foot="recruiter gate" />
          <StatCard label="Completed" value={list.data?.items.filter((i) => i.status === "completed").length ?? 0} foot="feedback pending below" />
          <StatCard label="Cancelled / no-show" value={list.data?.items.filter((i) => ["cancelled", "no_show"].includes(i.status)).length ?? 0} />
        </div>

        <Card bodyClass="tight">
          <div style={{ padding: "4px 4px 10px" }}>
            <FilterChips options={FILTERS} value={status} onChange={setStatus} />
          </div>
          {list.loading && !list.data ? (
            <Loading label="Loading interviews" />
          ) : list.error ? (
            <Empty>{list.error}</Empty>
          ) : groups.length === 0 ? (
            <EmptyState
              icon="calendar"
              title="No interviews yet"
              body="A candidate reply marked interested triggers a scheduling run, which proposes mutually free slots and raises a confirmation gate."
              action={<Link className="btn sm primary" to="/workflows">See agent runs</Link>}
            />
          ) : (
            <div className="col" style={{ gap: 14 }}>
              {groups.map(([key, items]) => (
                <div className="day-group" key={key}>
                  <div className="day-label">{dayLabel(items[0].starts_at)}</div>
                  {items.map((interview) => (
                    <div
                      className="interview-row"
                      key={interview.id}
                      onClick={() => openInterview(interview)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(event) => event.key === "Enter" && openInterview(interview)}
                    >
                      <div className="interview-time">
                        {new Date(interview.starts_at).toLocaleTimeString(undefined, {
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                        <span>{interview.mode} · R{interview.round_no}</span>
                      </div>
                      <div style={{ minWidth: 0 }}>
                        <div className="row" style={{ gap: 8 }}>
                          <span style={{ fontWeight: 600 }}>{interview.candidate.name}</span>
                          <span className="tiny muted-2">{interview.candidate.title}</span>
                          {interview.score != null && (
                            <span className="score-pill">{Math.round(interview.score)}</span>
                          )}
                        </div>
                        <div className="tiny muted-2" style={{ marginTop: 2 }}>
                          {interview.requisition.title} · {interview.candidate.location} ·{" "}
                          {interview.interviewer_ids.length} interviewer
                          {interview.interviewer_ids.length === 1 ? "" : "s"}
                        </div>
                      </div>
                      <div className="row row-actions" style={{ gap: 6 }}>
                        <StatusBadge status={interview.status} />
                        <Link
                          className="btn sm ghost"
                          to={`/candidates/${interview.candidate.id}`}
                          onClick={(event) => event.stopPropagation()}
                        >
                          Profile
                        </Link>
                      </div>
                    </div>
                  ))}
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Drawer
        open={Boolean(selected)}
        onClose={closeInterview}
        title={selected?.candidate.name ?? "Interview"}
        subtitle={
          selected ? `${selected.requisition.title} · round ${selected.round_no} · ${selected.mode}` : undefined
        }
      >
        {selected && (
          <>
            <div className="row wrap">
              <StatusBadge status={selected.status} />
              <span className="small muted">{dateTime(selected.starts_at)}</span>
              <span className="small muted-2">→ {dateTime(selected.ends_at)}</span>
            </div>

            <Card title="Panel" bodyClass="tight">
              <div className="col" style={{ gap: 6 }}>
                {selected.interviewer_ids.map((id) => (
                  <div key={id} className="row small">
                    <div className="avatar" style={{ width: 26, height: 26 }}>{id.slice(-2).toUpperCase()}</div>
                    <span className="mono tiny muted-2">{id}</span>
                    <span className="badge right">interviewer</span>
                  </div>
                ))}
              </div>
            </Card>

            <Card title="Join details" bodyClass="tight">
              {selected.meeting_link ? (
                <a className="small" href={selected.meeting_link} target="_blank" rel="noreferrer">
                  {selected.meeting_link}
                </a>
              ) : (
                <span className="small muted-2">
                  No meeting link yet — it is created when the recruiter confirms the slot.
                </span>
              )}
            </Card>

            <Card title="Panel feedback" bodyClass="tight">
              {feedbackFrom(selectedFeedback) ? (
                <InterviewFeedbackSummary feedback={selectedFeedback} />
              ) : selectedIsClosed ? (
                <p className="small muted-2" style={{ margin: 0 }}>
                  This interview was {selected.status.replace(/_/g, " ")} — feedback cannot be recorded against it.
                </p>
              ) : (
                <div className="col" style={{ gap: 10 }}>
                  <p className="small muted" style={{ margin: 0 }}>
                    No scorecard submitted. A structured 1–5 scorecard is required before a hiring decision can be
                    recorded — it is captured against application{" "}
                    <span className="mono">{selected.application_id.slice(-10)}</span>.
                  </p>
                  <InterviewFeedbackForm
                    key={selected.id}
                    busy={saving}
                    error={feedbackError}
                    onSubmit={submitFeedback}
                  />
                </div>
              )}
            </Card>

            <div className="row">
              <Link className="btn sm" to={`/candidates/${selected.candidate.id}`}>Open profile</Link>
              {selected.application_id && (
                <Link className="btn sm ghost" to="/approvals">Confirmations →</Link>
              )}
              <span className="tiny muted-2 right">created {timeAgo(selected.starts_at)}</span>
            </div>
          </>
        )}
      </Drawer>
      {toast.node}
    </>
  );
}
