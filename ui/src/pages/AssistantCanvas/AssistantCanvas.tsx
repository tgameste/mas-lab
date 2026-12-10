//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useNodesState,
  useReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import DragIndicatorIcon from "@mui/icons-material/DragIndicator";
import { Box, Button, IconButton, Icons, Paper, Stack, Typography } from "@open-ui-kit/core";

import { ChatThread, ObjectTile, PromptBox, RunCard, TILE_WIDTH, useAssistant } from "@/components/Assistant";
import {
  dropWorkflows,
  OBJECT_MIME,
  useRuns,
  useWorkflows,
  type CanvasItem,
  type CanvasObject,
  type WorkflowRun,
  type WorkflowSummary,
} from "@/components/Assistant/assistantApi";

const CARD_WIDTH = 460;
const GAP = 48;
const COLUMNS = 3;

type RunNode = Node<{ run: WorkflowRun; onAdd: (o: CanvasObject) => void }, "run">;
type ObjectNode = Node<{ object: CanvasObject; highlight: boolean; onRemove: (id: string) => void }, "object">;
type AnyNode = RunNode | ObjectNode;

const hidden = { opacity: 0, pointerEvents: "none" } as const;

function RunNodeView({ data }: NodeProps<RunNode>) {
  return (
    <Box sx={{ width: CARD_WIDTH }}>
      <Handle type="target" position={Position.Left} style={hidden} isConnectable={false} />
      <Stack
        direction="row"
        className="run-drag"
        sx={{ alignItems: "center", gap: 0.5, px: 1, py: 0.25, cursor: "grab", color: "text.secondary" }}
      >
        <DragIndicatorIcon sx={{ fontSize: 16 }} />
        <Typography variant="caption">Workflow run</Typography>
      </Stack>
      <Box className="nodrag nowheel" sx={{ cursor: "default" }}>
        <RunCard run={data.run} onAddObject={data.onAdd} />
      </Box>
    </Box>
  );
}

function ObjectNodeView({ id, data }: NodeProps<ObjectNode>) {
  return (
    <Box sx={{ position: "relative" }}>
      <Handle type="source" position={Position.Right} style={hidden} isConnectable={false} />
      <ObjectTile object={data.object} draggable={false} highlight={data.highlight} />
      <IconButton
        className="nodrag"
        size="small"
        aria-label={`Remove ${data.object.title} from the canvas`}
        onClick={() => data.onRemove(id)}
        sx={{ position: "absolute", top: 6, right: 6, p: 0.25 }}
      >
        <Icons.Close fontSize="small" />
      </IconButton>
    </Box>
  );
}

const nodeTypes = { run: RunNodeView, object: ObjectNodeView };

/** Newest first, in columns; height is estimated from the step count so cards rarely overlap. */
export function layoutRuns(runs: WorkflowRun[]): RunNode[] {
  const heights = Array<number>(COLUMNS).fill(0);
  return runs.map((run) => {
    const column = heights.indexOf(Math.min(...heights));
    const y = heights[column];
    heights[column] +=
      140 + run.steps.length * 64 + (run.summary ? 160 : 0) + (run.objects?.length ?? 0) * 260 + GAP;
    return {
      id: run.id,
      type: "run",
      position: { x: column * (CARD_WIDTH + GAP), y },
      data: { run, onAdd: () => undefined },
      draggable: true,
      dragHandle: ".run-drag",
    };
  });
}

/** Edges from the two objects a drop run was started with, when both are on the canvas. */
export function dropEdges(runs: WorkflowRun[], items: CanvasItem[]): Edge[] {
  const placed = new Set(items.filter((i) => i.kind === "object").map((i) => i.id));
  return runs.flatMap((run) =>
    run.drop
      ? [run.drop.subject.key, run.drop.target.key]
          .filter((key) => placed.has(key))
          .map((key) => ({ id: `${key}->${run.id}`, source: key, target: run.id, animated: run.status === "running" }))
      : [],
  );
}

interface PendingDrop {
  subject: CanvasObject;
  target: CanvasObject;
  at: { x: number; y: number };
  workflows: WorkflowSummary[];
}

function Canvas({ runs }: { runs: WorkflowRun[] }) {
  const { canvasItems, setCanvasItems, addToCanvas, runWorkflow } = useAssistant();
  const { data: catalog } = useWorkflows();
  const { screenToFlowPosition, getIntersectingNodes, fitView } = useReactFlow<AnyNode>();
  const [hover, setHover] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingDrop | null>(null);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const dragStart = useRef<{ x: number; y: number } | null>(null);

  const remove = useCallback((id: string) => setCanvasItems((items) => items.filter((i) => i.id !== id)), [setCanvasItems]);

  const derived = useMemo<AnyNode[]>(() => {
    const placed = new Map(canvasItems.map((i) => [i.id, i]));
    const runNodes = layoutRuns(runs).map((node) => {
      const item = placed.get(node.id);
      return { ...node, position: item ? { x: item.x, y: item.y } : node.position, data: { ...node.data, onAdd: addToCanvas } };
    });
    const objectNodes: ObjectNode[] = canvasItems
      .filter((i): i is CanvasItem & { object: CanvasObject } => i.kind === "object" && Boolean(i.object))
      .map((i) => ({
        id: i.id,
        type: "object",
        position: { x: i.x, y: i.y },
        data: { object: i.object, highlight: hover === i.id, onRemove: remove },
      }));
    return [...objectNodes, ...runNodes];
  }, [runs, canvasItems, hover, addToCanvas, remove]);

  const [nodes, setNodes, onNodesChange] = useNodesState<AnyNode>([]);
  useEffect(() => {
    setNodes((prev) => {
      const current = new Map(prev.map((n) => [n.id, n]));
      return derived.map((n) => {
        const was = current.get(n.id);
        if (!was) return n;
        return { ...n, measured: was.measured, ...(was.dragging && { position: was.position, dragging: true }) } as AnyNode;
      });
    });
  }, [derived, setNodes]);

  const count = derived.length;
  const seen = useRef(0);
  useEffect(() => {
    if (count > seen.current) {
      const timer = setTimeout(() => void fitView({ maxZoom: 1, padding: 0.15, duration: 300 }), 50);
      seen.current = count;
      return () => clearTimeout(timer);
    }
    seen.current = count;
  }, [count, fitView]);

  const edges = useMemo(() => dropEdges(runs, canvasItems), [runs, canvasItems]);

  const offer = useCallback(
    (subject: CanvasObject, target: CanvasObject, at: { x: number; y: number }) => {
      const workflows = catalog?.workflows ?? [];
      const forward = dropWorkflows(workflows, subject, target);
      const reverse = forward.length ? [] : dropWorkflows(workflows, target, subject);
      if (forward.length) setPending({ subject, target, at, workflows: forward });
      else if (reverse.length) setPending({ subject: target, target: subject, at, workflows: reverse });
      else setNotice(`Nothing takes a ${subject.type} dropped on a ${target.type}.`);
    },
    [catalog],
  );

  const objectAt = (rect: { x: number; y: number; width: number; height: number }, except: string) =>
    getIntersectingNodes(rect).find((n): n is ObjectNode => n.type === "object" && n.id !== except);

  const onDragOver = (e: React.DragEvent) => {
    if (!e.dataTransfer.types.includes(OBJECT_MIME)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    const p = screenToFlowPosition({ x: e.clientX, y: e.clientY });
    setHover(objectAt({ ...p, width: 1, height: 1 }, "")?.id ?? null);
  };

  const onDrop = (e: React.DragEvent) => {
    const raw = e.dataTransfer.getData(OBJECT_MIME);
    if (!raw) return;
    e.preventDefault();
    setHover(null);
    let subject: CanvasObject;
    try {
      subject = JSON.parse(raw) as CanvasObject;
    } catch {
      return;
    }
    const p = screenToFlowPosition({ x: e.clientX, y: e.clientY });
    const target = objectAt({ ...p, width: 1, height: 1 }, subject.key);
    if (target) offer(subject, target.data.object, target.position);
    else addToCanvas(subject, { x: p.x - TILE_WIDTH / 2, y: p.y - 40 });
  };

  const onNodeDrag = (_: unknown, node: AnyNode) => {
    if (node.type === "object") setHover(objectAt(rectOf(node), node.id)?.id ?? null);
  };

  const onNodeDragStop = (_: unknown, node: AnyNode) => {
    setHover(null);
    const target = node.type === "object" ? objectAt(rectOf(node), node.id) : undefined;
    if (target && node.type === "object") {
      const back = dragStart.current ?? node.position;
      setNodes((prev) => prev.map((n) => (n.id === node.id ? { ...n, position: back } : n)));
      offer(node.data.object, target.data.object, target.position);
      return;
    }
    const { x, y } = node.position;
    setCanvasItems((items) =>
      items.some((i) => i.id === node.id)
        ? items.map((i) => (i.id === node.id ? { ...i, x, y } : i))
        : [...items, { id: node.id, kind: "run", run_id: node.id, x, y }],
    );
  };

  const start = async (workflow: WorkflowSummary) => {
    if (!pending) return;
    setBusy(true);
    const run = await runWorkflow(workflow.name, {}, { subject: pending.subject, target: pending.target });
    setBusy(false);
    if (run) {
      const at = { x: pending.at.x + TILE_WIDTH + 96, y: pending.at.y };
      setCanvasItems((items) => [...items.filter((i) => i.id !== run.id), { id: run.id, kind: "run", run_id: run.id, ...at }]);
    }
    setPending(null);
  };

  return (
    <Box sx={{ position: "absolute", inset: 0 }} onDragOver={onDragOver} onDrop={onDrop} onDragLeave={() => setHover(null)}>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onNodeDragStart={(_, node) => (dragStart.current = { ...node.position })}
        onNodeDrag={onNodeDrag}
        onNodeDragStop={onNodeDragStop}
        fitView
        fitViewOptions={{ maxZoom: 1, padding: 0.15 }}
        minZoom={0.2}
        maxZoom={1.5}
        proOptions={{ hideAttribution: true }}
        nodesConnectable={false}
        colorMode="dark"
      >
        <Background variant={BackgroundVariant.Dots} gap={22} size={1.2} />
        <Controls position="bottom-right" showInteractive={false} />
      </ReactFlow>

      {pending && (
        <Paper
          elevation={8}
          role="dialog"
          aria-label="Choose what to do"
          sx={{ position: "absolute", top: 64, left: "50%", transform: "translateX(-50%)", zIndex: 10, p: 2.5, width: 440 }}
        >
          <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 0.5 }}>
            {pending.subject.title} → {pending.target.title}
          </Typography>
          <Typography variant="body2" sx={{ color: "text.secondary", mb: 1.5 }}>
            Choose what to do. The run asks for your approval before any agent works.
          </Typography>
          <Stack sx={{ gap: 1 }}>
            {pending.workflows.map((w) => (
              <Button key={w.name} variant="primary" disabled={busy} onClick={() => void start(w)}>
                {w.title}
              </Button>
            ))}
            {pending.workflows.length === 1 && (
              <Typography variant="caption" sx={{ color: "text.secondary" }}>
                {pending.workflows[0].description}
              </Typography>
            )}
            <Button variant="secondary" disabled={busy} onClick={() => setPending(null)}>
              Cancel
            </Button>
          </Stack>
        </Paper>
      )}

      {notice && (
        <Paper elevation={6} sx={{ position: "absolute", bottom: 16, left: 16, zIndex: 10, px: 2, py: 1 }}>
          <Stack direction="row" sx={{ alignItems: "center", gap: 1 }}>
            <Typography variant="body2">{notice}</Typography>
            <IconButton size="small" aria-label="Dismiss" onClick={() => setNotice("")}>
              <Icons.Close fontSize="small" />
            </IconButton>
          </Stack>
        </Paper>
      )}
    </Box>
  );
}

function rectOf(node: AnyNode) {
  return { ...node.position, width: node.measured?.width ?? TILE_WIDTH, height: node.measured?.height ?? 200 };
}

export default function AssistantCanvas() {
  const { setOpen, sessionRuns, canvasItems } = useAssistant();
  const { data: allRuns = [] } = useRuns();
  const [scope, setScope] = useState<"thread" | "all">("thread");

  // The conversation is docked here; the side panel would show it twice.
  useEffect(() => setOpen(false), [setOpen]);

  const runs = scope === "thread" ? sessionRuns : allRuns;
  const empty = runs.length === 0 && !canvasItems.some((i) => i.kind === "object");

  return (
    <Stack direction="row" sx={{ height: "100%", minHeight: 0 }}>
      <Stack sx={{ width: 420, flexShrink: 0, borderRight: 1, borderColor: "divider", minHeight: 0 }}>
        <Stack direction="row" sx={{ alignItems: "center", gap: 1, px: 2, py: 1.5, borderBottom: 1, borderColor: "divider" }}>
          <AutoAwesomeIcon sx={{ fontSize: 18, color: "info.main" }} />
          <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>
            AI Canvas
          </Typography>
        </Stack>
        <Box sx={{ flex: 1, overflow: "auto", minHeight: 0 }}>
          <ChatThread showRuns={false} />
        </Box>
        <PromptBox />
      </Stack>

      <Box sx={{ flex: 1, position: "relative", minWidth: 0 }}>
        <ReactFlowProvider>
          <Canvas runs={runs} />
        </ReactFlowProvider>
        <Stack direction="row" sx={{ position: "absolute", top: 12, right: 12, zIndex: 5, gap: 1 }}>
          <Button size="small" variant={scope === "thread" ? "primary" : "secondary"} onClick={() => setScope("thread")}>
            This conversation
          </Button>
          <Button size="small" variant={scope === "all" ? "primary" : "secondary"} onClick={() => setScope("all")}>
            All runs
          </Button>
        </Stack>
        {empty && (
          <Stack
            sx={{
              position: "absolute",
              inset: 0,
              alignItems: "center",
              justifyContent: "center",
              gap: 1,
              textAlign: "center",
              px: 4,
              pointerEvents: "none",
            }}
          >
            <Typography variant="h6">Compose work here</Typography>
            <Typography variant="body2" sx={{ color: "text.secondary", maxWidth: 480 }}>
              Ask the assistant for contacts, companies, events or Gong flows, such as /events Thursday Night Football
              in Minnesota or /flows free trial. Their tiles land here. Drop a contact on an event or a flow and an
              agent gets it done, asking for your approval first.
            </Typography>
          </Stack>
        )}
      </Box>
    </Stack>
  );
}
