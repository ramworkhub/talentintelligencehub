import { useEffect, useState } from "react";
import {
  api,
  type ConnectorCatalogItem,
  type ConnectorField,
  type ConnectorReadiness,
  type ConnectorState,
  type ConnectorTestResult,
} from "../lib/api";
import { Badge, Modal, Spinner } from "./ui";
import { Icon } from "./Icon";

type ConfigureBody = Parameters<typeof api.configureConnector>[1];

const FALLBACK_MODES = ["simulated", "sandbox", "live"];
/** Field names this UI can submit; the rest of `catalog.requires` is surfaced read-only. */
const MAPPABLE_FIELDS = new Set([
  "base_url",
  "api_key",
  "partner_id",
  "region",
  "client_id",
  "client_secret",
  "refresh_token",
  "access_token",
  "api_version",
  "token_url",
  "search_path",
]);

const STEPS = [
  { id: 1, label: "Access", hint: "mode & credentials" },
  { id: 2, label: "Test", hint: "handshake & samples" },
  { id: 3, label: "Activate", hint: "limits & cost" },
] as const;

function errorText(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

function modeTone(mode: string): string {
  if (mode === "live") return "ok";
  if (mode === "sandbox") return "warn";
  return "info";
}

function FieldControl({
  field,
  value,
  placeholder,
  onChange,
}: {
  field: ConnectorField;
  value: string;
  placeholder?: string;
  onChange: (value: string) => void;
}) {
  const id = `connector-field-${field.name}`;
  const helpId = field.help ? `${id}-help` : undefined;
  return (
    <div className="field">
      <label htmlFor={id}>
        {field.label}
        {field.required && (
          <span className="req" aria-hidden="true">
            {" "}
            *
          </span>
        )}
      </label>
      {field.type === "select" ? (
        <select
          id={id}
          className="select"
          value={value}
          required={field.required}
          aria-describedby={helpId}
          onChange={(event) => onChange(event.target.value)}
        >
          <option value="">Select…</option>
          {(field.options ?? []).map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </select>
      ) : (
        <input
          id={id}
          className="input"
          type={field.type === "password" ? "password" : field.type === "url" ? "url" : "text"}
          value={value}
          required={field.required}
          aria-describedby={helpId}
          autoComplete="off"
          spellCheck={false}
          placeholder={placeholder}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
      {field.help && (
        <span id={helpId} className="field-help">
          {field.help}
        </span>
      )}
    </div>
  );
}

export function ConnectorWizard({
  connector,
  catalog,
  onClose,
  onSaved,
  onToast,
}: {
  connector: ConnectorState;
  catalog?: ConnectorCatalogItem | null;
  onClose: () => void;
  onSaved: (connector: ConnectorState) => void;
  onToast: (message: string, bad?: boolean) => void;
}) {
  const fields = catalog?.requires ?? [];
  const modes = catalog && catalog.modes.length > 0 ? catalog.modes : FALLBACK_MODES;
  const savedConfig = (connector.config ?? {}) as Record<string, string | undefined>;
  const existingKey = savedConfig.api_key_masked;
  const secretMask = (name: string) =>
    name === "api_key" ? existingKey : savedConfig[`${name}_masked`];

  const [step, setStep] = useState<number>(1);
  const [maxStep, setMaxStep] = useState<number>(1);
  const [mode, setMode] = useState<string>(() =>
    modes.includes(connector.mode) ? connector.mode : modes[0],
  );
  const [notes, setNotes] = useState<string>(connector.config?.notes ?? "");
  const [values, setValues] = useState<Record<string, string>>(() => {
    const initial: Record<string, string> = {};
    for (const field of fields) {
      // Secrets are never sent back by the API; leave blank to keep the stored value.
      initial[field.name] = field.type === "password" ? "" : savedConfig[field.name] ?? "";
    }
    return initial;
  });

  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<ConnectorTestResult | null>(null);
  const [testError, setTestError] = useState<string | null>(null);
  const [testPassed, setTestPassed] = useState(false);
  const [readiness, setReadiness] = useState<ConnectorReadiness | null>(null);

  useEffect(() => {
    let alive = true;
    api
      .connectorReadiness(connector.key, mode)
      .then((value) => {
        if (alive) setReadiness(value);
      })
      .catch(() => {
        /* readiness is advisory; the wizard still works without it */
      });
    return () => {
      alive = false;
    };
  }, [connector.key, mode]);

  /** Any change to the configuration invalidates the test evidence collected for it. */
  const invalidateTest = () => {
    setTestPassed(false);
    setTestResult(null);
    setTestError(null);
  };

  const [enabled, setEnabled] = useState(connector.enabled);
  const [quota, setQuota] = useState(String(connector.quota_per_day ?? 0));
  const [cost, setCost] = useState(String(connector.cost_per_profile ?? 0));

  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const missing = fields.filter((field) => {
    if (mode === "simulated") return false;  // simulated mode needs no credentials
    if (!field.required || !MAPPABLE_FIELDS.has(field.name)) return false;
    if (field.type === "password" && secretMask(field.name)) return false;
    return !values[field.name]?.trim();
  });
  const unmappable = fields.filter((field) => !MAPPABLE_FIELDS.has(field.name));

  const setValue = (name: string, value: string) => {
    invalidateTest();
    setValues((current) => ({ ...current, [name]: value }));
  };

  const baseBody = (): ConfigureBody => {
    const body: ConfigureBody = { mode, notes: notes.trim() };
    for (const field of fields) {
      if (!MAPPABLE_FIELDS.has(field.name)) continue;
      const value = values[field.name]?.trim();
      if (!value) continue;
      (body as Record<string, unknown>)[field.name] = value;
    }
    return body;
  };

  const goTo = (target: number) => {
    if (target > maxStep) return;
    setSaveError(null);
    setStep(target);
  };

  /** Saves the access step so the test endpoint exercises exactly this configuration. */
  const saveAccess = async () => {
    if (missing.length > 0) {
      setSaveError(`Fill the required field${missing.length > 1 ? "s" : ""}: ${missing.map((f) => f.label).join(", ")}`);
      return;
    }
    setSaving(true);
    setSaveError(null);
    try {
      const updated = await api.configureConnector(connector.key, {
        ...baseBody(),
        enabled: connector.enabled,
        daily_quota: connector.quota_per_day,
        cost_per_profile: connector.cost_per_profile,
      });
      onSaved(updated);
      // Any re-save invalidates earlier evidence: activation needs a fresh passing test.
      setTestPassed(false);
      setTestResult(null);
      setTestError(null);
      setStep(2);
      setMaxStep((current) => Math.max(current, 2));
    } catch (err) {
      setSaveError(errorText(err, "Could not save connector settings"));
    } finally {
      setSaving(false);
    }
  };

  const runTest = async () => {
    setTesting(true);
    setTestResult(null);
    setTestError(null);
    setTestPassed(false);
    // Testing is side-effect free: it does not enable the connector.
    let failure: string | null = null;
    try {
      const result = await api.testConnector(connector.key);
      setTestResult(result);
      setTestPassed(result.ok);
      if (!result.ok && result.error) failure = result.error;
    } catch (err) {
      failure = errorText(err, "Connection test failed");
    } finally {
      setTestError(failure);
      setTesting(false);
    }
  };

  const activate = async () => {
    const quotaValue = Number(quota);
    const costValue = Number(cost);
    if (!Number.isFinite(quotaValue) || quotaValue < 0) {
      setSaveError("Daily quota must be a number of 0 or more.");
      return;
    }
    if (!Number.isFinite(costValue) || costValue < 0) {
      setSaveError("Cost per profile must be a number of 0 or more.");
      return;
    }
    if (enabled && !testPassed) {
      setSaveError("Activation is blocked: no connection test has passed in this session.");
      return;
    }
    setSaving(true);
    setSaveError(null);
    try {
      const updated = await api.configureConnector(connector.key, {
        ...baseBody(),
        enabled,
        daily_quota: Math.round(quotaValue),
        cost_per_profile: costValue,
      });
      onSaved(updated);
      onToast(`${updated.display_name} ${enabled ? "activated" : "saved"} — ${mode} mode`);
      onClose();
    } catch (err) {
      setSaveError(errorText(err, "Could not save the connector"));
    } finally {
      setSaving(false);
    }
  };

  const footer = step === 1 ? (
    <>
      <button className="btn ghost" onClick={onClose} disabled={saving}>
        Cancel
      </button>
      <button className="btn primary" onClick={saveAccess} disabled={saving}>
        {saving ? "Saving…" : "Save & test"}
      </button>
    </>
  ) : step === 2 ? (
    <>
      <button className="btn ghost" onClick={() => goTo(1)} disabled={testing}>
        Back
      </button>
      <button className="btn" onClick={runTest} disabled={testing}>
        {testing ? <Spinner /> : <Icon name="play" size={13} />}
        {testing ? "Testing…" : testResult ? "Run test again" : "Run connection test"}
      </button>
      <button
        className="btn primary"
        onClick={() => {
          setStep(3);
          setMaxStep((current) => Math.max(current, 3));
        }}
        disabled={!testPassed || testing}
        title={testPassed ? undefined : "Run a connection test that passes before continuing"}
      >
        Continue
      </button>
    </>
  ) : (
    <>
      <button className="btn ghost" onClick={() => goTo(2)} disabled={saving}>
        Back
      </button>
      <button
        className="btn primary"
        onClick={activate}
        disabled={saving || (enabled && !testPassed)}
        title={
          enabled && !testPassed
            ? "A passing connection test is required before activation"
            : undefined
        }
      >
        {saving ? "Saving…" : enabled ? "Save & activate" : "Save"}
      </button>
    </>
  );

  return (
    <Modal open onClose={onClose} title={`Configure ${connector.display_name}`} footer={footer}>
      <ol className="stepper" aria-label="Connection setup steps">
        {STEPS.map((item) => {
          const state = step === item.id ? "active" : step > item.id ? "done" : "";
          return (
            <li key={item.id} className={`step ${state}`}>
              <button
                type="button"
                className="step-btn"
                onClick={() => goTo(item.id)}
                disabled={item.id > maxStep}
                aria-current={step === item.id ? "step" : undefined}
              >
                <span className="step-num" aria-hidden="true">
                  {step > item.id ? <Icon name="check" size={12} /> : item.id}
                </span>
                <span className="step-text">
                  <span className="step-label">
                    {item.id}. {item.label}
                  </span>
                  <span className="step-hint">{item.hint}</span>
                </span>
              </button>
            </li>
          );
        })}
      </ol>

      {step === 1 ? (
        <div className="wizard">
          <div className="field">
            <label htmlFor="connector-mode">Mode</label>
            <select
              id="connector-mode"
              className="select"
              value={mode}
              onChange={(event) => {
                invalidateTest();
                setMode(event.target.value);
              }}
            >
              {modes.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
            <span className="field-help">
              Simulated runs in-process with a fixture corpus and needs no credentials. Sandbox and live
              call the vendor and use real quota.
            </span>
          </div>

          {mode === "live" && (
            <div className="callout warn" role="note">
              <Icon name="alert" size={15} />
              <div>
                <strong>Live mode spends real money and real quota.</strong> Keep the daily quota low until the
                first sync looks right.
              </div>
            </div>
          )}

          {catalog?.access === "partner" && (
            <div className="callout warn" role="note">
              <Icon name="shield" size={15} />
              <div>
                <strong>Partner access required.</strong> {catalog.display_name} only issues API credentials to
                approved partners. Request access from {catalog.vendor} before going live
                {catalog.docs_url ? " — the docs link below has the onboarding form." : "."}
              </div>
            </div>
          )}

          {catalog ? (
            <div className="small muted">{catalog.notes}</div>
          ) : (
            <div className="callout info" role="note">
              <Icon name="alert" size={15} />
              <div>
                Catalog metadata is unavailable, so credential fields cannot be rendered. Mode, quota and cost
                can still be edited.
              </div>
            </div>
          )}

          {readiness && readiness.checks.length > 0 && (
            <div className="callout info" role="note">
              <Icon name={readiness.ready ? "check" : "shield"} size={15} />
              <div>
                <strong>Go-live readiness:</strong>{" "}
                {readiness.ready
                  ? "no blocking gaps for this mode"
                  : `${readiness.failures.length} blocking gap${readiness.failures.length === 1 ? "" : "s"}: ${readiness.failures.join(", ")}`}
                <span className="tiny muted-2" style={{ display: "block", marginTop: 4 }}>
                  {readiness.checks
                    .map((check) => `${check.status === "pass" ? "✓" : check.status === "warn" ? "!" : "✕"} ${check.name}`)
                    .join(" · ")}
                </span>
              </div>
            </div>
          )}

          {mode !== "live" && (
            <div className="callout info" role="note">
              <Icon name="shield" size={15} />
              <div>
                {mode === "sandbox"
                  ? "Sandbox replays recorded LinkedIn-shaped fixtures through the production mapping — no credentials required. Switch to live to enter them."
                  : "Simulated mode uses the built-in synthetic corpus — no credentials are required. Switch to sandbox or live to enter vendor credentials."}
              </div>
            </div>
          )}

          {fields.length > 0 && mode === "live" && (
            <div className="form-grid">
              {fields
                .filter((field) => MAPPABLE_FIELDS.has(field.name))
                .map((field) => (
                  <FieldControl
                    key={field.name}
                    field={field}
                    value={values[field.name] ?? ""}
                    placeholder={
                      field.type === "password" && secretMask(field.name)
                        ? `Saved: ${secretMask(field.name)} — leave blank to keep`
                        : undefined
                    }
                    onChange={(value) => setValue(field.name, value)}
                  />
                ))}
            </div>
          )}

          {unmappable.length > 0 && (
            <div className="callout info" role="note">
              <Icon name="alert" size={15} />
              <div>
                This catalog also lists {unmappable.map((field) => field.label).join(", ")}, which this build
                cannot submit yet. Configure {unmappable.length > 1 ? "them" : "it"} through the API instead.
              </div>
            </div>
          )}

          <div className="field">
            <label htmlFor="connector-notes">Notes (optional)</label>
            <textarea
              id="connector-notes"
              className="textarea"
              rows={2}
              value={notes}
              onChange={(event) => {
                invalidateTest();
                setNotes(event.target.value);
              }}
              placeholder="Contract id, account manager, renewal date…"
            />
          </div>

          <div className="row wrap small muted" style={{ gap: 10 }}>
            <Badge tone={modeTone(mode)}>{mode}</Badge>
            {catalog?.capabilities?.map((item) => (
              <span key={item} className="badge">
                {item}
              </span>
            ))}
            {catalog?.docs_url && (
              <a className="docs-link right" href={catalog.docs_url} target="_blank" rel="noreferrer noopener">
                Vendor docs <Icon name="external" size={12} />
              </a>
            )}
          </div>

          <div className="wizard-note small muted">
            Access details are saved before testing, so the test exercises exactly this configuration. The API
            key is stored encrypted and only ever shown masked ({existingKey || "not set"}).
          </div>

          {saveError && (
            <div className="callout bad" role="alert">
              <Icon name="alert" size={15} />
              <div className="verbatim">{saveError}</div>
            </div>
          )}
        </div>
      ) : step === 2 ? (
        <div className="wizard">
          <p className="small muted">
            The test calls <span className="mono">{connector.key}</span> with the saved configuration: it
            validates credentials, checks reachability and counts profiles it can see. Nothing is written to
            the candidate pool.
          </p>

          {!connector.enabled && (
            <div className="callout info" role="note">
              <Icon name="plug" size={15} />
              <div>
                <strong>This board is currently off.</strong> The test endpoint only runs against an enabled
                connector, so it is switched on for the probe and switched straight back off. Activation on the
                last step is what keeps it on, and that still needs this test to pass.
              </div>
            </div>
          )}

          {testing && (
            <div className="test-progress" role="status" aria-live="polite">
              <Spinner />
              <div>
                <div className="small">Running connection test…</div>
                <div className="tiny muted-2">Handshake, auth and a read-only sample query.</div>
              </div>
            </div>
          )}

          {testResult && (
            <div className="wizard" role="status" aria-live="polite">
              <div className="row wrap" style={{ gap: 8 }}>
                <Badge tone={testResult.ok ? "ok" : "bad"} dot>
                  {testResult.ok ? "passed" : "failed"}
                </Badge>
                <Badge>{testResult.latency_ms ?? 0} ms</Badge>
                <Badge>{testResult.profiles_found ?? 0} profiles found</Badge>
              </div>

              <div className="checks" role="list">
                {(testResult.checks ?? []).map((check) => (
                  <div key={check.name} className={`check-row ${check.status}`} role="listitem">
                    <span className="check-icon" aria-hidden="true">
                      <Icon
                        name={check.status === "pass" ? "check" : check.status === "warn" ? "alert" : "x"}
                        size={13}
                      />
                    </span>
                    <span>
                      <span className="check-name">{check.name}</span>
                      <span className="check-detail">{check.detail}</span>
                    </span>
                    <span className="check-status">{check.status}</span>
                  </div>
                ))}
              </div>

              {testResult.error && (
                <div className="callout bad" role="alert">
                  <Icon name="alert" size={15} />
                  <div>
                    <strong>Vendor said:</strong>
                    <div className="verbatim">{testResult.error}</div>
                  </div>
                </div>
              )}

              {!testResult.ok && !testResult.error && (
                <div className="callout bad" role="alert">
                  <Icon name="alert" size={15} />
                  <div>
                    The test failed but the connector returned no error detail. Check the access fields on the
                    previous step and run the test again.
                  </div>
                </div>
              )}

              <div className="wizard-block">
                <div className="wizard-block-title">Sample profiles</div>
                {(testResult.sample ?? []).length === 0 ? (
                  <div className="tiny muted-2">No sample profiles were returned.</div>
                ) : (
                  <div className="sample-wrap">
                    <table className="sample-table" aria-label="Sample profiles returned by the test">
                      <thead>
                        <tr>
                          <th scope="col">Name</th>
                          <th scope="col">Title</th>
                          <th scope="col">Location</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(testResult.sample ?? []).map((profile, index) => (
                          <tr key={`${profile.name}-${index}`}>
                            <td>{profile.name}</td>
                            <td className="muted">{profile.title}</td>
                            <td className="muted-2">{profile.location}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          )}

          {testError && !testResult?.error && (
            <div className="callout bad" role="alert">
              <Icon name="alert" size={15} />
              <div className="verbatim">{testError}</div>
            </div>
          )}

          {!testResult && !testing && !testError && (
            <div className="callout info" role="note">
              <Icon name="plug" size={15} />
              <div>
                No test has run yet. Activation is locked until a test passes in this session, so you cannot
                enable a board that has never answered.
              </div>
            </div>
          )}

          {testResult && !testResult.ok && (
            <div className="wizard-note small muted">
              Fix the failure on the Access step, save again and rerun the test. A failed test cannot be
              activated.
            </div>
          )}
        </div>
      ) : (
        <div className="wizard">
          <div className="toggle-field">
            <span className="field-label">Activation</span>
            <label className="toggle">
              <input
                id="connector-enabled"
                type="checkbox"
                checked={enabled}
                onChange={(event) => setEnabled(event.target.checked)}
              />
              <span className="toggle-track" aria-hidden="true" />
              <span className="toggle-copy">
                <span>{enabled ? "Enabled — runs can use this board" : "Disabled — saved but not used"}</span>
                <span className="tiny muted-2">Only enabled connectors are queried during sourcing.</span>
              </span>
            </label>
          </div>

          {enabled && !testPassed && (
            <div className="callout warn" role="alert">
              <Icon name="shield" size={15} />
              <div>
                <strong>Activation is locked.</strong> No connection test has passed in this session, so
                enabling now would hand runs a board that has never answered. Go back to the Test step, run the
                test and wait for a pass — or leave the toggle off and save it disabled.
              </div>
            </div>
          )}

          <div className="form-grid">
            <div className="field">
              <label htmlFor="connector-quota">Daily quota</label>
              <input
                id="connector-quota"
                className="input"
                type="number"
                min={0}
                step={1}
                inputMode="numeric"
                value={quota}
                onChange={(event) => setQuota(event.target.value)}
              />
              <span className="field-help">Profiles per day. Used {connector.used_today ?? 0} today.</span>
            </div>
            <div className="field">
              <label htmlFor="connector-cost">Cost per profile (USD)</label>
              <input
                id="connector-cost"
                className="input"
                type="number"
                min={0}
                step={0.01}
                inputMode="decimal"
                value={cost}
                onChange={(event) => setCost(event.target.value)}
              />
              <span className="field-help">Used for spend estimates; zero for simulated boards.</span>
            </div>
          </div>

          <dl className="connector-facts">
            <dt>Mode</dt>
            <dd>{mode}</dd>
            <dt>Test evidence</dt>
            <dd>{testPassed ? "passed in this session" : "none"}</dd>
            <dt>Estimated daily cap</dt>
            <dd>
              ${(Number(cost) > 0 && Number(quota) > 0 ? Number(cost) * Number(quota) : 0).toFixed(2)}
            </dd>
          </dl>

          {saveError && (
            <div className="callout bad" role="alert">
              <Icon name="alert" size={15} />
              <div className="verbatim">{saveError}</div>
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}
