import { useId } from "react";

type Point = { label: string; value: number };

function clamp01(value: number): number {
  return Math.max(0, Math.min(1, value));
}

/** Catmull-Rom → cubic bezier, so the trend reads like the reference's soft curve. */
function smoothPath(points: Array<[number, number]>): string {
  if (points.length === 0) return "";
  if (points.length === 1) return `M ${points[0][0]},${points[0][1]}`;
  let path = `M ${points[0][0]},${points[0][1]}`;
  for (let index = 0; index < points.length - 1; index += 1) {
    const p0 = points[index - 1] ?? points[index];
    const p1 = points[index];
    const p2 = points[index + 1];
    const p3 = points[index + 2] ?? p2;
    const c1x = p1[0] + (p2[0] - p0[0]) / 6;
    const c1y = p1[1] + (p2[1] - p0[1]) / 6;
    const c2x = p2[0] - (p3[0] - p1[0]) / 6;
    const c2y = p2[1] - (p3[1] - p1[1]) / 6;
    path += ` C ${c1x},${c1y} ${c2x},${c2y} ${p2[0]},${p2[1]}`;
  }
  return path;
}

export function AreaChart({
  data,
  height = 230,
  accent = "var(--accent)",
  accent2 = "var(--accent-2)",
}: {
  data: Point[];
  height?: number;
  accent?: string;
  accent2?: string;
}) {
  const rawId = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const width = 760;
  const padding = { top: 18, right: 12, bottom: 26, left: 12 };
  const innerW = width - padding.left - padding.right;
  const innerH = height - padding.top - padding.bottom;
  const max = Math.max(1, ...data.map((point) => point.value));
  const count = Math.max(1, data.length - 1);
  const points: Array<[number, number]> = data.map((point, index) => [
    padding.left + (index / count) * innerW,
    padding.top + innerH - (point.value / max) * innerH,
  ]);
  const line = smoothPath(points);
  const area =
    points.length > 0
      ? `${line} L ${points[points.length - 1][0]},${padding.top + innerH} L ${points[0][0]},${padding.top + innerH} Z`
      : "";
  const grid = [0, 0.25, 0.5, 0.75, 1].map((ratio) => padding.top + innerH * ratio);
  const last = points[points.length - 1];

  return (
    <div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="Hiring velocity trend"
        style={{ width: "100%", height: "auto", display: "block", overflow: "visible" }}
      >
        <defs>
          <linearGradient id={`fill-${rawId}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={accent} stopOpacity="0.38" />
            <stop offset="55%" stopColor={accent2} stopOpacity="0.14" />
            <stop offset="100%" stopColor={accent2} stopOpacity="0" />
          </linearGradient>
          <linearGradient id={`line-${rawId}`} x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor={accent} />
            <stop offset="100%" stopColor={accent2} />
          </linearGradient>
        </defs>

        {grid.map((y) => (
          <line
            key={y}
            x1={padding.left}
            x2={width - padding.right}
            y1={y}
            y2={y}
            stroke="currentColor"
            strokeOpacity="0.10"
            strokeDasharray="3 5"
          />
        ))}

        <path d={area} fill={`url(#fill-${rawId})`} />
        <path
          d={line}
          fill="none"
          stroke={`url(#line-${rawId})`}
          strokeWidth="2.6"
          strokeLinecap="round"
        />
        {last && (
          <>
            <circle cx={last[0]} cy={last[1]} r="9" fill={accent2} opacity="0.16" />
            <circle cx={last[0]} cy={last[1]} r="4" fill={accent2} stroke="#fff" strokeWidth="1.6" />
          </>
        )}
      </svg>
      <div className="row tiny muted-2" style={{ justifyContent: "space-between", marginTop: 2 }}>
        <span>{data[0]?.label}</span>
        <span>{data[Math.floor(data.length / 2)]?.label}</span>
        <span>{data[data.length - 1]?.label}</span>
      </div>
    </div>
  );
}

export function Donut({
  value,
  caption,
  size = 112,
  stroke = 11,
  tone = "var(--accent)",
  display,
}: {
  value: number;
  caption: string;
  size?: number;
  stroke?: number;
  tone?: string;
  display?: string;
}) {
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const filled = circumference * clamp01(value / 100);
  return (
    <div className="donut" style={{ width: size, height: size }}>
      <svg width={size} height={size} aria-hidden="true">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="var(--surface-3)"
          strokeWidth={stroke}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={tone}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${filled} ${circumference - filled}`}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
      </svg>
      <div className="donut-center">
        <b>{display ?? `${Math.round(value)}%`}</b>
        <span>{caption}</span>
      </div>
    </div>
  );
}
