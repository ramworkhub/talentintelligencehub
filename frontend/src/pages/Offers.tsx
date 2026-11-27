import { useState } from "react";
import { Link } from "react-router-dom";
import { api, type OfferItem } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { dateTime, money, timeAgo } from "../lib/format";
import { Badge, Card, Drawer, Empty, Loading, StatusBadge } from "../components/ui";
import { EmptyState, FilterChips, PageHeader, StatCard, TableSkeleton } from "../components/PageKit";

const FILTERS = [
  { key: "", label: "All" },
  { key: "pending_approval", label: "Awaiting approval" },
  { key: "released", label: "Released" },
  { key: "accepted", label: "Accepted" },
  { key: "declined", label: "Declined" },
];

export function Offers() {
  const [status, setStatus] = useState("");
  const list = useAsync(() => api.offers({ status: status || undefined }), [status]);
  const [selected, setSelected] = useState<OfferItem | null>(null);

  const items = list.data?.items ?? [];
  const released = items.filter((item) => item.status === "released").length;
  const pending = items.filter((item) => ["draft", "pending_approval", "approved"].includes(item.status)).length;
  const declined = items.filter((item) => item.status === "declined").length;

  return (
    <>
      <div className="content">
        <PageHeader
          eyebrow="Hiring"
          title="Offers"
          description="Compensation is never released autonomously. Every offer carries a compensation approval, a letter, and an audit trail of who authorised it."
          actions={<Link className="btn sm primary" to="/approvals">Offer approvals →</Link>}
        />

        <div className="grid-4">
          <StatCard
            label="Pipeline value"
            value={money(list.data?.pipeline_value ?? 0)}
            foot="released + awaiting approval"
          />
          <StatCard label="Released" value={released} foot="sent to candidate" />
          <StatCard label="Awaiting approval" value={pending} tone={pending ? "var(--warn)" : undefined} foot="compensation gate" />
          <StatCard label="Declined" value={declined} foot="reason captured on the offer" />
        </div>

        <Card bodyClass="tight">
          <div style={{ padding: "4px 4px 10px" }}>
            <FilterChips options={FILTERS} value={status} onChange={setStatus} />
          </div>
          {list.loading && !list.data ? (
            <TableSkeleton />
          ) : list.error ? (
            <Empty>{list.error}</Empty>
          ) : items.length === 0 ? (
            <EmptyState
              icon="dollar"
              title="No offers yet"
              body="An offer is drafted from the candidate profile once an interview is complete; it then waits for compensation approval before release."
              action={<Link className="btn sm" to="/interviews">Go to interviews</Link>}
            />
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Candidate</th>
                  <th>Role</th>
                  <th>CTC</th>
                  <th>Status</th>
                  <th>Approval</th>
                  <th>Released</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {items.map((offer) => (
                  <tr key={offer.id} className="clickable" onClick={() => setSelected(offer)}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{offer.candidate.name}</div>
                      <div className="tiny muted-2">{offer.candidate.title}</div>
                    </td>
                    <td className="small muted">{offer.requisition.title}</td>
                    <td className="mono">{money(offer.ctc)}</td>
                    <td><StatusBadge status={offer.status} /></td>
                    <td>
                      {offer.approval ? (
                        <Badge tone={offer.approval.status === "approved" ? "ok" : offer.approval.status === "pending" ? "warn" : "bad"}>
                          {offer.approval.status}
                        </Badge>
                      ) : (
                        <span className="tiny muted-2">—</span>
                      )}
                    </td>
                    <td className="tiny muted-2">{offer.released_at ? timeAgo(offer.released_at) : "—"}</td>
                    <td className="right">
                      <Link
                        className="btn sm ghost"
                        to={`/candidates/${offer.candidate.id}`}
                        onClick={(event) => event.stopPropagation()}
                      >
                        Profile
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </div>

      <Drawer
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        title={selected?.candidate.name ?? "Offer"}
        subtitle={selected ? `${selected.requisition.title} · ${money(selected.ctc)}` : undefined}
      >
        {selected && (
          <>
            <div className="row wrap">
              <StatusBadge status={selected.status} />
              <span className="small muted">stage: {selected.application_stage}</span>
              {selected.approval && (
                <Badge tone={selected.approval.status === "approved" ? "ok" : "warn"}>
                  approval {selected.approval.status}
                </Badge>
              )}
            </div>

            <div className="grid-2" style={{ gap: 12 }}>
              <div>
                <div className="kpi-label">Annual CTC</div>
                <div style={{ fontSize: 22, fontWeight: 650 }}>{money(selected.ctc)}</div>
              </div>
              <div>
                <div className="kpi-label">Breakup</div>
                <div className="small muted">
                  fixed {money(Number(selected.breakup?.fixed ?? 0))} · variable{" "}
                  {money(Number(selected.breakup?.variable ?? 0))}
                </div>
              </div>
            </div>

            <Card title="Offer letter" bodyClass="tight">
              <pre
                className="small"
                style={{
                  margin: 0,
                  whiteSpace: "pre-wrap",
                  fontFamily: "var(--font)",
                  color: "var(--muted)",
                  maxHeight: 320,
                  overflowY: "auto",
                }}
              >
                {(selected.breakup?.letter as string) || "No letter stored on this offer."}
              </pre>
            </Card>

            <div className="row wrap">
              <Link className="btn sm" to={`/candidates/${selected.candidate.id}`}>Open profile</Link>
              {selected.approval?.status === "pending" && (
                <Link className="btn sm primary" to="/approvals">Decide approval →</Link>
              )}
              {selected.released_at && (
                <span className="tiny muted-2">released {dateTime(selected.released_at)}</span>
              )}
            </div>

            <p className="tiny muted-2">
              Release is a policy-gated tool: the engine checks an approved compensation gate before the
              letter can leave the system, and records the provider response.
            </p>
          </>
        )}
      </Drawer>
    </>
  );
}
