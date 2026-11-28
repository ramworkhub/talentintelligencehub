export type Role =
  | "platform_admin"
  | "ta_lead"
  | "recruiter"
  | "hiring_manager"
  | "interviewer"
  | "auditor";

export interface User {
  id: string;
  org_id: string;
  email: string;
  name: string;
  designation?: string;
  roles: Role[];
  permissions: string[];
}

export interface Candidate {
  id: string;
  full_name: string;
  email?: string;
  phone?: string;
  location: string;
  current_title: string;
  current_employer: string;
  total_experience: number;
  relevant_experience: number;
  notice_days: number;
  current_ctc?: number;
  expected_ctc?: number;
  skills: string[];
  domains: string[];
  education: { degree?: string; raw?: string }[];
  consent?: Record<string, unknown>;
}

export interface Breakdown {
  score: number;
  weight: number;
  weighted: number;
  evidence: string[];
}

export interface Application {
  id: string;
  requisition_id: string;
  candidate_id: string;
  stage: string;
  status: string;
  match_score: number | null;
  match: {
    score?: number;
    recommendation?: string;
    summary?: string;
    breakdown?: Record<string, Breakdown>;
    matched_skills?: string[];
    missing_skills?: string[];
    gaps?: string[];
    confidence?: number;
  };
  parse?: { confidence?: number; skills?: string[]; total_experience?: number };
  screening?: {
    passed?: boolean;
    needs_review?: boolean;
    flags?: string[];
    missing_info?: string[];
    questions?: string[];
    summary?: string;
  };
  outcome?: { intent?: string; notice_days?: number; expected_ctc?: number };
  shortlisted: boolean;
  candidate?: Candidate;
  requisition_title?: string;
  stage_changed_at?: string;
}

export interface Requisition {
  id: string;
  title: string;
  client: string;
  description: string;
  location: string;
  work_mode: string;
  min_experience: number;
  max_experience: number;
  positions: number;
  notice_preference: number;
  priority?: string;
  status: string;
  skills: { skill: string; kind: string }[];
  jd: { summary?: string; responsibilities?: string[]; must_have?: string[]; experience?: string };
  criteria: Record<string, unknown>;
  parsed: Record<string, unknown>;
  counts?: Record<string, number>;
  sourced?: number;
  shortlisted?: number;
  interview?: number;
  offer?: number;
  approved?: number;
  rejected?: number;
  run_id?: string;
  created_at?: string;
  updated_at?: string;
  launched_at?: string;
}

export interface Approval {
  id: string;
  run_id: string;
  kind: string;
  title: string;
  required_role: string;
  status: string;
  payload: any;
  subject?: { type: string; id: string; title?: string; candidate_name?: string; requisition_title?: string };
  subject_label?: string;
  due_at?: string;
  can_decide: boolean;
  decision?: Record<string, unknown>;
  decision_note?: string;
  decided_at?: string;
  decided_by?: string;
  created_at?: string;
  run?: { id: string; status: string; current_node: string; definition_key: string };
}

export interface Run {
  id: string;
  definition_key: string;
  definition_version: number;
  subject_type: string;
  subject_id: string;
  status: string;
  current_node: string;
  waiting_for?: string | null;
  parent_run_id?: string;
  usage: { tokens?: number; cost_usd?: number; steps?: number; retries?: number };
  error?: { kind: string; message: string } | null;
  subject?: { type: string; id: string; label: string };
  started_at?: string;
  finished_at?: string;
  created_at?: string;
}

export interface Step {
  id: string;
  node: string;
  node_type: string;
  agent?: string;
  attempt: number;
  status: string;
  output: any;
  error?: { kind: string; message: string };
  tokens: number;
  cost_usd: number;
  duration_ms?: number;
  started_at?: string;
}

export interface Event {
  id: string;
  seq: number;
  type: string;
  node?: string;
  payload: Record<string, any>;
  actor: string;
  created_at: string;
}


export interface CandidateBrief {
  id: string;
  name: string;
  title: string;
  location: string;
  experience: number;
}

export interface InterviewItem {
  id: string;
  application_id: string;
  application_stage: string;
  round_no: number;
  mode: string;
  starts_at: string;
  ends_at: string;
  interviewer_ids: string[];
  meeting_link: string;
  status: string;
  feedback: Record<string, unknown>;
  candidate: CandidateBrief;
  requisition: { id: string; title: string; location?: string };
  score?: number | null;
}

export interface OfferItem {
  id: string;
  application_id: string;
  ctc: number;
  breakup: Record<string, unknown>;
  status: string;
  released_at?: string;
  decided_at?: string;
  decline_reason?: string;
  candidate: CandidateBrief;
  requisition: { id: string; title: string };
  application_stage: string;
  approval?: { id: string; status: string } | null;
}

export interface CommunicationItem {
  id: string;
  application_id: string;
  channel: string;
  direction: string;
  subject: string;
  body: string;
  status: string;
  intent?: string;
  sent_at?: string;
  created_at: string;
  candidate: CandidateBrief;
  requisition: { id: string; title: string };
  application_stage: string;
}

export interface SearchResults {
  requisitions: { id: string; title: string; status: string; client: string }[];
  candidates: {
    candidate_id: string;
    application_id: string;
    name: string;
    title: string;
    stage: string;
    score: number | null;
  }[];
  runs: { id: string; definition: string; status: string; subject_id: string }[];
}

export interface AnalyticsSummary {
  requisitions: Record<string, number>;
  stages: Record<string, number>;
  funnel: { stage: string; count: number }[];
  pending_approvals: number;
  active_runs: number;
  failed_runs: number;
  shortlist_rate: number | null;
  time_to_shortlist_days: number | null;
  agents: { agent: string; steps: number; avg_ms: number; cost_usd: number }[];
  by_requisition: {
    id: string;
    title: string;
    status: string;
    sourced: number;
    shortlisted: number;
    interview: number;
    offer: number;
  }[];
  sources: Record<string, number>;
  trend: { date: string; count: number }[];
  stage_age_days: Record<string, number>;
  activity: {
    id: string;
    action: string;
    entity_type: string;
    entity_id: string;
    actor_id: string;
    created_at: string;
  }[];
}


export interface ConnectorField {
  name: string;
  label: string;
  type: "text" | "password" | "url" | "select";
  required: boolean;
  help?: string;
  options?: string[];
}

export interface ConnectorCatalogItem {
  key: string;
  display_name: string;
  vendor: string;
  access: "partner" | "public" | "internal";
  capabilities: string[];
  requires: ConnectorField[];
  docs_url?: string;
  notes: string;
  modes: ("simulated" | "sandbox" | "live")[];
}

export interface ConnectorState {
  key: string;
  display_name: string;
  mode: string;
  enabled: boolean;
  quota_per_day: number;
  used_today: number;
  cost_per_profile: number;
  health: string;
  last_sync_at?: string;
  last_test_at?: string;
  last_test_status?: string;
  last_error?: string | null;
  configured: boolean;
  config: {
    base_url?: string;
    partner_id?: string;
    region?: string;
    api_key_masked?: string;
    client_id?: string;
    client_secret_masked?: string;
    refresh_token_masked?: string;
    access_token_masked?: string;
    api_version?: string;
    token_url?: string;
    search_path?: string;
    notes?: string;
  };
}

export interface ConnectorReadiness {
  key: string;
  display_name: string;
  mode: string;
  ready: boolean;
  checks: { name: string; status: "pass" | "warn" | "fail"; detail: string }[];
  failures: string[];
  warnings: number;
  next_actions: string[];
  last_test_at?: string | null;
  last_test_status?: string;
  last_error?: string | null;
}

export interface ConnectorTestResult {
  ok: boolean;
  latency_ms: number;
  profiles_found: number;
  checks: { name: string; status: "pass" | "fail" | "warn"; detail: string }[];
  sample: { name: string; title: string; location: string }[];
  error?: string;
}

export interface FeedbackInput {
  outcome: "proceed" | "reject" | "hold";
  scores: { technical: number; communication: number; domain: number };
  notes?: string;
}

const TOKEN_KEY = "hiring.token";
const USER_KEY = "hiring.user";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}
export function setSession(token: string, user: User): void {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}
export function clearSession(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}
export function cachedUser(): User | null {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as User;
  } catch {
    return null;
  }
}

export class ApiError extends Error {
  status: number;
  code: string;
  detail: string;
  constructor(status: number, code: string, detail: string) {
    super(detail);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init.headers as Record<string, string>),
  };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(`/api/v1${path}`, { ...init, headers });
  if (response.status === 401) {
    clearSession();
    if (!location.pathname.startsWith("/login")) location.href = "/login";
    throw new ApiError(401, "unauthorized", "Session expired");
  }
  if (!response.ok) {
    let code = "error";
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      code = body.code ?? code;
      detail = body.detail ?? detail;
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(response.status, code, detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  login: (email: string, password: string) =>
    request<{ token: string; user: User }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  me: () => request<User>("/auth/me"),
  meta: () =>
    request<{
      workflows: { key: string; version: number; description: string; start: string; nodes: any[] }[];
      agents: { key: string; label: string; autonomy: string; tools: string[]; flag?: string; flag_enabled: boolean }[];
      env: string;
      simulation: { enabled: boolean; seed: number; clock: string };
    }>("/meta"),

  requisitions: (params: { status?: string; q?: string } = {}) => {
    const search = new URLSearchParams();
    if (params.status) search.set("status", params.status);
    if (params.q) search.set("q", params.q);
    return request<{ items: Requisition[]; total: number }>(`/requisitions?${search}`);
  },
  requisition: (id: string) =>
    request<{
      requisition: Requisition;
      run: Run | null;
      approvals: Approval[];
      applications: Application[];
      children: Run[];
      funnel: Record<string, number>;
      sourcing: Record<string, number>;
    }>(`/requisitions/${id}`),
  createRequisition: (body: Partial<Requisition> & { title: string }) =>
    request<Requisition>("/requisitions", { method: "POST", body: JSON.stringify(body) }),
  closeRequisition: (id: string, reason = "") =>
    request<Requisition>(`/requisitions/${id}/close?reason=${encodeURIComponent(reason)}`, { method: "POST" }),
  launchRequisition: (id: string) =>
    request<{ run: Run; requisition: Requisition; status: string }>(`/requisitions/${id}/launch`, {
      method: "POST",
    }),

  candidates: (params: { requisition_id?: string; q?: string; stage?: string; limit?: number; offset?: number } = {}) => {
    const search = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => value && search.set(key, String(value)));
    return request<{ items: Application[]; total: number }>(`/candidates?${search}`);
  },
  candidate: (id: string) => request<any>(`/candidates/${id}`),
  application: (id: string) =>
    request<{
      application: Application;
      requisition: Requisition;
      communications: any[];
      interviews: any[];
      offers: any[];
      run: Run | null;
    }>(`/applications/${id}`),
  simulateReply: (id: string, message: string) =>
    request<any>(`/applications/${id}/simulate-reply`, { method: "POST", body: JSON.stringify({ message }) }),
  startOffer: (id: string, ctc?: number) =>
    request<any>(`/applications/${id}/offer`, { method: "POST", body: JSON.stringify({ ctc }) }),

  approvals: (status = "pending") =>
    request<{ items: Approval[]; total: number }>(`/approvals?status=${status}`),
  decide: (id: string, body: { approved: boolean; note?: string; decision?: Record<string, unknown> }) =>
    request<any>(`/approvals/${id}/decide`, { method: "POST", body: JSON.stringify(body) }),

  runs: (params: { status?: string; definition?: string } = {}) => {
    const search = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => value && search.set(key, String(value)));
    return request<{ items: Run[]; counts: Record<string, number>; total: number }>(
      `/workflows/runs?${search}`,
    );
  },
  run: (id: string) =>
    request<{
      run: Run & { context?: any };
      subject: { type: string; id: string; label: string };
      steps: Step[];
      events: Event[];
      approvals: Approval[];
      children: Run[];
    }>(`/workflows/runs/${id}`),
  retryRun: (id: string) => request<any>(`/workflows/runs/${id}/retry`, { method: "POST" }),

  connectors: () =>
    request<{
      items: ConnectorState[];
      estimated_spend_usd: number;
    }>("/sourcing/connectors"),
  toggleConnector: (key: string, enabled: boolean) =>
    request<any>(`/sourcing/connectors/${key}`, { method: "PATCH", body: JSON.stringify({ enabled }) }),

  runScenario: (requisition_id = "req_java_bfsi") =>
    request<{ applications: number; stages: Record<string, number>; runs: number }>("/sim/run", {
      method: "POST",
      body: JSON.stringify({ requisition_id, shortlist_size: 3 }),
    }),


  interviews: (params: { status?: string; requisition_id?: string } = {}) => {
    const search = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => value && search.set(key, String(value)));
    return request<{ items: InterviewItem[]; total: number; active: number }>(`/interviews?${search}`);
  },
  offers: (params: { status?: string } = {}) => {
    const search = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => value && search.set(key, String(value)));
    return request<{ items: OfferItem[]; total: number; pipeline_value: number }>(`/offers?${search}`);
  },
  communications: (params: { direction?: string; channel?: string } = {}) => {
    const search = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => value && search.set(key, String(value)));
    return request<{
      items: CommunicationItem[];
      total: number;
      inbound: number;
      outbound: number;
    }>(`/communications?${search}`);
  },
  conversations: () =>
    request<{
      items: {
        application_id: string;
        stage: string;
        candidate: CandidateBrief;
        requisition: { id: string; title: string };
        run_id: string;
        reply_deadline?: string;
      }[];
      total: number;
    }>("/conversations"),
  search: (q: string) => request<SearchResults>(`/search?q=${encodeURIComponent(q)}`),
  setStage: (applicationId: string, stage: string, reason = "") =>
    request<Application>(`/applications/${applicationId}/stage`, {
      method: "PATCH",
      body: JSON.stringify({ stage, reason }),
    }),

  analytics: () => request<AnalyticsSummary>("/analytics/summary"),

  createUser: (body: { email: string; full_name: string; roles: string[] }) =>
    request<{ id: string; email: string; name: string; roles: string[]; temporary_password: string }>(
      "/admin/users",
      { method: "POST", body: JSON.stringify(body) },
    ),
  updateUser: (id: string, body: { roles?: string[]; is_active?: boolean; full_name?: string }) =>
    request<any>(`/admin/users/${id}`, { method: "PATCH", body: JSON.stringify(body) }),


  connectorCatalog: () => request<{ items: ConnectorCatalogItem[] }>("/sourcing/catalog"),
  configureConnector: (
    key: string,
    body: {
      mode?: string;
      base_url?: string;
      api_key?: string;
      partner_id?: string;
      region?: string;
      client_id?: string;
      client_secret?: string;
      refresh_token?: string;
      access_token?: string;
      api_version?: string;
      token_url?: string;
      search_path?: string;
      daily_quota?: number;
      cost_per_profile?: number;
      enabled?: boolean;
      notes?: string;
    },
  ) =>
    request<ConnectorState>(`/sourcing/connectors/${key}`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  talentPool: () =>
    request<{ total: number; items: { id: string; name: string; title: string; location: string }[]; note: string }>(
      "/sourcing/pool",
    ),
  importTalentPool: (rows: Record<string, string>[]) =>
    request<{ imported: number; updated: number; skipped: number; pool_size: number }>("/sourcing/pool/import", {
      method: "POST",
      body: JSON.stringify({ rows }),
    }),
  connectorReadiness: (key: string, mode?: string) =>
    request<ConnectorReadiness>(
      `/sourcing/connectors/${key}/readiness${mode ? `?mode=${encodeURIComponent(mode)}` : ""}`,
    ),
  testConnector: (key: string) =>
    request<ConnectorTestResult>(`/sourcing/connectors/${key}/test`, { method: "POST" }),
  syncConnector: (key: string, requisition_id?: string) =>
    request<{ ok: boolean; profiles_found: number; took_ms: number; message: string }>(
      `/sourcing/connectors/${key}/sync`,
      { method: "POST", body: JSON.stringify({ requisition_id }) },
    ),
  recordFeedback: (applicationId: string, body: FeedbackInput) =>
    request<{ status: string; application: Application }>(`/applications/${applicationId}/feedback`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  flags: () =>
    request<{
      items: {
        key: string;
        enabled: boolean;
        config_default: boolean;
        tenant_override: boolean | null;
        owner: string;
        description: string;
      }[];
    }>("/admin/flags"),
  setFlag: (key: string, enabled: boolean) =>
    request<any>(`/admin/flags/${key}`, { method: "PATCH", body: JSON.stringify({ enabled }) }),
  users: () => request<{ items: any[] }>("/admin/users"),
  audit: () => request<{ items: any[] }>("/admin/audit?limit=80"),
};
