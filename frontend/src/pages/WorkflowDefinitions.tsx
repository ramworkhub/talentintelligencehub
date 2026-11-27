import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { Badge, Card, Empty, Loading } from "../components/ui";
import { PageHeader } from "../components/PageKit";

const TYPE_TONE: Record<string, string> = {
  agent: "info",
  gate: "warn",
  fanout: "violet",
  join: "",
  signal: "violet",
  router: "",
  end: "ok",
};

export function WorkflowDefinitions() {
  const meta = useAsync(() => api.meta(), []);

  if (meta.loading && !meta.data) return <Loading label="Loading workflow definitions" />;
  if (!meta.data) return <Card><Empty>{meta.error ?? "No definitions"}</Empty></Card>;

  return (
    <div className="content">
      <PageHeader
        eyebrow="Automation"
        title="Workflow map"
        description="Topology is data, not code. Runs pin a definition version, so editing a workflow never changes work already in flight."
        actions={<Badge tone="info">{meta.data.workflows.length} workflows · {meta.data.agents.length} agents</Badge>}
      />

      {meta.data.workflows.map((workflow) => {
        type MetaNode = {
          name: string;
          type: string;
          agent?: string | null;
          approval?: string | null;
          next?: string | null;
        };
        const nodes = workflow.nodes as MetaNode[];
        const byName = new Map<string, MetaNode>(nodes.map((node: MetaNode) => [node.name, node]));
        const chain: MetaNode[] = [];
        let cursor: string | undefined = workflow.start;
        const seen = new Set<string>();
        while (cursor && !seen.has(cursor)) {
          const node: MetaNode | undefined = byName.get(cursor);
          if (!node) break;
          seen.add(cursor);
          chain.push(node);
          if (node.next) cursor = node.next;
          else if (node.type === "end") break;
          else cursor = undefined;
        }
        return (
          <Card
            key={workflow.key}
            title={workflow.key.replace(/_/g, " ")}
            subtitle={workflow.description || `version ${workflow.version}`}
            actions={<Badge>v{workflow.version}</Badge>}
          >
            <div className="graph">
              {chain.map((node, index) => (
                <div key={node.name} style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <div className={`node-box ${node.type}`}>
                    <div className="node-meta">{node.type}</div>
                    <div className="node-name">{node.agent ? node.agent.replace(/_/g, " ") : node.name.replace(/_/g, " ")}</div>
                    {node.approval && <Badge tone="warn">{node.approval.replace(/_/g, " ")}</Badge>}
                  </div>
                  {index < chain.length - 1 && <span className="node-arrow">→</span>}
                </div>
              ))}
            </div>
            {workflow.key === "candidate_outreach" && (
              <div className="tiny muted-2" style={{ marginTop: 6 }}>
                Branch: interested → schedule → confirm; anything else → closed. Timeout (72h) closes the run.
              </div>
            )}
            {workflow.key === "requisition_pipeline" && (
              <div className="tiny muted-2" style={{ marginTop: 6 }}>
                Fan-out creates one screening run per sourced candidate; the parent joins before the shortlist gate.
                Rejection at the JD gate re-enters intake under a new epoch.
              </div>
            )}
          </Card>
        );
      })}

      <Card title="Agent authority" subtitle="Encoded in config/agents.yaml and enforced at the tool boundary">
        <table className="table">
          <thead>
            <tr>
              <th>Agent</th>
              <th>Autonomy</th>
              <th>Tools</th>
              <th>Gate flag</th>
            </tr>
          </thead>
          <tbody>
            {meta.data.agents.map((agent) => (
              <tr key={agent.key}>
                <td>
                  <div style={{ fontWeight: 550 }}>{agent.label || agent.key}</div>
                  <div className="tiny muted-2 mono">{agent.key}</div>
                </td>
                <td>
                  <Badge tone={agent.autonomy === "autonomous" ? "ok" : agent.autonomy === "controlled" ? "info" : "warn"}>
                    {agent.autonomy}
                  </Badge>
                </td>
                <td className="tiny muted mono">{agent.tools.join(", ")}</td>
                <td>
                  {agent.flag ? (
                    <Badge tone={agent.flag_enabled ? "ok" : ""}>
                      {agent.flag} {agent.flag_enabled ? "on" : "off"}
                    </Badge>
                  ) : (
                    <span className="tiny muted-2">none</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
