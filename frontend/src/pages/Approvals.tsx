import { useState } from "react";
import { Link } from "react-router-dom";
import { api, type Approval } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { dateTime, money, timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, useToast } from "../components/ui";
import { EmptyState, FilterChips, PageHeader } from "../components/PageKit";

export function Approvals() {
  const list = useAsync(() => api.approvals("pending"), []);
  const toast = useToast();
  const [notes, setNotes] = useState<Record<string, string>>({});

  const decide = async (approval: Approval, approved: boolean, decision?: Record<string, unknown>) => {
    try {
      await api.decide(approval.id, { approved, note: notes[approval.id] ?? "", decision });
      toast.show(approved ? "Approved — the run has resumed" : "Rejected — routed per workflow");
      list.reload();
    } catch (err) {
      toast.show(err instanceof Error ? err.message : "Decision failed", true);
    }
  };

  return (
    <>
      <div className="content">
        <PageHeader
          eyebrow="Hiring"
          title="Human-in-the-loop inbox"
          description="Every gate the agents cannot cross alone. Approvals are role-bound, time-boxed, and recorded with actor, note and a hash of the payload that was approved."
          actions={<button className="btn sm ghost" onClick={list.reload}>Refresh</button>}
        />

        <div className="grid-4">
          <div className="card kpi">
            <div className="kpi-label">Pending</div>
            <div className="kpi-value">{list.data?.items.length ?? 0}</div>
            <div className="kpi-foot">blocking agent progress</div>
          </div>
          <div className="card kpi">
            <div className="kpi-label">Escalated</div>
            <div className="kpi-value">{list.data?.items.filter((a) => a.status === "escalated").length ?? 0}</div>
            <div className="kpi-foot">SLA breached</div>
          </div>
          <div className="card kpi">
            <div className="kpi-label">You can decide</div>
            <div className="kpi-value">{list.data?.items.filter((a) => a.can_decide).length ?? 0}</div>
            <div className="kpi-foot">matching your role</div>
          </div>
          <div className="card kpi">
            <div className="kpi-label">Oldest</div>
            <div className="kpi-value" style={{ fontSize: 18 }}>
              {list.data?.items[0]?.created_at ? timeAgo(list.data.items[0].created_at) : "—"}
            </div>
            <div className="kpi-foot">waiting longest</div>
          </div>
        </div>

        {list.loading && !list.data ? (
          <Loading />
        ) : (list.data?.items.length ?? 0) === 0 ? (
          <Card>
            <EmptyState
              icon="shield"
              title="Nothing waiting"
              body="Gates appear here when a run reaches a decision that policy reserves for a human. Agents continue inside their envelope."
            />
          </Card>
        ) : (
          <div className="col" style={{ gap: 14 }}>
            {list.data!.items.map((approval) => (
              <ApprovalCard
                key={approval.id}
                approval={approval}
                note={notes[approval.id] ?? ""}
                onNote={(value) => setNotes((current) => ({ ...current, [approval.id]: value }))}
                onDecide={decide}
              />
            ))}
          </div>
        )}
      </div>
      {toast.node}
    </>
  );
}

function ApprovalCard({
  approval,
  note,
  onNote,
  onDecide,
}: {
  approval: Approval;
  note: string;
  onNote: (value: string) => void;
  onDecide: (approval: Approval, approved: boolean, decision?: Record<string, unknown>) => Promise<void>;
}) {
  const payload = approval.payload ?? {};
  const candidates: any[] = payload.candidates ?? [];
  const [selected, setSelected] = useState<string[]>(
    candidates.slice(0, 3).map((candidate) => candidate.application_id),
  );
  const [busy, setBusy] = useState(false);

  const toggle = (id: string) =>
    setSelected((current) =>
      current.includes(id) ? current.filter((value) => value !== id) : [...current, id],
    );

  const decide = async (approved: boolean) => {
    setBusy(true);
    const decision =
      approval.kind === "shortlist_approval" ? { selected } : approval.kind === "offer_approval" ? { letter: payload.letter } : {};
    await onDecide(approval, approved, decision);
    setBusy(false);
  };

  return (
    <section className="card">
      <header className="card-head">
        <div style={{ minWidth: 0 }}>
          <div className="row" style={{ gap: 8 }}>
            <h3>{approval.title}</h3>
            <Badge tone={approval.status === "escalated" ? "bad" : "warn"}>{approval.status}</Badge>
          </div>
          <div className="small muted" style={{ marginTop: 3 }}>
            {approval.subject_label || approval.subject?.title} · {approval.kind.replace(/_/g, " ")} · due{" "}
            {approval.due_at ? dateTime(approval.due_at) : "—"}
          </div>
        </div>
        <div className="row">
          <Badge tone="info">{approval.required_role.replace("_", " ")}</Badge>
          {approval.kind === "shortlist_approval" && (
            <button
              className="btn sm ok"
              disabled={busy || !approval.can_decide || selected.length === 0}
              onClick={() => decide(true)}
            >
              Approve {selected.length}
            </button>
          )}
          {approval.run && (
            <Link className="btn sm ghost" to={`/workflows/${approval.run.id}`}>
              Run →
            </Link>
          )}
        </div>
      </header>

      <div className="card-body col" style={{ gap: 14 }}>
        {approval.kind === "jd_approval" && (
          <div className="col" style={{ gap: 10 }}>
            <div className="small muted" style={{ whiteSpace: "pre-wrap" }}>
              {payload.jd?.summary}
            </div>
            <div className="row wrap">
              {(payload.jd?.must_have ?? []).map((skill: string) => (
                <span key={skill} className="skill-tag" style={{ color: "#b8cdff" }}>{skill}</span>
              ))}
            </div>
            <div className="grid-2" style={{ gap: 12 }}>
              <div>
                <div className="kpi-label" style={{ marginBottom: 4 }}>Knockouts</div>
                {(payload.criteria?.knockouts ?? []).map((item: string) => (
                  <div key={item} className="tiny muted">• {item}</div>
                ))}
              </div>
              <div>
                <div className="kpi-label" style={{ marginBottom: 4 }}>Screening questions</div>
                {(payload.criteria?.screening_questions ?? []).map((item: string) => (
                  <div key={item} className="tiny muted">• {item}</div>
                ))}
              </div>
            </div>
          </div>
        )}

        {approval.kind === "shortlist_approval" && (
          <div className="col" style={{ gap: 8 }}>
            <div className="row small muted">
              <span>{payload.summary}</span>
              <span className="right tiny muted-2">{selected.length} selected</span>
            </div>
            <div className="col" style={{ gap: 6 }}>
              {candidates.map((candidate) => {
                const checked = selected.includes(candidate.application_id);
                return (
                  <label
                    key={candidate.application_id}
                    className="row"
                    style={{
                      padding: 10,
                      border: `1px solid ${checked ? "rgba(91,140,255,0.45)" : "var(--border-soft)"}`,
                      borderRadius: 9,
                      background: checked ? "rgba(91,140,255,0.06)" : "var(--surface-2)",
                      gap: 10,
                      cursor: "pointer",
                    }}
                  >
                    <input type="checkbox" checked={checked} onChange={() => toggle(candidate.application_id)} />
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div className="row" style={{ gap: 8 }}>
                        <span style={{ fontWeight: 600 }}>{candidate.name}</span>
                        <span className="tiny muted-2">
                          {candidate.title} · {candidate.location} · {candidate.notice_days}d notice
                        </span>
                      </div>
                      <div className="tiny muted" style={{ marginTop: 2 }}>
                        {(candidate.matched_skills ?? []).slice(0, 5).join(" · ")}
                      </div>
                      {(candidate.gaps ?? []).length > 0 && (
                        <div className="tiny" style={{ color: "var(--warn)", marginTop: 2 }}>
                          {candidate.gaps.join("; ")}
                        </div>
                      )}
                    </div>
                    <span className="score-pill">{Math.round(candidate.score)}</span>
                  </label>
                );
              })}
            </div>
          </div>
        )}

        {approval.kind === "outreach_approval" && (
          <div className="col" style={{ gap: 10 }}>
            {(payload.drafts ?? []).map((draft: any) => (
              <div key={draft.application_id} style={{ padding: 12, border: "1px solid var(--border-soft)", borderRadius: 10, background: "var(--surface-2)" }}>
                <div className="row tiny muted-2">
                  <span>{draft.name}</span>
                  <span>· {draft.channel}</span>
                  <span className="right">{draft.status}</span>
                </div>
                <div className="small" style={{ fontWeight: 550, marginTop: 3 }}>{draft.subject}</div>
                <pre
                  className="small muted"
                  style={{ margin: "6px 0 0", whiteSpace: "pre-wrap", fontFamily: "var(--font)", maxHeight: 120, overflow: "hidden" }}
                >
                  {draft.body}
                </pre>
              </div>
            ))}
            <div className="tiny muted-2">
              Sending requires this approval because <span className="mono">agents.auto_outreach</span> is off.
            </div>
          </div>
        )}

        {approval.kind === "interview_confirm" && (
          <div className="row wrap">
            <div>
              <div className="kpi-label">Proposed slot</div>
              <div style={{ fontWeight: 600 }}>{dateTime(payload.interview?.starts_at)}</div>
              <div className="tiny muted-2">
                {dateTime(payload.interview?.starts_at)} → {dateTime(payload.interview?.ends_at)}
              </div>
            </div>
            <div className="right">
              <div className="kpi-label">Alternatives</div>
              <div className="tiny muted">
                {(payload.proposed ?? []).slice(1, 4).map((slot: any) => (
                  <div key={slot.starts_at}>{dateTime(slot.starts_at)}</div>
                ))}
              </div>
            </div>
          </div>
        )}

        {approval.kind === "offer_approval" && (
          <div className="col" style={{ gap: 8 }}>
            <div className="row">
              <div>
                <div className="kpi-label">Annual CTC</div>
                <div style={{ fontWeight: 650, fontSize: 20 }}>{money(payload.ctc)}</div>
              </div>
              <div className="right tiny muted-2">
                fixed {money(payload.breakup?.fixed)} · variable {money(payload.breakup?.variable)}
              </div>
            </div>
            <pre
              className="small muted"
              style={{ margin: 0, whiteSpace: "pre-wrap", fontFamily: "var(--font)", maxHeight: 160, overflow: "auto", background: "var(--surface-2)", padding: 12, borderRadius: 10 }}
            >
              {payload.letter}
            </pre>
            <div className="tiny muted-2">Releasing an offer always requires human authorisation.</div>
          </div>
        )}

        <div className="row" style={{ gap: 10, alignItems: "flex-end" }}>
          <div className="field" style={{ flex: 1 }}>
            <label>Decision note (recorded in the audit trail)</label>
            <input
              className="input"
              value={note}
              onChange={(event) => onNote(event.target.value)}
              placeholder="e.g. confirm notice negotiability before offer"
            />
          </div>
          <button className="btn danger" disabled={busy || !approval.can_decide} onClick={() => decide(false)}>
            Reject
          </button>
          <button
            className="btn ok"
            disabled={busy || !approval.can_decide || (approval.kind === "shortlist_approval" && selected.length === 0)}
            onClick={() => decide(true)}
          >
            {busy ? "Saving…" : "Approve"}
          </button>
        </div>
        {!approval.can_decide && (
          <div className="tiny" style={{ color: "var(--warn)" }}>
            Your role cannot decide this gate — sign in as {approval.required_role.replace("_", " ")}.
          </div>
        )}
        <div className="tiny muted-2">Raised {timeAgo(approval.created_at)}</div>
      </div>
    </section>
  );
}
