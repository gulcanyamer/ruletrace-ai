"use client";

import "@xyflow/react/dist/style.css";
import { Background, Controls, Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { useMemo, useState } from "react";
import { Badge, EmptyState, ErrorState, Loading, PageHeader, Panel, cx } from "@/components/ui";
import { api, type GraphData } from "@/lib/api";
import { humanize } from "@/lib/format";
import { useApi } from "@/lib/useApi";

type GNode = GraphData["nodes"][number];
type Kind = GraphData["edges"][number]["kind"];

const KINDS: { kind: Kind; label: string; swatch: string }[] = [
  { kind: "conflict", label: "Potential conflicts", swatch: "bg-contra" },
  { kind: "references", label: "Cross-references", swatch: "bg-ink-3" },
  { kind: "supersedes", label: "Version history", swatch: "bg-review" },
  { kind: "shared_topic", label: "Shared topics", swatch: "bg-accent" },
];

function DocNode({ data, selected }: NodeProps<Node<{ doc: GNode }>>) {
  const d = data.doc;
  return (
    <div className={cx("w-[190px] rounded-md border bg-surface px-3 py-2 text-left shadow-sm", selected ? "border-accent ring-2 ring-accent/30" : "border-rule", !d.is_latest && "opacity-70 border-dashed")}>
      <Handle type="target" position={Position.Left} className="!size-1.5 !border-0 !bg-ink-3" />
      <div className="flex items-center justify-between gap-2 text-[11px] text-ink-3">
        <span className="font-medium text-ink-2">{d.doc_code}</span>
        <span>v{d.version}</span>
      </div>
      <p className="mt-0.5 text-[13px] font-medium leading-snug text-ink">{d.title}</p>
      <div className="mt-1 flex items-center gap-1.5 text-[11px] text-ink-3">
        {humanize(d.doc_type)}
        {!d.is_latest && <span>, superseded</span>}
        {d.conflict_count > 0 && <span className="ml-auto rounded bg-contra-soft px-1 font-medium text-contra">{d.conflict_count} conflicts</span>}
      </div>
      <Handle type="source" position={Position.Right} className="!size-1.5 !border-0 !bg-ink-3" />
    </div>
  );
}
const nodeTypes = { doc: DocNode };

function layout(nodes: GNode[], edges: GraphData["edges"]) {
  // Current documents on a circle; superseded versions placed outside their successor.
  const current = nodes.filter((n) => n.is_latest);
  const radius = Math.max(240, current.length * 32);
  const pos: Record<string, { x: number; y: number }> = {};
  current.forEach((n, i) => {
    const a = (2 * Math.PI * i) / current.length - Math.PI / 2;
    pos[n.id] = { x: radius * Math.cos(a), y: radius * Math.sin(a) };
  });
  nodes.filter((n) => !n.is_latest).forEach((n, i) => {
    const succ = edges.find((e) => e.kind === "supersedes" && e.target === n.id)?.source;
    const p = succ ? pos[succ] : undefined;
    pos[n.id] = p ? { x: p.x * 1.55, y: p.y * 1.55 } : { x: -radius * 1.6, y: i * 90 };
  });
  return pos;
}

export default function RelationshipsPage() {
  const graph = useApi(api.graph);
  const [visible, setVisible] = useState<Record<Kind, boolean>>({ conflict: true, references: true, supersedes: true, shared_topic: false });
  const [selected, setSelected] = useState<string | null>(null);

  const { nodes, edges } = useMemo(() => {
    if (!graph.data) return { nodes: [], edges: [] };
    const pos = layout(graph.data.nodes, graph.data.edges);
    const nodes: Node<{ doc: GNode }>[] = graph.data.nodes.map((d) => ({ id: d.id, type: "doc", position: pos[d.id], data: { doc: d }, selected: d.id === selected }));
    const style: Record<Kind, Partial<Edge>> = {
      conflict: { style: { stroke: "var(--contra)" }, animated: false },
      references: { style: { stroke: "var(--ink-3)", strokeWidth: 1, opacity: 0.45 }, markerEnd: { type: MarkerType.ArrowClosed, color: "var(--ink-3)" } },
      supersedes: { style: { stroke: "var(--review)", strokeDasharray: "6 4" }, markerEnd: { type: MarkerType.ArrowClosed, color: "var(--review)" } },
      shared_topic: { style: { stroke: "var(--accent)", strokeDasharray: "2 4" } },
    };
    const edges: Edge[] = graph.data.edges
      .filter((e) => visible[e.kind])
      .map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        type: "straight",
        label: selected && (e.source === selected || e.target === selected) ? e.label : undefined,
        labelStyle: { fill: "var(--ink-2)", fontSize: 11 },
        labelBgStyle: { fill: "var(--surface)" },
        ...style[e.kind],
        style: { ...style[e.kind].style, strokeWidth: e.kind === "conflict" ? 1.2 + e.weight : (style[e.kind].style as { strokeWidth?: number })?.strokeWidth ?? 1.4, opacity: selected && e.source !== selected && e.target !== selected ? 0.1 : e.kind === "references" && !selected ? 0.4 : 1 },
      }));
    return { nodes, edges };
  }, [graph.data, visible, selected]);

  const sel = graph.data?.nodes.find((n) => n.id === selected);
  const selEdges = graph.data?.edges.filter((e) => selected && (e.source === selected || e.target === selected)) ?? [];
  const name = (id: string) => graph.data?.nodes.find((n) => n.id === id)?.doc_code ?? id;

  return (
    <>
      <PageHeader title="Document relationships" description="How documents cite each other, which versions replace which, and where their rules conflict. Select a document to focus its connections." />
      <div className="mb-3 flex flex-wrap gap-4 text-sm" role="group" aria-label="Relationship types">
        {KINDS.map((k) => (
          <label key={k.kind} className="flex items-center gap-2 text-ink-2">
            <input type="checkbox" checked={visible[k.kind]} onChange={(e) => setVisible((v) => ({ ...v, [k.kind]: e.target.checked }))} className="accent-[var(--accent)]" />
            <span className={cx("h-0.5 w-5 rounded", k.swatch)} aria-hidden /> {k.label}
          </label>
        ))}
      </div>
      {graph.loading && <Loading label="Building graph" />}
      {graph.error && <ErrorState message={graph.error} onRetry={graph.reload} />}
      {graph.data && graph.data.nodes.length === 0 && <EmptyState title="No documents yet" />}
      {graph.data && graph.data.nodes.length > 0 && (
        <div className="grid gap-6 xl:grid-cols-[1fr_320px]">
          <div className="h-[640px] rounded-lg border border-rule bg-surface" aria-label="Interactive graph of document relationships">
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              fitView
              minZoom={0.3}
              nodesConnectable={false}
              onNodeClick={(_, n) => setSelected(n.id === selected ? null : n.id)}
              onPaneClick={() => setSelected(null)}
              proOptions={{ hideAttribution: true }}
            >
              <Background color="var(--rule)" gap={24} size={1} />
              <Controls showInteractive={false} />
            </ReactFlow>
          </div>
          <aside aria-label="Selected document">
            {sel ? (
              <Panel title={sel.title} description={`${sel.doc_code} v${sel.version}${sel.is_latest ? "" : ", superseded"}`}>
                <div className="mb-3 flex flex-wrap gap-1">{sel.topics.map((t) => <Badge key={t}>{humanize(t)}</Badge>)}</div>
                <ul className="space-y-2.5 text-sm">
                  {selEdges.map((e) => (
                    <li key={e.id} className="border-l-2 border-rule pl-2.5">
                      <p className="font-medium">
                        {humanize(e.kind)}: {e.source === selected ? name(e.target) : name(e.source)}
                      </p>
                      <p className="text-ink-3">{e.label}</p>
                      {e.details.map((d) => <p key={d} className="text-xs text-ink-2">{d}</p>)}
                    </li>
                  ))}
                  {selEdges.length === 0 && <li className="text-ink-3">No relationships found.</li>}
                </ul>
              </Panel>
            ) : (
              <EmptyState title="Select a document">Its references, versions and conflicts are listed here.</EmptyState>
            )}
          </aside>
        </div>
      )}
    </>
  );
}
