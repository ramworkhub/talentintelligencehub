import type { Event, Step } from "../lib/api";
import { dateTime, timeAgo } from "../lib/format";
import { Badge, Empty } from "./ui";

const STEP_TONE: Record<string, string> = {
  committed: "ok",
  failed: "bad",
  running: "info",
  waiting: "warn",
  skipped: "",
};

export function RunTimeline({
  steps,
  events,
}: {
  steps: Step[];
  events?: Event[];
}) {
  if (steps.length === 0) return <Empty>No steps yet — the run has not started.</Empty>;
  return (
    <div className="col" style={{ gap: 18 }}>
      <div className="timeline">
        {steps.map((step) => (
          <div key={step.id} className="tl-item">
            <div className={`tl-dot ${STEP_TONE[step.status] ?? ""}`}>
              {step.status === "committed" ? "✓" : step.status === "failed" ? "!" : "·"}
            </div>
            <div className="tl-body">
              <div className="row" style={{ gap: 8 }}>
                <span className="tl-title">
                  {step.agent ? step.agent.replace(/_/g, " ") : step.node.replace(/_/g, " ")}
                </span>
                <Badge tone={STEP_TONE[step.status] ?? ""}>{step.status}</Badge>
                <span className="tiny muted-2">
                  {step.node}
                  {step.attempt > 1 ? ` · attempt ${step.attempt}` : ""}
                </span>
                <span className="tiny muted-2 right">
                  {step.duration_ms != null ? `${step.duration_ms}ms` : timeAgo(step.started_at)}
                </span>
              </div>
              {step.output?.notes && <div className="small muted" style={{ marginTop: 3 }}>{step.output.notes}</div>}
              {step.output?.summary && !step.output?.notes && (
                <div className="small muted" style={{ marginTop: 3 }}>{step.output.summary}</div>
              )}
              {step.error && (
                <div className="small" style={{ color: "var(--bad)", marginTop: 4 }}>
                  {step.error.kind}: {step.error.message}
                </div>
              )}
              {(step.output?.metrics || step.tokens > 0) && (
                <div className="tiny muted-2 mono" style={{ marginTop: 4 }}>
                  {step.tokens > 0 && `${step.tokens} tok · `}
                  {step.cost_usd > 0 && `$${step.cost_usd.toFixed(4)} · `}
                  {step.output?.metrics ? JSON.stringify(step.output.metrics).slice(0, 140) : ""}
                </div>
              )}
            </div>
          </div>
        ))}
      </div>

      {events && events.length > 0 && (
        <div>
          <div className="row" style={{ marginBottom: 8 }}>
            <h3>Event log</h3>
            <span className="tiny muted-2 right">{events.length} append-only events</span>
          </div>
          <div className="col" style={{ gap: 0 }}>
            {events.slice(-25).map((event) => (
              <div
                key={event.id}
                className="row small"
                style={{ padding: "6px 0", borderBottom: "1px solid var(--border-soft)", gap: 10 }}
              >
                <span className="mono muted-2" style={{ width: 34 }}>{event.seq}</span>
                <span style={{ minWidth: 150 }}>{event.type}</span>
                <span className="tiny muted-2" style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {JSON.stringify(event.payload).slice(0, 110)}
                </span>
                <span className="tiny muted-2">{dateTime(event.created_at)}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
