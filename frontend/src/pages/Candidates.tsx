import { useState } from "react";
import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { STAGE_LABEL, scoreTone, timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, StatusBadge } from "../components/ui";
import { PageHead } from "../components/Layout";
import { ApplicationDrawer } from "../components/ApplicationDrawer";

const STAGE_FILTERS = ["", "sourced", "screened", "approved", "contacted", "responded", "interview", "offer"];

export function Candidates() {
  const [stage, setStage] = useState("");
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const list = useAsync(() => api.candidates({ stage: stage || undefined, q: q || undefined }), [stage, q]);

  return (
    <>
      <div className="topbar">
        <div className="crumb">Workspace / Candidates</div>
        <div className="right row">
          <span className="badge">{list.data?.total ?? 0} applications</span>
        </div>
      </div>
      <div className="content">
        <PageHead
          title="Candidate pipeline"
          sub="One candidate record per person, regardless of how many channels surfaced them. Scores show job-relevant evidence coverage — never a prediction about the person."
        />

        <div className="row wrap">
          {STAGE_FILTERS.map((value) => (
            <button
              key={value || "all"}
              className={`btn sm ${stage === value ? "primary" : "ghost"}`}
              onClick={() => setStage(value)}
            >
              {value ? STAGE_LABEL[value] ?? value : "All"}
            </button>
          ))}
          <input
            className="input"
            style={{ maxWidth: 260, marginLeft: "auto" }}
            placeholder="Search name, title or city…"
            value={q}
            onChange={(event) => setQ(event.target.value)}
          />
        </div>

        {list.loading && !list.data ? (
          <Loading />
        ) : (
          <Card bodyClass="tight">
            {list.error ? (
              <Empty>{list.error}</Empty>
            ) : (list.data?.items.length ?? 0) === 0 ? (
              <Empty>No candidates yet. Launch a requisition to source from the simulated connectors.</Empty>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Candidate</th>
                    <th>Requisition</th>
                    <th>Score</th>
                    <th>Experience</th>
                    <th>Location</th>
                    <th>Stage</th>
                    <th>Intent</th>
                    <th>Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {list.data!.items.map((app) => (
                    <tr key={app.id} className="clickable" onClick={() => setSelected(app.id)}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{app.candidate?.full_name}</div>
                        <div className="tiny muted-2">{app.candidate?.current_title}</div>
                      </td>
                      <td className="muted small">{app.requisition_title ?? "—"}</td>
                      <td>
                        <span className={`score-pill ${scoreTone(app.match_score)}`}>
                          {app.match_score != null ? Math.round(app.match_score) : "—"}
                        </span>
                      </td>
                      <td className="mono">{app.candidate?.total_experience}y</td>
                      <td className="muted small">{app.candidate?.location}</td>
                      <td><StatusBadge status={app.stage} /></td>
                      <td className="small">
                        {app.outcome?.intent ? (
                          <Badge tone={app.outcome.intent === "interested" ? "ok" : app.outcome.intent === "not_interested" ? "bad" : "warn"}>
                            {app.outcome.intent.replace(/_/g, " ")}
                          </Badge>
                        ) : (
                          <span className="tiny muted-2">—</span>
                        )}
                      </td>
                      <td className="tiny muted-2">{timeAgo(app.stage_changed_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
        )}
      </div>
      <ApplicationDrawer applicationId={selected} onClose={() => setSelected(null)} onChanged={list.reload} />
    </>
  );
}
