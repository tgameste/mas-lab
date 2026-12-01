//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  Box,
  Checkbox,
  Divider,
  GeneralSize,
  Link,
  Stack,
  Tag,
  Tooltip,
  Typography,
} from "@open-ui-kit/core";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";

import {
  ancestorsOf,
  attributesOf,
  CLASSES,
  classById,
  LAYERS,
  MAS_NAMESPACE,
  OBJECT_PROPERTIES,
  ONTOLOGY_DOCS_URL,
  ontologyStats,
  subclassesOf,
  WEBVOWL_URL,
  type OntoLayer,
} from "./masOntology";
import {
  buildOntologyGraph,
  LAYER_COLORS,
  type ClassNodeData,
} from "./ontologyGraph";
import { ontologyNodeTypes } from "./ClassNode";

type Selection =
  | { kind: "class"; id: string }
  | { kind: "property"; id: string }
  | null;

const PANEL_BG = "rgba(19, 26, 35, 0.72)";
const PANEL_BORDER = "1px solid rgba(255, 255, 255, 0.08)";

function StatRow({ label, value }: { label: string; value: number | string }) {
  return (
    <Stack direction="row" sx={{ justifyContent: "space-between", py: "2px" }}>
      <Typography variant="body2" sx={{ color: "#9aa0b4" }}>
        {label}
      </Typography>
      <Typography variant="body2" sx={{ color: "#eef1f8", fontWeight: 600 }}>
        {value}
      </Typography>
    </Stack>
  );
}

function LayerSwatch({ color }: { color: string }) {
  return (
    <span
      style={{
        display: "inline-block",
        width: 10,
        height: 10,
        borderRadius: 3,
        background: color,
        flexShrink: 0,
      }}
    />
  );
}

function LayerTag({ layer }: { layer: OntoLayer }) {
  const color = LAYER_COLORS[layer];
  const info = LAYERS.find((l) => l.id === layer);
  return (
    <Tag
      size={GeneralSize.Small}
      sx={{ color, background: `${color}22`, border: `1px solid ${color}66` }}
    >
      {info?.label ?? layer}
    </Tag>
  );
}

/** Inner canvas: owns the xyflow state and refits when the layer set changes. */
function OntologyCanvas({
  visibleLayers,
  onSelect,
}: {
  visibleLayers: Set<OntoLayer>;
  onSelect: (selection: Selection) => void;
}) {
  const graph = useMemo(
    () => buildOntologyGraph(visibleLayers),
    [visibleLayers],
  );
  const [nodes, setNodes, onNodesChange] = useNodesState<Node<ClassNodeData>>(
    graph.nodes,
  );
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(graph.edges);
  const { fitView } = useReactFlow();

  useEffect(() => {
    setNodes(graph.nodes);
    setEdges(graph.edges);
    const id = window.requestAnimationFrame(() =>
      fitView({ padding: 0.2, duration: 300 }),
    );
    return () => window.cancelAnimationFrame(id);
  }, [graph, setNodes, setEdges, fitView]);

  const onNodeClick = useCallback(
    (_: unknown, node: Node) => onSelect({ kind: "class", id: node.id }),
    [onSelect],
  );
  const onEdgeClick = useCallback(
    (_: unknown, edge: Edge) => {
      const data = edge.data as { kind?: string; propertyId?: string } | undefined;
      if (data?.kind === "objectProperty" && data.propertyId) {
        onSelect({ kind: "property", id: data.propertyId });
      }
    },
    [onSelect],
  );

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      onNodeClick={onNodeClick}
      onEdgeClick={onEdgeClick}
      onPaneClick={() => onSelect(null)}
      nodeTypes={ontologyNodeTypes}
      proOptions={{ hideAttribution: true }}
      fitView
      minZoom={0.2}
      maxZoom={2.5}
      nodesConnectable={false}
      colorMode="dark"
    >
      <Controls showInteractive={false} />
      <Background gap={18} size={1} color="#232a3d" />
      <MiniMap
        pannable
        zoomable
        nodeColor={(n) =>
          LAYER_COLORS[(n.data as ClassNodeData).layer] ?? "#8a90a6"
        }
        maskColor="rgba(10, 12, 20, 0.7)"
        style={{ background: "#0d1018" }}
      />
    </ReactFlow>
  );
}

function SelectionDetails({ selection }: { selection: Selection }) {
  if (!selection) {
    return (
      <Typography variant="body2" sx={{ color: "#8a90a6" }}>
        Select a class or property in the visualisation to inspect it.
      </Typography>
    );
  }

  if (selection.kind === "property") {
    const prop = OBJECT_PROPERTIES.find((p) => p.id === selection.id);
    if (!prop) return null;
    return (
      <Stack sx={{ gap: "10px" }}>
        <Stack sx={{ gap: "2px" }}>
          <Typography variant="caption" sx={{ color: "#8a90a6" }}>
            Name
          </Typography>
          <Typography sx={{ color: "#eef1f8", fontWeight: 700, fontFamily: "monospace" }}>
            {prop.label}
          </Typography>
        </Stack>
        <Stack direction="row" sx={{ gap: "8px", alignItems: "center" }}>
          <Tag size={GeneralSize.Small} sx={{ color: "#c7ccda", background: "rgba(255,255,255,0.06)" }}>
            Object property
          </Tag>
          <LayerTag layer={prop.layer} />
        </Stack>
        <Stack sx={{ gap: "2px" }}>
          <Typography variant="caption" sx={{ color: "#8a90a6" }}>
            Domain → Range
          </Typography>
          <Typography variant="body2" sx={{ color: "#d7dbe8", fontFamily: "monospace" }}>
            {prop.domain} → {prop.range}
          </Typography>
        </Stack>
        <Stack sx={{ gap: "2px" }}>
          <Typography variant="caption" sx={{ color: "#8a90a6" }}>
            Comment
          </Typography>
          <Typography variant="body2" sx={{ color: "#aab0c4", lineHeight: 1.6 }}>
            {prop.comment}
          </Typography>
        </Stack>
      </Stack>
    );
  }

  const cls = classById(selection.id);
  if (!cls) return null;
  const parent = cls.parent ? classById(cls.parent) : undefined;
  const children = subclassesOf(cls.id);
  const attrs = attributesOf(cls.id);
  const ownAttrs = new Set(cls.ownAttributes ?? []);
  const related = OBJECT_PROPERTIES.filter(
    (p) => p.domain === cls.id || p.range === cls.id,
  );

  return (
    <Stack sx={{ gap: "10px" }}>
      <Stack sx={{ gap: "2px" }}>
        <Typography variant="caption" sx={{ color: "#8a90a6" }}>
          Name
        </Typography>
        <Typography sx={{ color: "#eef1f8", fontWeight: 700, fontFamily: "monospace" }}>
          {cls.label}
        </Typography>
      </Stack>

      <Stack direction="row" sx={{ gap: "8px", alignItems: "center", flexWrap: "wrap" }}>
        <Tag size={GeneralSize.Small} sx={{ color: "#c7ccda", background: "rgba(255,255,255,0.06)" }}>
          Class
        </Tag>
        {cls.abstract && (
          <Tag size={GeneralSize.Small} sx={{ color: "#aab0c4", background: "transparent", border: "1px dashed #aab0c4" }}>
            abstract
          </Tag>
        )}
        <LayerTag layer={cls.layer} />
      </Stack>

      {parent && (
        <Stack sx={{ gap: "2px" }}>
          <Typography variant="caption" sx={{ color: "#8a90a6" }}>
            Subclass of
          </Typography>
          <Typography variant="body2" sx={{ color: "#d7dbe8", fontFamily: "monospace" }}>
            {ancestorsOf(cls.id).map((a) => a.label).reverse().join(" › ")}
          </Typography>
        </Stack>
      )}

      {children.length > 0 && (
        <Stack sx={{ gap: "4px" }}>
          <Typography variant="caption" sx={{ color: "#8a90a6" }}>
            Subclasses
          </Typography>
          <Stack direction="row" sx={{ gap: "4px", flexWrap: "wrap" }}>
            {children.map((c) => (
              <Tag
                key={c.id}
                size={GeneralSize.Small}
                sx={{ color: "#d7dbe8", background: "rgba(255,255,255,0.06)", fontFamily: "monospace" }}
              >
                {c.label}
              </Tag>
            ))}
          </Stack>
        </Stack>
      )}

      <Stack sx={{ gap: "2px" }}>
        <Typography variant="caption" sx={{ color: "#8a90a6" }}>
          Comment
        </Typography>
        <Typography variant="body2" sx={{ color: "#aab0c4", lineHeight: 1.6 }}>
          {cls.comment}
        </Typography>
      </Stack>

      {attrs.length > 0 && (
        <Stack sx={{ gap: "4px" }}>
          <Typography variant="caption" sx={{ color: "#8a90a6" }}>
            Datatype properties ({attrs.length})
          </Typography>
          <Stack direction="row" sx={{ gap: "4px", flexWrap: "wrap" }}>
            {attrs.map((attr) => (
              <Tag
                key={attr}
                size={GeneralSize.Small}
                sx={{
                  color: ownAttrs.has(attr) ? "#eef1f8" : "#9aa0b4",
                  background: ownAttrs.has(attr) ? "rgba(255,255,255,0.08)" : "transparent",
                  border: "1px solid rgba(255,255,255,0.12)",
                  fontFamily: "monospace",
                }}
              >
                {attr}
              </Tag>
            ))}
          </Stack>
          <Typography variant="caption" sx={{ color: "#5f6678" }}>
            Solid = declared here · outlined = inherited
          </Typography>
        </Stack>
      )}

      {related.length > 0 && (
        <Stack sx={{ gap: "4px" }}>
          <Typography variant="caption" sx={{ color: "#8a90a6" }}>
            Object properties ({related.length})
          </Typography>
          <Stack sx={{ gap: "2px" }}>
            {related.map((p) => (
              <Typography key={p.id} variant="caption" sx={{ color: "#aab0c4", fontFamily: "monospace" }}>
                {p.domain} —{p.label}→ {p.range}
              </Typography>
            ))}
          </Stack>
        </Stack>
      )}
    </Stack>
  );
}

export function OntologyExplorer() {
  const [visibleLayers, setVisibleLayers] = useState<Set<OntoLayer>>(
    () => new Set(LAYERS.map((l) => l.id)),
  );
  const [selection, setSelection] = useState<Selection>(null);

  const stats = useMemo(() => ontologyStats(), []);

  const classCountByLayer = useMemo(() => {
    const counts = new Map<OntoLayer, number>();
    for (const cls of CLASSES) {
      counts.set(cls.layer, (counts.get(cls.layer) ?? 0) + 1);
    }
    return counts;
  }, []);

  const visibleGraph = useMemo(
    () => buildOntologyGraph(visibleLayers),
    [visibleLayers],
  );
  const visibleNodeCount = visibleGraph.nodes.length;
  const visibleEdgeCount = visibleGraph.edges.filter(
    (e) => (e.data as { kind?: string } | undefined)?.kind === "objectProperty",
  ).length;

  const toggleLayer = useCallback((layer: OntoLayer) => {
    setVisibleLayers((prev) => {
      const next = new Set(prev);
      if (next.has(layer)) next.delete(layer);
      else next.add(layer);
      return next;
    });
  }, []);

  const allOn = visibleLayers.size === LAYERS.length;
  const toggleAll = useCallback(() => {
    setVisibleLayers((prev) =>
      prev.size === LAYERS.length ? new Set() : new Set(LAYERS.map((l) => l.id)),
    );
  }, []);

  return (
    <Stack direction="row" sx={{ gap: "16px", height: "100%", minHeight: 0 }}>
      {/* Left: statistics + layer filter */}
      <Stack
        sx={{
          width: 260,
          flexShrink: 0,
          gap: "16px",
          overflowY: "auto",
          p: "16px",
          background: PANEL_BG,
          border: PANEL_BORDER,
          borderRadius: "14px",
        }}
      >
        <Stack sx={{ gap: "2px" }}>
          <Typography variant="overline" sx={{ color: "#c7ccda" }}>
            Statistics
          </Typography>
          <StatRow label="Classes" value={stats.classes} />
          <StatRow label="Object prop." value={stats.objectProperties} />
          <StatRow label="Datatype prop." value={stats.datatypeProperties} />
          <StatRow label="Individuals" value={0} />
          <Divider sx={{ borderColor: "rgba(255,255,255,0.08)", my: "4px" }} />
          <StatRow label="Nodes (shown)" value={visibleNodeCount} />
          <StatRow label="Edges (shown)" value={visibleEdgeCount} />
        </Stack>

        <Stack sx={{ gap: "6px" }}>
          <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center" }}>
            <Typography variant="overline" sx={{ color: "#c7ccda" }}>
              Layers
            </Typography>
            <Typography
              variant="caption"
              onClick={toggleAll}
              sx={{ color: "#649ef5", cursor: "pointer" }}
            >
              {allOn ? "Hide all" : "Show all"}
            </Typography>
          </Stack>
          {LAYERS.map((layer) => (
            <Tooltip key={layer.id} title={layer.description} arrow placement="right">
              <Stack
                direction="row"
                sx={{ alignItems: "center", gap: "6px", cursor: "pointer" }}
                onClick={() => toggleLayer(layer.id)}
              >
                <Checkbox
                  checked={visibleLayers.has(layer.id)}
                  onChange={() => toggleLayer(layer.id)}
                  onClick={(e) => e.stopPropagation()}
                  sx={{
                    p: "2px",
                    color: LAYER_COLORS[layer.id],
                    "&.Mui-checked": { color: LAYER_COLORS[layer.id] },
                  }}
                />
                <LayerSwatch color={LAYER_COLORS[layer.id]} />
                <Typography variant="body2" sx={{ color: "#d7dbe8", flex: 1 }}>
                  {layer.label}
                  {layer.tag ? ` · ${layer.tag}` : ""}
                </Typography>
                <Typography variant="caption" sx={{ color: "#5f6678" }}>
                  {classCountByLayer.get(layer.id) ?? 0}
                </Typography>
              </Stack>
            </Tooltip>
          ))}
        </Stack>

        <Divider sx={{ borderColor: "rgba(255,255,255,0.08)" }} />
        <Stack sx={{ gap: "4px" }}>
          <Typography variant="caption" sx={{ color: "#5f6678", fontFamily: "monospace", wordBreak: "break-all" }}>
            {MAS_NAMESPACE}
          </Typography>
          <Link
            href={WEBVOWL_URL}
            target="_blank"
            rel="noopener noreferrer"
            sx={{ color: "#649ef5", display: "inline-flex", alignItems: "center", gap: "3px", fontSize: "12px" }}
          >
            SCOPE WebVOWL <OpenInNewIcon sx={{ fontSize: 13 }} />
          </Link>
          <Link
            href={ONTOLOGY_DOCS_URL}
            target="_blank"
            rel="noopener noreferrer"
            sx={{ color: "#649ef5", display: "inline-flex", alignItems: "center", gap: "3px", fontSize: "12px" }}
          >
            Ontology docs <OpenInNewIcon sx={{ fontSize: 13 }} />
          </Link>
        </Stack>
      </Stack>

      {/* Center: graph */}
      <Box
        sx={{
          flex: 1,
          minWidth: 0,
          borderRadius: "14px",
          overflow: "hidden",
          border: PANEL_BORDER,
          background: "#0b0e16",
        }}
      >
        <ReactFlowProvider>
          <OntologyCanvas visibleLayers={visibleLayers} onSelect={setSelection} />
        </ReactFlowProvider>
      </Box>

      {/* Right: selection details */}
      <Stack
        sx={{
          width: 300,
          flexShrink: 0,
          gap: "12px",
          overflowY: "auto",
          p: "16px",
          background: PANEL_BG,
          border: PANEL_BORDER,
          borderRadius: "14px",
        }}
      >
        <Typography variant="overline" sx={{ color: "#c7ccda" }}>
          Selection details
        </Typography>
        <SelectionDetails selection={selection} />
      </Stack>
    </Stack>
  );
}
