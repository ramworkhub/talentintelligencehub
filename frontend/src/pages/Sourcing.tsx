import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { money, pct, timeAgo } from "../lib/format";
import { Badge, Card, Empty, Loading, Progress, useToast } from "../components/ui";
import { PageHead } from "../components/Layout";

export function Sourcing() {
  const list = useAsync(() => api.connectors(), []);
  const toast = useToast();

  const toggle = async (key: string, enabled: boolean) => {
    try {
      await api.toggleConnector(key, enabled);
      toast.show(`${key} ${enabled ? "enabled" : "disabled"}`);
      list.reload();
    } catch (err) {
      toast.show(err instanceof Error ? err.message : "Could not update connector", true);
    }
  };

  return (
    <>
      <div className="topbar">
        <div className="crumb">Workspace / Sourcing</div>
        <div className="right row">
          <Badge tone="violet">simulated transport</Badge>
        </div>
      </div>
      <div className="content">
        <PageHead
          title="Sourcing hub"
          sub="Adapters implement one contract. Simulation is the default; switching a portal to live is a config change and a contract test that already exists."
        />

        {list.loading && !list.data ? (
          <Loading />
        ) : (
          <>
            <div className="grid-3">
              {list.data!.items.map((connector) => {
                const usage = connector.quota_per_day
                  ? Math.min(100, (connector.used_today / connector.quota_per_day) * 100)
                  : 0;
                return (
                  <section className="card" key={connector.key}>
                    <div className="card-head">
                      <div>
                        <h3>{connector.display_name}</h3>
                        <div className="tiny muted-2 mono">{connector.key}</div>
                      </div>
                      <div className="row" style={{ gap: 6 }}>
                        <Badge tone={connector.mode === "live" ? "ok" : "info"}>{connector.mode}</Badge>
                        <Badge tone={connector.health === "ok" ? "ok" : "warn"}>{connector.health}</Badge>
                      </div>
                    </div>
                    <div className="card-body col" style={{ gap: 12 }}>
                      <div>
                        <div className="row small" style={{ marginBottom: 5 }}>
                          <span className="muted">Daily quota</span>
                          <span className="mono right">
                            {connector.used_today} / {connector.quota_per_day}
                          </span>
                        </div>
                        <Progress value={usage} tone={usage > 85 ? "warn" : ""} />
                      </div>
                      <div className="row small">
                        <span className="muted">Cost per profile</span>
                        <span className="mono right">${connector.cost_per_profile.toFixed(2)}</span>
                      </div>
                      <div className="row small">
                        <span className="muted">Last sync</span>
                        <span className="right tiny muted-2">
                          {connector.last_sync_at ? timeAgo(connector.last_sync_at) : "never"}
                        </span>
                      </div>
                      <div className="row" style={{ marginTop: 2 }}>
                        <span className={`badge ${connector.enabled ? "ok" : ""}`}>
                          {connector.enabled ? "enabled" : "disabled"}
                        </span>
                        <button
                          className="btn sm right"
                          onClick={() => toggle(connector.key, !connector.enabled)}
                        >
                          {connector.enabled ? "Disable" : "Enable"}
                        </button>
                      </div>
                    </div>
                  </section>
                );
              })}
            </div>

            <div className="grid-2" style={{ alignItems: "start" }}>
              <Card title="Spend this period" subtitle="Metered per sourced profile, attributed to the connector">
                <div className="row" style={{ gap: 24 }}>
                  <div>
                    <div className="kpi-label">Estimated spend</div>
                    <div className="kpi-value" style={{ fontSize: 24 }}>
                      ${list.data!.estimated_spend_usd.toFixed(2)}
                    </div>
                  </div>
                  <div>
                    <div className="kpi-label">Profiles today</div>
                    <div className="kpi-value" style={{ fontSize: 24 }}>
                      {list.data!.items.reduce((sum, item) => sum + item.used_today, 0)}
                    </div>
                  </div>
                  <div>
                    <div className="kpi-label">Connectors</div>
                    <div className="kpi-value" style={{ fontSize: 24 }}>
                      {list.data!.items.filter((item) => item.enabled).length}/{list.data!.items.length}
                    </div>
                  </div>
                </div>
              </Card>

              <Card title="Going live" subtitle="What changes, and what does not">
                <div className="col small muted" style={{ gap: 8 }}>
                  <div>
                    <span className="mono">SOURCING__NAUKRI__MODE=live</span> plus partner credentials
                    turns the adapter on. The domain layer never learns the difference.
                  </div>
                  <div>
                    The same contract test suite runs against live adapters, so a connector cannot be
                    switched on without passing it.
                  </div>
                  <div className="row">
                    <Badge tone="warn">fail closed</Badge>
                    <span className="tiny muted-2">
                      A live adapter without credentials raises a configuration error; it never falls
                      back to scraping.
                    </span>
                  </div>
                  <div className="tiny muted-2">
                    {pct(0.8)} of the seeded corpus is single-source; the rest appears on 2–3 channels to
                    exercise identity resolution.
                  </div>
                </div>
              </Card>
            </div>
          </>
        )}
      </div>
      {toast.node}
    </>
  );
}
