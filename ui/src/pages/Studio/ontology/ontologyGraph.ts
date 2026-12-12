//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { MarkerType, type Edge, type Node } from "@xyflow/react";
import {
  ciscoBlue,
  magenta,
  mediumBlue,
  orange,
  teal,
  violet,
} from "@/components/CanvasBuilder/color-tokens";
import {
  CLASSES,
  OBJECT_PROPERTIES,
  depthOf,
  type OntoLayer,
} from "./masOntology";

/** One accent colour per ontology layer, shared by nodes and edges. */
export const LAYER_COLORS: Record<OntoLayer, string> = {
  core: ciscoBlue[50],
  capabilities: teal[40],
  trajectory: violet[40],
  thinking: magenta[40],
  infrastructure: orange[40],
  annotation: mediumBlue[30],
  provenance: "#5fd3a3",
  governance: "#ffd36b",
};

export const CLASS_NODE_TYPE = "ontologyClass";

export const SOURCE_HANDLE = "s";
export const TARGET_HANDLE = "t";

export interface ClassNodeData extends Record<string, unknown> {
  label: string;
  layer: OntoLayer;
  abstract: boolean;
}

export interface OntologyEdgeData extends Record<string, unknown> {
  kind: "objectProperty" | "subclass";
  propertyId?: string;
}

const COL_W = 240;
const ROW_H = 86;

/**
 * Build the xyflow graph for the classes whose layer is enabled.
 *
 * Classes are laid out in columns by their depth from the root (`Element`),
 * and stacked vertically within each column. Subclass relationships render as
 * thin dashed edges; object properties render as labelled, arrowed edges
 * coloured by the property's layer.
 */
export function buildOntologyGraph(visibleLayers: Set<OntoLayer>): {
  nodes: Node<ClassNodeData>[];
  edges: Edge[];
} {
  const visibleClasses = CLASSES.filter((c) => visibleLayers.has(c.layer));
  const visibleIds = new Set(visibleClasses.map((c) => c.id));

  // Group visible classes by depth, preserving declaration order within a depth.
  const byDepth = new Map<number, string[]>();
  for (const cls of visibleClasses) {
    const d = depthOf(cls.id);
    if (!byDepth.has(d)) byDepth.set(d, []);
    byDepth.get(d)!.push(cls.id);
  }

  const position = new Map<string, { x: number; y: number }>();
  for (const [depth, ids] of byDepth) {
    ids.forEach((id, index) => {
      const y = (index - (ids.length - 1) / 2) * ROW_H;
      position.set(id, { x: depth * COL_W, y: Math.round(y) });
    });
  }

  const nodes: Node<ClassNodeData>[] = visibleClasses.map((cls) => ({
    id: cls.id,
    type: CLASS_NODE_TYPE,
    position: position.get(cls.id) ?? { x: 0, y: 0 },
    data: {
      label: cls.label,
      layer: cls.layer,
      abstract: Boolean(cls.abstract),
    },
  }));

  const edges: Edge[] = [];

  // Subclass edges (parent -> child), thin + dashed.
  for (const cls of visibleClasses) {
    if (!cls.parent || !visibleIds.has(cls.parent)) continue;
    edges.push({
      id: `sub:${cls.parent}:${cls.id}`,
      source: cls.parent,
      target: cls.id,
      sourceHandle: SOURCE_HANDLE,
      targetHandle: TARGET_HANDLE,
      type: "smoothstep",
      data: { kind: "subclass" } satisfies OntologyEdgeData,
      style: {
        stroke: "rgba(170, 176, 196, 0.35)",
        strokeWidth: 1,
        strokeDasharray: "4 4",
      },
    });
  }

  // Object property edges (domain -> range), labelled + arrowed.
  for (const prop of OBJECT_PROPERTIES) {
    if (!visibleIds.has(prop.domain) || !visibleIds.has(prop.range)) continue;
    const color = LAYER_COLORS[prop.layer];
    edges.push({
      id: `op:${prop.id}`,
      source: prop.domain,
      target: prop.range,
      sourceHandle: SOURCE_HANDLE,
      targetHandle: TARGET_HANDLE,
      label: prop.label,
      type: "smoothstep",
      data: { kind: "objectProperty", propertyId: prop.id } satisfies OntologyEdgeData,
      markerEnd: { type: MarkerType.ArrowClosed, color, width: 16, height: 16 },
      style: { stroke: color, strokeWidth: 1.5 },
      labelStyle: { fill: "#e6e9f2", fontSize: 10, fontWeight: 600 },
      labelBgStyle: { fill: "rgba(12, 14, 24, 0.85)" },
      labelBgPadding: [4, 2],
      labelBgBorderRadius: 4,
    });
  }

  return { nodes, edges };
}
