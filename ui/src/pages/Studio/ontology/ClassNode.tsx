//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { Handle, Position, type NodeProps } from "@xyflow/react";
import {
  CLASS_NODE_TYPE,
  LAYER_COLORS,
  SOURCE_HANDLE,
  TARGET_HANDLE,
  type ClassNodeData,
} from "./ontologyGraph";

const HANDLE_STYLE = {
  width: 1,
  height: 1,
  minWidth: 1,
  minHeight: 1,
  border: "none",
  background: "transparent",
  opacity: 0,
} as const;

/**
 * A VOWL-style class node: a rounded pill tinted by its ontology layer.
 * Abstract classes get a dashed border, matching the WebVOWL convention of
 * distinguishing abstract/general classes from instantiable ones.
 */
export function ClassNode({ data, selected }: NodeProps) {
  const { label, layer, abstract } = data as ClassNodeData;
  const color = LAYER_COLORS[layer];
  return (
    <div
      style={{
        position: "relative",
        minWidth: 120,
        padding: "10px 14px",
        borderRadius: 999,
        textAlign: "center",
        color: "#eef1f8",
        fontSize: 13,
        fontWeight: 600,
        lineHeight: 1.2,
        background: `linear-gradient(180deg, ${color}2e, ${color}14)`,
        border: `${abstract ? "1.5px dashed" : "1.5px solid"} ${color}${selected ? "" : "aa"}`,
        boxShadow: selected
          ? `0 0 0 2px ${color}, 0 6px 18px rgba(0,0,0,0.45)`
          : "0 2px 8px rgba(0,0,0,0.35)",
        transition: "box-shadow 120ms ease, border-color 120ms ease",
        cursor: "pointer",
      }}
    >
      <span
        style={{
          display: "inline-block",
          width: 7,
          height: 7,
          borderRadius: "50%",
          background: color,
          marginRight: 6,
          verticalAlign: "middle",
        }}
      />
      {label}
      {abstract && (
        <span
          style={{
            display: "block",
            fontSize: 9,
            fontWeight: 500,
            color: "#aab0c4",
            letterSpacing: "0.08em",
            textTransform: "uppercase",
          }}
        >
          abstract
        </span>
      )}
      <Handle type="target" id={TARGET_HANDLE} position={Position.Left} style={HANDLE_STYLE} />
      <Handle type="source" id={SOURCE_HANDLE} position={Position.Right} style={HANDLE_STYLE} />
    </div>
  );
}

export const ontologyNodeTypes = { [CLASS_NODE_TYPE]: ClassNode } as const;
