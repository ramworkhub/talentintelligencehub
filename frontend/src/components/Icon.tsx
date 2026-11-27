import type { SVGProps } from "react";

const PATHS: Record<string, string[]> = {
  dashboard: ["M3 3h7v7H3z", "M14 3h7v4h-7z", "M14 10h7v11h-7z", "M3 13h7v8H3z"],
  briefcase: ["M3 8h18v12H3z", "M9 8V5h6v3", "M3 13h18"],
  users: ["M16 19v-1a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v1", "M9.5 10.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7", "M21 19v-1a4 4 0 0 0-3-3.85", "M16 3.6a3.5 3.5 0 0 1 0 6.8"],
  inbox: ["M3 12h5l2 3h4l2-3h5", "M4.5 5h15l1.5 7v6H3v-6z"],
  plug: ["M9 3v5", "M15 3v5", "M6 8h12v3a6 6 0 0 1-12 0z", "M12 17v4"],
  workflow: ["M5 4h5v5H5z", "M14 15h5v5h-5z", "M7.5 9v4a2 2 0 0 0 2 2H14"],
  chart: ["M4 20V10", "M10 20V4", "M16 20v-7", "M22 20H2"],
  settings: ["M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6", "M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-2.9 1.2V22a2 2 0 1 1-4 0v-.1A1.7 1.7 0 0 0 6.6 20.4l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.7 1.7 0 0 0 2 15H2a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-2.9l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.7 1.7 0 0 0 9 4.6V4a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 2.9 1.5l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.7 1.7 0 0 0 20 11h.1a2 2 0 1 1 0 4z"],
  search: ["M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16", "M21 21l-4.3-4.3"],
  bell: ["M18 8a6 6 0 1 0-12 0c0 7-3 8-3 8h18s-3-1-3-8", "M10.3 21a2 2 0 0 0 3.4 0"],
  menu: ["M3 6h18", "M3 12h18", "M3 18h18"],
  chevronRight: ["M9 6l6 6-6 6"],
  chevronLeft: ["M15 6l-6 6 6 6"],
  chevronDown: ["M6 9l6 6 6-6"],
  plus: ["M12 5v14", "M5 12h14"],
  arrowRight: ["M5 12h14", "M13 6l6 6-6 6"],
  check: ["M20 6L9 17l-5-5"],
  x: ["M18 6L6 18", "M6 6l12 12"],
  clock: ["M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18", "M12 7v5l3 2"],
  mail: ["M3 6h18v12H3z", "M3 7l9 6 9-6"],
  calendar: ["M4 5h16v16H4z", "M8 3v4", "M16 3v4", "M4 10h16"],
  file: ["M14 3H6v18h12V7z", "M14 3v4h4", "M8 13h8", "M8 17h5"],
  play: ["M8 5l11 7-11 7z"],
  refresh: ["M20 11a8 8 0 1 0-2.3 5.7", "M20 5v6h-6"],
  external: ["M14 4h6v6", "M20 4l-9 9", "M18 14v6H4V6h6"],
  filter: ["M3 5h18l-7 8v6l-4-2v-4z"],
  user: ["M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8", "M20 21v-1a6 6 0 0 0-6-6h-4a6 6 0 0 0-6 6v1"],
  logout: ["M15 4h5v16h-5", "M10 8l-4 4 4 4", "M6 12h9"],
  shield: ["M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z", "M9 12l2 2 4-4"],
  spark: ["M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"],
  alert: ["M12 4l9 16H3z", "M12 10v4", "M12 17h.01"],
  sun: ["M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10", "M12 2v2", "M12 20v2", "M4.9 4.9l1.4 1.4", "M17.7 17.7l1.4 1.4", "M2 12h2", "M20 12h2", "M4.9 19.1l1.4-1.4", "M17.7 6.3l1.4-1.4"],
  moon: ["M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z"],
  target: ["M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18", "M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10", "M12 13a1 1 0 1 0 0-2 1 1 0 0 0 0 2"],
  message: ["M21 12a8 8 0 0 1-8 8H8l-5 3V12a8 8 0 0 1 8-8h2a8 8 0 0 1 8 8z"],
  dollar: ["M12 3v18", "M17 7.5c0-1.9-2.2-3-5-3s-5 1.1-5 3 2.2 2.7 5 3.2 5 1.3 5 3.3-2.2 3-5 3-5-1.2-5-3.2"],
};

export type IconName = keyof typeof PATHS | string;

export function Icon({
  name,
  size = 18,
  ...rest
}: { name: IconName; size?: number } & Omit<SVGProps<SVGSVGElement>, "name">) {
  const paths = PATHS[name] ?? PATHS.spark;
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.7}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...rest}
    >
      {paths.map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  );
}
