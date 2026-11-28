import { useState } from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { Spinner } from "../components/ui";

const DEMO_PASSWORD = "password";
const PRIMARY = {
  email: "ramworkhub@gmail.com",
  name: "Ramkee Pothula",
  designation: "Talent Acquisition Leader",
};

export function Login() {
  const { user, login } = useAuth();
  const [email, setEmail] = useState(PRIMARY.email);
  const [password, setPassword] = useState(DEMO_PASSWORD);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (user) return <Navigate to="/" replace />;

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email.trim(), password);
      location.assign("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-wrap">
      <div className="login-left">
        <div>
          <div className="row" style={{ gap: 10 }}>
            <div className="brand-mark">TO</div>
            <div>
              <div className="brand-name">TalentOrigin</div>
              <div className="brand-sub">Agentic talent acquisition</div>
            </div>
          </div>

          <h1 className="hero-h" style={{ marginTop: 48 }}>
            One requirement in.
            <br />
            A governed hiring pipeline out.
          </h1>
          <p className="hero-p">
            Specialised agents source, parse, match and screen — while every decision that carries
            legal or financial weight waits for a human. Durable workflow state, evidence-based
            scoring, and a complete audit trail. Sourcing runs live on public feeds and your CSV pool; partner boards switch on
            them on.
          </p>

          <div className="hero-grid">
            <div className="hero-cell">
              <div className="small muted-2">Orchestration</div>
              <div style={{ fontWeight: 600, marginTop: 2 }}>Durable, replayable runs</div>
              <div className="tiny muted-2" style={{ marginTop: 4 }}>
                Idempotent steps · retries · budget caps
              </div>
            </div>
            <div className="hero-cell">
              <div className="small muted-2">Authority</div>
              <div style={{ fontWeight: 600, marginTop: 2 }}>Human gates in code</div>
              <div className="tiny muted-2" style={{ marginTop: 4 }}>
                Role-bound approvals · SLA escalation
              </div>
            </div>
            <div className="hero-cell">
              <div className="small muted-2">Sourcing</div>
              <div style={{ fontWeight: 600, marginTop: 2 }}>Live sourcing · HN + CSV</div>
              <div className="tiny muted-2" style={{ marginTop: 4 }}>
                CSV today · partner APIs by config
              </div>
            </div>
            <div className="hero-cell">
              <div className="small muted-2">Matching</div>
              <div style={{ fontWeight: 600, marginTop: 2 }}>Evidence, not prediction</div>
              <div className="tiny muted-2" style={{ marginTop: 4 }}>
                Per-criterion citations · no protected attributes
              </div>
            </div>
          </div>
        </div>

        <div className="tiny muted-2">
          Simulated environment · seeded synthetic candidates · no real personal data
        </div>
      </div>

      <div className="login-right">
        <form className="login-card" onSubmit={submit}>
          <div>
            <h2 className="login-title">Sign in</h2>
            <p className="small muted" style={{ marginTop: 6 }}>
              Sign in to the workspace. Role-aware gates are enforced by the API, not the UI.
            </p>
          </div>

          <div className="field">
            <label htmlFor="email">Work email</label>
            <input
              id="email"
              className="input"
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              autoComplete="username"
              required
            />
          </div>

          <div className="field">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              className="input"
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
              required
            />
          </div>

          {error && <div className="badge bad" style={{ padding: "8px 10px" }}>{error}</div>}

          <button className="btn primary block" disabled={busy}>
            {busy ? <Spinner /> : null}
            {busy ? "Signing in…" : "Sign in"}
          </button>

          <div
            className="row"
            style={{
              gap: 10,
              marginTop: 6,
              padding: 10,
              border: "1px solid var(--border-soft)",
              borderRadius: 10,
              background: "var(--surface-2)",
            }}
          >
            <div className="avatar">RP</div>
            <div style={{ minWidth: 0, flex: 1 }}>
              <div className="small" style={{ fontWeight: 600 }}>{PRIMARY.name}</div>
              <div className="tiny muted-2">{PRIMARY.designation}</div>
            </div>
            <button
              type="button"
              className="demo-chip"
              onClick={() => {
                setEmail(PRIMARY.email);
                setPassword(DEMO_PASSWORD);
              }}
            >
              Use my login
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
