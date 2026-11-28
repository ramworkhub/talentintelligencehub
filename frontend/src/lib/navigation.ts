import type { IconName } from "../components/Icon";

export interface NavItem {
  to: string;
  label: string;
  icon: IconName;
  end?: boolean;
  badge?: "approvals";
  permission?: string;
}

export const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: "Overview",
    items: [{ to: "/", label: "Talent Intelligence Hub", icon: "dashboard", end: true }],
  },
  {
    label: "Hiring",
    items: [
      { to: "/requisitions", label: "Requisitions", icon: "briefcase" },
      { to: "/candidates", label: "Candidates", icon: "users" },
      { to: "/approvals", label: "HITL Inbox", icon: "inbox", badge: "approvals" },
      { to: "/interviews", label: "Interviews", icon: "calendar" },
      { to: "/offers", label: "Offers", icon: "dollar" },
      { to: "/communications", label: "Conversations", icon: "message" },
      { to: "/sourcing", label: "Job boards", icon: "plug" },
    ],
  },
  {
    label: "Automation",
    items: [
      { to: "/workflows", label: "Agent runs", icon: "workflow" },
      { to: "/workflows/definitions", label: "Workflow map", icon: "target" },
      { to: "/simulation", label: "Simulation", icon: "play" },
    ],
  },
  {
    label: "Insight & control",
    items: [
      { to: "/analytics", label: "Analytics", icon: "chart" },
      { to: "/admin", label: "Administration", icon: "settings", permission: "flag:read" },
    ],
  },
];

export const ALL_NAV = NAV_GROUPS.flatMap((group) => group.items);

export function navLabel(pathname: string): { label: string; parent?: string } {
  const match = ALL_NAV.find((item) =>
    item.end ? pathname === item.to : pathname === item.to || pathname.startsWith(item.to + "/"),
  );
  if (pathname.startsWith("/requisitions/")) return { label: "Requisition", parent: "Requisitions" };
  if (pathname.startsWith("/candidates/")) return { label: "Candidate", parent: "Candidates" };
  if (pathname.startsWith("/workflows/") && pathname !== "/workflows/definitions")
    return { label: "Run detail", parent: "Agent runs" };
  return { label: match?.label ?? "Workspace", parent: "Workspace" };
}
