import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, type CommunicationItem } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { dateTime, initials, timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, StatusBadge } from "../components/ui";
import { EmptyState, FilterChips, PageHeader, StatCard } from "../components/PageKit";

export function Communications() {
  const [direction, setDirection] = useState("");
  const list = useAsync(() => api.communications({ direction: direction || undefined }), [direction]);
  const waiting = useAsync(() => api.conversations(), []);
  const [selected, setSelected] = useState<CommunicationItem | null>(null);
  const thread = useAsync(
    () => (selected ? api.application(selected.application_id) : Promise.resolve(null)),
    [selected?.application_id],
  );

  const items = list.data?.items ?? [];
  const messages = useMemo(() => thread.data?.communications ?? [], [thread.data]);

  return (
    <>
      <div className="content">
        <PageHeader
          eyebrow="Hiring"
          title="Conversations"
          description="Outbound drafts, approved sends, and candidate replies. Messages are drafted by the engagement agent and only leave the system once policy allows."
          actions={
            <Link className="btn sm" to="/approvals">
              Outreach approvals →
            </Link>
          }
        />

        <div className="grid-4">
          <StatCard label="Messages" value={list.data?.total ?? 0} foot="last 150 events" />
          <StatCard label="Outbound" value={list.data?.outbound ?? 0} foot="sent or drafted" />
          <StatCard label="Inbound" value={list.data?.inbound ?? 0} foot="candidate replies" />
          <StatCard
            label="Waiting for reply"
            value={waiting.data?.total ?? 0}
            tone={waiting.data?.total ? "var(--warn)" : undefined}
            foot="72h window per candidate"
          />
        </div>

        {(waiting.data?.items.length ?? 0) > 0 && (
          <Card title="Awaiting a reply" subtitle="Scheduled timeout routes the run to a follow-up or close" bodyClass="tight">
            <div className="row wrap" style={{ gap: 8 }}>
              {waiting.data!.items.slice(0, 8).map((item) => (
                <Link
                  key={item.application_id}
                  to={`/candidates/${item.candidate.id}`}
                  className="chip"
                  style={{ padding: "7px 10px" }}
                >
                  <span style={{ fontWeight: 600 }}>{item.candidate.name}</span>
                  <span className="muted-2">· {item.requisition.title}</span>
                  <span className="tiny muted-2">timeout {timeAgo(item.reply_deadline)}</span>
                </Link>
              ))}
            </div>
          </Card>
        )}

        <Card bodyClass="tight">
          <div style={{ padding: "4px 4px 10px" }}>
            <FilterChips
              options={[
                { key: "", label: "All" },
                { key: "outbound", label: "Outbound" },
                { key: "inbound", label: "Inbound" },
              ]}
              value={direction}
              onChange={setDirection}
            />
          </div>

          {list.loading && !list.data ? (
            <Loading label="Loading messages" />
          ) : items.length === 0 ? (
            <EmptyState
              icon="message"
              title="No messages yet"
              body="Outreach is drafted after the shortlist gate is approved. Drafts appear here before they are sent."
              action={<Link className="btn sm" to="/approvals">Open HITL inbox</Link>}
            />
          ) : (
            <div className="split">
              <div className="list-pane">
                {items.map((item) => (
                  <div
                    key={item.id}
                    className={`feed-item ${selected?.id === item.id ? "active" : ""}`}
                    onClick={() => setSelected(item)}
                  >
                    <div className="row" style={{ gap: 8 }}>
                      <div className="avatar" style={{ width: 24, height: 24, fontSize: 10 }}>
                        {initials(item.candidate.name)}
                      </div>
                      <span style={{ fontWeight: 600, fontSize: 12.5 }}>{item.candidate.name}</span>
                      <span className="tiny muted-2 right">
                        {timeAgo(item.sent_at ?? item.created_at)}
                      </span>
                    </div>
                    <div className="small" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {item.subject || "(no subject)"}
                    </div>
                    <div className="row" style={{ gap: 5 }}>
                      <Badge tone={item.direction === "inbound" ? "info" : ""}>
                        {item.direction === "inbound" ? "reply" : "sent"}
                      </Badge>
                      <span className="tiny muted-2">{item.channel}</span>
                      <span className="tiny muted-2">· {item.status}</span>
                      {item.intent && <Badge tone={item.intent === "interested" ? "ok" : "warn"}>{item.intent.replace(/_/g, " ")}</Badge>}
                    </div>
                  </div>
                ))}
              </div>

              <div className="preview-pane">
                {!selected ? (
                  <EmptyState icon="mail" title="Select a message" body="Pick a conversation on the left to see the full thread." />
                ) : (
                  <div className="col" style={{ gap: 14 }}>
                    <div className="row" style={{ gap: 10 }}>
                      <div className="avatar">{initials(selected.candidate.name)}</div>
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontWeight: 600 }}>{selected.candidate.name}</div>
                        <div className="tiny muted-2">
                          {selected.candidate.title} · {selected.requisition.title}
                        </div>
                      </div>
                      <div className="right row" style={{ gap: 6 }}>
                        <StatusBadge status={selected.application_stage} />
                        <Link className="btn sm ghost" to={`/candidates/${selected.candidate.id}`}>
                          Profile
                        </Link>
                      </div>
                    </div>

                    {thread.loading && !thread.data ? (
                      <Loading label="Loading thread" />
                    ) : (
                      <div className="col" style={{ gap: 10 }}>
                        {messages.map((message) => (
                          <div key={message.id}>
                            <div className="row tiny muted-2" style={{ marginBottom: 4 }}>
                              <span>{message.direction === "inbound" ? selected.candidate.name : "Talent agent"}</span>
                              <span>· {message.channel}</span>
                              <span>· {message.status}</span>
                              <span className="right">{dateTime(message.sent_at ?? message.created_at)}</span>
                            </div>
                            <div className={`bubble ${message.direction === "inbound" ? "inbound" : "outbound"}`}>
                              {message.subject && message.direction === "outbound" && (
                                <div style={{ fontWeight: 600, marginBottom: 6 }}>{message.subject}</div>
                              )}
                              {message.body}
                            </div>
                          </div>
                        ))}
                        {messages.length === 0 && <Empty>No messages on this thread.</Empty>}
                      </div>
                    )}

                    <div className="tiny muted-2">
                      Replies are classified into intent (interested, negotiating, not interested, opt-out). An
                      opt-out is honoured permanently and blocks every future send for this candidate.
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
        </Card>
      </div>
    </>
  );
}
