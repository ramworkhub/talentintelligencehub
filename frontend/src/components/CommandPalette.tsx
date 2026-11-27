import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type SearchResults } from "../lib/api";
import { ALL_NAV } from "../lib/navigation";
import { Icon } from "./Icon";

type Entry = { key: string; label: string; hint?: string; group: string; icon: string; go: () => void };

export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResults | null>(null);
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      setQuery("");
      setResults(null);
      setActive(0);
      const timer = window.setTimeout(() => inputRef.current?.focus(), 30);
      return () => window.clearTimeout(timer);
    }
  }, [open]);

  useEffect(() => {
    if (!open || query.trim().length < 2) {
      setResults(null);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      api
        .search(query.trim())
        .then((data) => !cancelled && setResults(data))
        .catch(() => !cancelled && setResults(null));
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query, open]);

  const entries = useMemo<Entry[]>(() => {
    const term = query.trim().toLowerCase();
    const pages = ALL_NAV.filter((item) => !term || item.label.toLowerCase().includes(term)).map((item) => ({
      key: `page:${item.to}`,
      label: item.label,
      hint: item.to,
      group: "Pages",
      icon: item.icon,
      go: () => navigate(item.to),
    }));
    const reqs =
      results?.requisitions.map((req) => ({
        key: `req:${req.id}`,
        label: req.title,
        hint: `${req.client || "internal"} · ${req.status.replace(/_/g, " ")}`,
        group: "Requisitions",
        icon: "briefcase",
        go: () => navigate(`/requisitions/${req.id}`),
      })) ?? [];
    const candidates =
      results?.candidates.map((candidate) => ({
        key: `cand:${candidate.candidate_id}`,
        label: candidate.name,
        hint: `${candidate.title} · ${candidate.stage.replace(/_/g, " ")}`,
        group: "Candidates",
        icon: "user",
        go: () => navigate(`/candidates/${candidate.candidate_id}`),
      })) ?? [];
    const runs =
      results?.runs.map((run) => ({
        key: `run:${run.id}`,
        label: run.definition.replace(/_/g, " "),
        hint: `${run.status.replace(/_/g, " ")} · ${run.id.slice(-8)}`,
        group: "Runs",
        icon: "workflow",
        go: () => navigate(`/workflows/${run.id}`),
      })) ?? [];
    return [...pages, ...reqs, ...candidates, ...runs];
  }, [query, results, navigate]);

  useEffect(() => setActive(0), [query, results]);

  if (!open) return null;

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((value) => Math.min(entries.length - 1, value + 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((value) => Math.max(0, value - 1));
    } else if (event.key === "Enter" && entries[active]) {
      event.preventDefault();
      entries[active].go();
      onClose();
    } else if (event.key === "Escape") {
      onClose();
    }
  };

  let lastGroup = "";
  return (
    <div className="palette-scrim" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="palette" role="dialog" aria-modal="true" aria-label="Search">
        <input
          ref={inputRef}
          className="palette-input"
          placeholder="Search pages, requisitions, candidates, runs…"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={onKeyDown}
        />
        <div className="palette-list">
          {entries.length === 0 && <div className="popover-empty">No matches for “{query}”.</div>}
          {entries.map((entry, index) => {
            const header = entry.group !== lastGroup ? entry.group : null;
            lastGroup = entry.group;
            return (
              <div key={entry.key}>
                {header && <div className="palette-group">{header}</div>}
                <div
                  className={`palette-item ${index === active ? "active" : ""}`}
                  onMouseEnter={() => setActive(index)}
                  onClick={() => {
                    entry.go();
                    onClose();
                  }}
                >
                  <Icon name={entry.icon} size={15} />
                  <span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis" }}>
                    {entry.label}
                  </span>
                  {entry.hint && <span className="hint">{entry.hint}</span>}
                </div>
              </div>
            );
          })}
        </div>
        <div className="palette-foot">
          <span>↑↓ navigate</span>
          <span>↵ open</span>
          <span>esc close</span>
        </div>
      </div>
    </div>
  );
}
