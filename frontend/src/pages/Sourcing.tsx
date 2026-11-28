import { useMemo, useState } from "react";
import { api, type ConnectorCatalogItem, type ConnectorState } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { timeAgo } from "../lib/format";
import { Badge, Card, Loading, Progress, Spinner, useToast } from "../components/ui";
import { EmptyState, PageHeader, StatCard } from "../components/PageKit";
import { Icon } from "../components/Icon";
import { ConnectorWizard } from "../components/ConnectorWizard";
import { ManualImportCard } from "../components/ManualImportCard";
import "./sourcing.css";

function usd(value: number): string {
  return `$${value.toFixed(2)}`;
}

function modeTone(mode: string): string {
  if (mode === "live") return "ok";
  if (mode === "sandbox") return "warn";
  return "info";
}

function healthTone(health?: string): string {
  const value = (health ?? "").toLowerCase();
  if (value === "ok" || value === "healthy" || value === "up") return "ok";
  if (value === "degraded" || value === "warn" || value === "warning" || value === "partial") return "warn";
  if (value === "down" || value === "error" || value === "bad" || value === "failed") return "bad";
  return "";
}

function testTone(status?: string): string {
  const value = (status ?? "").toLowerCase();
  if (value === "pass" || value === "passed" || value === "ok") return "ok";
  if (value === "warn" || value === "warning") return "warn";
  if (value === "fail" || value === "failed" || value === "error") return "bad";
  return "";
}

function quotaTone(percent: number): string {
  if (percent >= 90) return "bad";
  if (percent >= 70) return "warn";
  return "";
}

export function Sourcing() {
  const list = useAsync(() => api.connectors(), []);
  const catalog = useAsync(() => api.connectorCatalog(), []);
  const toast = useToast();

  const [editing, setEditing] = useState<ConnectorState | null>(null);
  const [wizardKey, setWizardKey] = useState(0);
  const [syncingKey, setSyncingKey] = useState<string | null>(null);
  const [togglingKey, setTogglingKey] = useState<string | null>(null);

  const catalogByKey = useMemo(() => {
    const map = new Map<string, ConnectorCatalogItem>();
    for (const item of catalog.data?.items ?? []) map.set(item.key, item);
    return map;
  }, [catalog.data]);

  const items = list.data?.items ?? [];
  const connected = items.filter((item) => item.enabled).length;
  const configured = items.filter((item) => item.configured).length;
  const profilesToday = items.reduce((sum, item) => sum + (item.used_today ?? 0), 0);
  const spend = list.data?.estimated_spend_usd ?? 0;
  const liveCount = items.filter((item) => item.mode === "live").length;
  const sandboxCount = items.filter((item) => item.mode === "sandbox").length;
  const simulatedCount = items.length - liveCount - sandboxCount;

  const openWizard = (connector: ConnectorState) => {
    setEditing(connector);
    setWizardKey((current) => current + 1);
  };

  const sync = async (connector: ConnectorState) => {
    setSyncingKey(connector.key);
    try {
      const result = await api.syncConnector(connector.key);
      if (result.ok) {
        toast.show(`${result.profiles_found} profiles found from ${connector.display_name}`);
      } else {
        toast.show(result.message || `${connector.display_name} sync failed`, true);
      }
      list.reload();
    } catch (err) {
      toast.show(err instanceof Error ? err.message : "Sync failed", true);
    } finally {
      setSyncingKey(null);
    }
  };

  const toggle = async (connector: ConnectorState) => {
    setTogglingKey(connector.key);
    try {
      await api.toggleConnector(connector.key, !connector.enabled);
      toast.show(`${connector.display_name} ${connector.enabled ? "disabled" : "enabled"}`);
      list.reload();
    } catch (err) {
      toast.show(err instanceof Error ? err.message : "Could not update the connector", true);
    } finally {
      setTogglingKey(null);
    }
  };

  return (
    <>
      <div className="content">
        <PageHeader
          eyebrow="Hiring"
          title="Job board integrations"
          description="Every board starts simulated, so matching, quotas and spend are exercised end to end without a vendor contract. Going live needs partner access from the vendor, credentials, a connection test that passes, and then activation."
          actions={
            <div className="row wrap" style={{ gap: 8 }}>
              <Badge tone="violet">simulated first</Badge>
              <button
                className="btn sm ghost"
                onClick={() => {
                  list.reload();
                  catalog.reload();
                }}
                disabled={list.loading}
              >
                <Icon name="refresh" size={13} />
                Refresh
              </button>
            </div>
          }
        />

        {list.loading && !list.data ? (
          <Loading label="Loading connectors" />
        ) : list.error && !list.data ? (
          <Card title="Connectors did not load">
            <div className="callout bad" role="alert">
              <Icon name="alert" size={15} />
              <div className="verbatim">{list.error}</div>
            </div>
            <div className="row" style={{ marginTop: 12 }}>
              <button className="btn sm" onClick={list.reload}>
                Try again
              </button>
            </div>
          </Card>
        ) : (
          <>
            <div className="grid-4">
              <StatCard
                label="Connected boards"
                value={`${connected}/${items.length}`}
                foot={`${configured} configured · ${items.length - connected} not in use`}
              />
              <StatCard label="Profiles today" value={profilesToday} foot="metered pulls across all boards" />
              <StatCard label="Estimated spend" value={usd(spend)} foot="metered today at each board's cost" />
              <StatCard
                label="Live / simulated mix"
                value={`${liveCount} live`}
                foot={`${simulatedCount} simulated · ${sandboxCount} sandbox`}
              />
            </div>

            {catalog.error && (
              <div className="callout info" role="note">
                <Icon name="alert" size={15} />
                <div>
                  Catalog metadata is unavailable, so vendor details and credential fields are missing. The
                  connectors themselves still load.
                  <div className="verbatim tiny">{catalog.error}</div>
                </div>
              </div>
            )}

            <ManualImportCard />

            {items.length === 0 ? (
              <Card title="No connectors">
                <EmptyState
                  icon="plug"
                  title="No job boards are registered"
                  body="A connector appears here once the backend registers it. Simulated boards need no credentials."
                />
              </Card>
            ) : (
              <div className="connector-grid">
                {items.map((connector) => {
                  const meta = catalogByKey.get(connector.key);
                  const quota = connector.quota_per_day || 0;
                  const used = connector.used_today ?? 0;
                  const percent = quota > 0 ? Math.min(100, (used / quota) * 100) : 0;
                  const syncing = syncingKey === connector.key;
                  const toggling = togglingKey === connector.key;
                  return (
                    <Card
                      key={connector.key}
                      className="connector-card"
                      bodyClass="connector-body"
                      title={
                        <span className="connector-title">
                          {connector.display_name}
                          {!connector.configured && <Badge tone="warn">needs setup</Badge>}
                        </span>
                      }
                      subtitle={
                        <span className="connector-vendor">
                          {meta?.vendor ?? "vendor unknown"} · <span className="mono">{connector.key}</span>
                        </span>
                      }
                      actions={
                        <div className="row connector-badges">
                          <Badge tone={modeTone(connector.mode)}>{connector.mode}</Badge>
                          <Badge tone={healthTone(connector.health)} dot>
                            {connector.health || "unknown"}
                          </Badge>
                        </div>
                      }
                    >
                      <div>
                        <div className="connector-quota-row">
                          <span className="muted">Daily quota</span>
                          <span className="mono right">
                            {used} / {quota || "—"}
                          </span>
                        </div>
                        <Progress value={percent} tone={quotaTone(percent)} />
                        <div className="tiny muted-2 connector-quota-foot">
                          {quota > 0
                            ? `${Math.round(percent)}% of today's quota used`
                            : "no daily cap configured"}
                        </div>
                      </div>

                      <dl className="connector-facts">
                        <dt>Cost / profile</dt>
                        <dd>{usd(connector.cost_per_profile ?? 0)}</dd>
                        <dt>Last sync</dt>
                        <dd>{connector.last_sync_at ? timeAgo(connector.last_sync_at) : "never"}</dd>
                        <dt>Last test</dt>
                        <dd>
                          {connector.last_test_status ? (
                            <span className="connector-test">
                              <Badge tone={testTone(connector.last_test_status)}>
                                {connector.last_test_status}
                              </Badge>
                              <span className="tiny muted-2">
                                {connector.last_test_at ? timeAgo(connector.last_test_at) : ""}
                              </span>
                            </span>
                          ) : (
                            <span className="muted-2">not tested</span>
                          )}
                        </dd>
                        <dt>Access</dt>
                        <dd>{meta?.access ?? "unknown"}</dd>
                      </dl>

                      {connector.last_error && (
                        <div className="connector-error tiny" role="note">
                          {connector.last_error}
                        </div>
                      )}

                      <div className="connector-actions">
                        <button className="btn sm" onClick={() => openWizard(connector)}>
                          <Icon name="settings" size={13} />
                          Configure
                        </button>
                        <button
                          className="btn sm ghost"
                          onClick={() => sync(connector)}
                          disabled={syncing || !connector.enabled}
                          title={connector.enabled ? undefined : "Enable the connector to sync"}
                        >
                          {syncing ? <Spinner /> : <Icon name="refresh" size={13} />}
                          {syncing ? "Syncing…" : "Sync now"}
                        </button>
                        <label className="toggle connector-toggle">
                          <input
                            type="checkbox"
                            checked={connector.enabled}
                            disabled={toggling}
                            aria-label={`${connector.enabled ? "Disable" : "Enable"} ${connector.display_name}`}
                            title={
                              connector.enabled
                                ? "Disable this board"
                                : "Enabling goes through the wizard, which requires a passing connection test"
                            }
                            onChange={() => {
                              if (connector.enabled) {
                                toggle(connector);
                              } else {
                                openWizard(connector);
                              }
                            }}
                          />
                          <span className="toggle-track sm" aria-hidden="true" />
                          <span className="tiny muted-2">{connector.enabled ? "enabled" : "disabled"}</span>
                        </label>
                      </div>
                    </Card>
                  );
                })}
              </div>
            )}

            <div className="grid-2 sourcing-lower">
              <Card title="How going live works" subtitle="Simulated by default; live is earned, not toggled">
                <ol className="live-steps">
                  <li className="live-step">
                    <span className="live-num" aria-hidden="true">
                      1
                    </span>
                    <div>
                      <div className="live-step-title">Partner credentials</div>
                      <div className="small muted">
                        The vendor issues a base URL, partner id and API key. Some boards only onboard approved
                        partners, so this step can take days and is owned by the account team.
                      </div>
                    </div>
                  </li>
                  <li className="live-step">
                    <span className="live-num" aria-hidden="true">
                      2
                    </span>
                    <div>
                      <div className="live-step-title">Test the connection</div>
                      <div className="small muted">
                        A read-only call checks reachability, auth and that profiles come back. The result, the
                        latency and a sample of profiles are kept on the connector.
                      </div>
                    </div>
                  </li>
                  <li className="live-step">
                    <span className="live-num" aria-hidden="true">
                      3
                    </span>
                    <div>
                      <div className="live-step-title">Activate with limits</div>
                      <div className="small muted">
                        Enable the board with a daily quota and cost per profile, so spend is metered from the
                        first pull. Activation is only offered after a passing test.
                      </div>
                    </div>
                  </li>
                </ol>

                <div className="callout warn live-callout" role="note">
                  <Icon name="shield" size={15} />
                  <div>
                    <strong>Fails closed.</strong> A live board without credentials raises a configuration
                    error and returns nothing. It never falls back to scraping or to simulated data, so a broken
                    integration looks broken rather than quietly plausible.
                  </div>
                </div>

                <div className="callout live-callout" role="note">
                  <Icon name="dollar" size={15} />
                  <div>
                    Simulated boards cost nothing and draw on a fixture corpus. Spend above only counts metered
                    pulls at each board's cost per profile.
                  </div>
                </div>
              </Card>

              <Card title="Connector contract" subtitle="What every adapter must answer">
                <div className="col small muted" style={{ gap: 10 }}>
                  <div>
                    <span className="mono">test</span> returns a pass/fail verdict, latency, profiles found and a
                    sample, so the wizard can show evidence rather than a promise.
                  </div>
                  <div>
                    <span className="mono">sync</span> pulls profiles into the sourcing pool and reports how many
                    it found; it is the only call that spends quota.
                  </div>
                  <div>
                    <span className="mono">configure</span> stores credentials encrypted and returns only a
                    masked key — the plaintext never leaves the backend.
                  </div>
                  <div className="row wrap" style={{ gap: 6 }}>
                    <Badge>quota enforced</Badge>
                    <Badge>masked secrets</Badge>
                    <Badge tone="violet">simulated transport</Badge>
                  </div>
                </div>
              </Card>
            </div>
          </>
        )}
      </div>

      {editing && (
        <ConnectorWizard
          key={`${editing.key}-${wizardKey}`}
          connector={editing}
          catalog={catalogByKey.get(editing.key) ?? null}
          onClose={() => {
            setEditing(null);
            list.reload();
          }}
          onSaved={() => list.reload()}
          onToast={toast.show}
        />
      )}
      {toast.node}
    </>
  );
}
