import type { ReactNode } from "react";
import { Icon, type IconName } from "./Icon";

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="page-head">
      <div style={{ minWidth: 0 }}>
        {eyebrow && <div className="page-eyebrow">{eyebrow}</div>}
        <h1 style={{ marginTop: eyebrow ? 3 : 0 }}>{title}</h1>
        {description && <p className="page-sub">{description}</p>}
      </div>
      {actions && <div className="row wrap">{actions}</div>}
    </div>
  );
}

export function FilterChips({
  options,
  value,
  onChange,
}: {
  options: { key: string; label: string; count?: number }[];
  value: string;
  onChange: (key: string) => void;
}) {
  return (
    <div className="toolbar">
      {options.map((option) => (
        <button
          key={option.key || "all"}
          className={`chip ${value === option.key ? "active" : ""}`}
          onClick={() => onChange(option.key)}
          aria-pressed={value === option.key}
        >
          {option.label}
          {option.count != null && <span className="count">{option.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Pagination({
  page,
  pageSize,
  total,
  onPage,
}: {
  page: number;
  pageSize: number;
  total: number;
  onPage: (page: number) => void;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <div className="pager">
      <span>
        {total === 0 ? "0" : `${page * pageSize + 1}–${Math.min(total, (page + 1) * pageSize)}`} of {total}
      </span>
      <button className="btn sm ghost" disabled={page === 0} onClick={() => onPage(page - 1)} aria-label="Previous page">
        <Icon name="chevronLeft" size={14} />
      </button>
      <span>
        {page + 1} / {pages}
      </span>
      <button
        className="btn sm ghost"
        disabled={page + 1 >= pages}
        onClick={() => onPage(page + 1)}
        aria-label="Next page"
      >
        <Icon name="chevronRight" size={14} />
      </button>
    </div>
  );
}

export function TableSkeleton({ rows = 6 }: { rows?: number }) {
  return (
    <div style={{ padding: 12 }}>
      {Array.from({ length: rows }).map((_, index) => (
        <div key={index} className="skeleton skeleton-row" style={{ opacity: 1 - index * 0.08 }} />
      ))}
    </div>
  );
}

export function EmptyState({
  icon = "inbox",
  title,
  body,
  action,
}: {
  icon?: IconName;
  title: string;
  body?: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty" style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 8 }}>
      <div
        style={{
          width: 38,
          height: 38,
          borderRadius: 11,
          display: "grid",
          placeItems: "center",
          background: "var(--surface-2)",
          border: "1px solid var(--border-soft)",
          color: "var(--muted-2)",
        }}
      >
        <Icon name={icon} size={18} />
      </div>
      <div style={{ color: "var(--text)", fontWeight: 550 }}>{title}</div>
      {body && <div style={{ maxWidth: 380 }}>{body}</div>}
      {action && <div style={{ marginTop: 4 }}>{action}</div>}
    </div>
  );
}

export function StatCard({
  label,
  value,
  foot,
  delta,
  spark,
  tone,
}: {
  label: string;
  value: ReactNode;
  foot?: ReactNode;
  delta?: { value: string; up?: boolean };
  spark?: number[];
  tone?: string;
}) {
  const max = spark && spark.length ? Math.max(...spark, 1) : 1;
  return (
    <div className="card kpi">
      <div className="row">
        <div className="kpi-label">{label}</div>
        {delta && <span className={`stat-delta right ${delta.up ? "up" : "down"}`}>{delta.value}</span>}
      </div>
      <div className="kpi-value" style={tone ? { color: tone } : undefined}>
        {value}
      </div>
      {spark && spark.length >= 3 && (
        <div className="spark" aria-hidden="true">
          {spark.map((point, index) => (
            <i key={index} style={{ height: `${Math.max(6, (point / max) * 100)}%` }} />
          ))}
        </div>
      )}
      {foot && <div className="kpi-foot">{foot}</div>}
    </div>
  );
}

export function ConfirmDialog({
  open,
  title,
  body,
  confirmLabel = "Confirm",
  tone = "danger",
  busy,
  onConfirm,
  onClose,
}: {
  open: boolean;
  title: string;
  body?: string;
  confirmLabel?: string;
  tone?: "danger" | "ok" | "primary";
  busy?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  if (!open) return null;
  return (
    <div className="modal-scrim" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="modal" style={{ width: "min(440px, 94vw)" }} role="dialog" aria-modal="true">
        <header className="modal-head">
          <h2 style={{ fontSize: 17 }}>{title}</h2>
        </header>
        <div className="modal-body">
          {body && <p className="small muted">{body}</p>}
        </div>
        <footer className="modal-foot">
          <button className="btn ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button className={`btn ${tone}`} onClick={onConfirm} disabled={busy}>
            {busy ? "Working…" : confirmLabel}
          </button>
        </footer>
      </div>
    </div>
  );
}
