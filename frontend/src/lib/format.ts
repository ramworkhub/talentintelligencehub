export function timeAgo(iso?: string): string {
  if (!iso) return "—";
  const then = new Date(iso).getTime();
  const diff = Date.now() - then;
  const minutes = Math.round(diff / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days}d ago`;
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function dateTime(iso?: string): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function money(value?: number | null): string {
  if (value == null) return "—";
  if (value >= 10000000) return `₹${(value / 10000000).toFixed(2)} Cr`;
  if (value >= 100000) return `₹${(value / 100000).toFixed(1)} L`;
  return `₹${value.toLocaleString("en-IN")}`;
}

export function pct(value?: number | null): string {
  if (value == null) return "—";
  return `${Math.round(value * 100)}%`;
}

export const STAGES = [
  "sourced",
  "parsed",
  "matched",
  "screened",
  "approved",
  "contacted",
  "responded",
  "interview",
  "offer",
  "hired",
] as const;

export const STAGE_LABEL: Record<string, string> = {
  sourced: "Sourced",
  parsed: "Parsed",
  matched: "Matched",
  screened: "Screened",
  shortlisted: "Shortlisted",
  approved: "Shortlisted",
  contacted: "Contacted",
  responded: "Responded",
  interview: "Interview",
  offer: "Offer",
  hired: "Hired",
  rejected: "Rejected",
  declined: "Declined",
  withdrawn: "Withdrawn",
};

export const STATUS_TONE: Record<string, string> = {
  draft: "",
  pending_approval: "warn",
  sourcing: "info",
  shortlisting: "info",
  approved: "ok",
  outreach: "violet",
  closed: "ok",
  cancelled: "bad",
  running: "info",
  waiting_approval: "warn",
  waiting_children: "warn",
  waiting_signal: "warn",
  paused_budget: "warn",
  completed: "ok",
  failed: "bad",
  created: "",
  pending: "warn",
  escalated: "bad",
  rejected: "bad",
};

export function initials(name?: string): string {
  if (!name) return "··";
  return name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");
}

export function scoreTone(score?: number | null): string {
  if (score == null) return "";
  if (score >= 75) return "high";
  if (score >= 55) return "mid";
  return "";
}
