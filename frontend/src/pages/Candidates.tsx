import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { STAGE_LABEL, scoreTone, timeAgo } from "../lib/format";
import { Badge, Card, Empty, StatusBadge } from "../components/ui";
import { EmptyState, FilterChips, PageHeader, Pagination, TableSkeleton } from "../components/PageKit";

const STAGE_FILTERS = [
  { key: "", label: "All" },
  { key: "sourced", label: "Sourced" },
  { key: "screened", label: "Screened" },
  { key: "approved", label: "Shortlisted" },
  { key: "contacted", label: "Contacted" },
  { key: "responded", label: "Responded" },
  { key: "interview", label: "Interview" },
  { key: "offer", label: "Offer" },
  { key: "rejected", label: "Rejected" },
];

const PAGE_SIZE = 25;

export function Candidates() {
  const [stage, setStage] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(0);
  const list = useAsync(
    () =>
      api.candidates({
        stage: stage || undefined,
        q: q || undefined,
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
      }),
    [stage, q, page],
  );

  return (
    <div className="content">
      <PageHeader
        eyebrow="Hiring"
        title="Candidates"
        description="One record per person regardless of how many channels surfaced them. Scores express job-relevant evidence coverage — never a prediction about the person."
        actions={<span className="badge">{list.data?.total ?? 0} applications</span>}
      />

      <div className="toolbar" style={{ justifyContent: "space-between" }}>
        <FilterChips
          options={STAGE_FILTERS.map((filter) => ({
            ...filter,
            label: STAGE_LABEL[filter.key] ?? filter.label,
          }))}
          value={stage}
          onChange={(value) => {
            setStage(value);
            setPage(0);
          }}
        />
        <input
          className="input"
          style={{ maxWidth: 260 }}
          placeholder="Search name, title or city…"
          value={q}
          onChange={(event) => {
            setQ(event.target.value);
            setPage(0);
          }}
          aria-label="Search candidates"
        />
      </div>

      <Card bodyClass="tight">
        {list.loading && !list.data ? (
          <TableSkeleton rows={8} />
        ) : list.error ? (
          <Empty>{list.error}</Empty>
        ) : (list.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon="users"
            title={q || stage ? "No candidates match" : "No candidates yet"}
            body="Launch a requisition and sourcing will populate this list from the simulated connectors."
            action={<Link className="btn sm" to="/requisitions">Go to requisitions</Link>}
          />
        ) : (
          <>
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
                  <th />
                </tr>
              </thead>
              <tbody>
                {list.data!.items.map((app) => (
                  <tr key={app.id}>
                    <td>
                      <Link to={`/candidates/${app.candidate_id}`} style={{ fontWeight: 600 }}>
                        {app.candidate?.full_name}
                      </Link>
                      <div className="tiny muted-2">{app.candidate?.current_title}</div>
                    </td>
                    <td className="small muted">{app.requisition_title || "—"}</td>
                    <td>
                      <span className={`score-pill ${scoreTone(app.match_score)}`}>
                        {app.match_score != null ? Math.round(app.match_score) : "—"}
                      </span>
                    </td>
                    <td className="mono">{app.candidate?.total_experience}y</td>
                    <td className="muted small">{app.candidate?.location}</td>
                    <td><StatusBadge status={app.stage} /></td>
                    <td>
                      {app.outcome?.intent ? (
                        <Badge
                          tone={
                            app.outcome.intent === "interested"
                              ? "ok"
                              : app.outcome.intent === "not_interested"
                                ? "bad"
                                : "warn"
                          }
                        >
                          {app.outcome.intent.replace(/_/g, " ")}
                        </Badge>
                      ) : (
                        <span className="tiny muted-2">—</span>
                      )}
                    </td>
                    <td className="tiny muted-2">{timeAgo(app.stage_changed_at)}</td>
                    <td className="right">
                      <Link className="btn sm ghost" to={`/candidates/${app.candidate_id}`}>
                        Open
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pagination page={page} pageSize={PAGE_SIZE} total={list.data?.total ?? 0} onPage={setPage} />
          </>
        )}
      </Card>
    </div>
  );
}
