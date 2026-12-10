//  Copyright (c) 2026 Cisco Systems, Inc. and its affiliates
//  SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Handle,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useNodesState,
  useReactFlow,
  useViewport,
  type Edge,
  type FitViewOptions,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import AddIcon from "@mui/icons-material/Add";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import DashboardOutlinedIcon from "@mui/icons-material/DashboardOutlined";
import DragIndicatorIcon from "@mui/icons-material/DragIndicator";
import FormatListBulletedIcon from "@mui/icons-material/FormatListBulleted";
import MoreHorizIcon from "@mui/icons-material/MoreHoriz";
import RemoveIcon from "@mui/icons-material/Remove";
import {
  Box,
  Button,
  Divider,
  IconButton,
  Icons,
  ListSubheader,
  Menu,
  MenuItem,
  Paper,
  Stack,
  Typography,
} from "@open-ui-kit/core";

import { ChatThread, ObjectTile, PromptBox, RunCard, TILE_WIDTH, useAssistant } from "@/components/Assistant";
import { ActionsTab } from "@/components/Assistant/ActionsTab";
import {
  dropHints,
  dropWorkflows,
  OBJECT_MIME,
  tileWorkflows,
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

type RunNode = Node<{ run: WorkflowRun; onAdd: (o: CanvasObject) => void; placed: Set<string> }, "run">;
type ObjectNode = Node<
  { object: CanvasObject; highlight: boolean; onRemove: (id: string) => void; onAsk: (o: CanvasObject) => void },
  "object"
>;
type AnyNode = RunNode | ObjectNode;

const hidden = { opacity: 0, pointerEvents: "none" } as const;

const glass = { bgcolor: "#131a23cc", backdropFilter: "blur(20px)", boxShadow: "0 3px 8px #0000007a" } as const;
const INSET = 16;
const NAV_HEIGHT = 50;
const WINDOW_WIDTH = 432;

function ZoomControls() {
  const { zoomIn, zoomOut } = useReactFlow();
  const { zoom } = useViewport();
  const divider = <Box sx={{ width: "1px", height: 24, bgcolor: "#ffffff26" }} />;
  const control = { width: 40, height: 40, borderRadius: 0, color: "#bbc1c9" };
  return (
    <Stack
      direction="row"
      sx={{ ...glass, position: "absolute", right: INSET, bottom: INSET, zIndex: 5, borderRadius: "8px", alignItems: "center", overflow: "hidden" }}
    >
      <IconButton aria-label="Zoom out" onClick={() => void zoomOut({ duration: 200 })} sx={control}>
        <RemoveIcon sx={{ fontSize: 20 }} />
      </IconButton>
      {divider}
      <Typography sx={{ width: 48, textAlign: "center", fontSize: 14, lineHeight: "20px", color: "#bbc1c9" }}>
        {Math.round(zoom * 100)}%
      </Typography>
      {divider}
      <IconButton aria-label="Zoom in" onClick={() => void zoomIn({ duration: 200 })} sx={control}>
        <AddIcon sx={{ fontSize: 20 }} />
      </IconButton>
    </Stack>
  );
}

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
        <RunCard run={data.run} onAddObject={data.onAdd} placed={data.placed} />
      </Box>
    </Box>
  );
}

function TileActions({ id, object, onAsk }: { id: string; object: CanvasObject; onAsk: (o: CanvasObject) => void }) {
  const { runWorkflow, setCanvasItems } = useAssistant();
  const { data: catalog } = useWorkflows();
  const { getNode } = useReactFlow<AnyNode>();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [busy, setBusy] = useState(false);
  const workflows = catalog?.workflows ?? [];
  const starts = tileWorkflows(workflows, object);
  const hints = dropHints(workflows, object);

  const start = async (workflow: WorkflowSummary) => {
    setAnchor(null);
    setBusy(true);
    const run = await runWorkflow(workflow.name, {}, { subject: object });
    setBusy(false);
    const at = getNode(id)?.position;
    if (run && at) {
      const item = { id: run.id, kind: "run" as const, run_id: run.id, x: at.x + TILE_WIDTH + 96, y: at.y };
      setCanvasItems((items) => [...items.filter((i) => i.id !== run.id), item]);
    }
  };

  return (
    <>
      <Button
        className="nodrag"
        size="small"
        variant="secondary"
        disabled={busy}
        aria-label={`Actions for ${object.title}`}
        endIcon={<Icons.KeyboardArrowDown fontSize="small" />}
        onClick={(e) => setAnchor(e.currentTarget)}
      >
        {busy ? "Starting…" : "Actions"}
      </Button>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
        {starts.length > 0 && <ListSubheader>Start</ListSubheader>}
        {starts.map((w) => (
          <MenuItem key={w.name} onClick={() => void start(w)}>
            {w.title}
          </MenuItem>
        ))}
        {starts.length > 0 && <Divider />}
        <MenuItem
          onClick={() => {
            setAnchor(null);
            onAsk(object);
          }}
        >
          Ask the assistant about this
        </MenuItem>
        {hints.length > 0 && <Divider />}
        {hints.length > 0 && <ListSubheader>On the canvas</ListSubheader>}
        {hints.map(({ workflow, hint }) => (
          <MenuItem key={`${workflow.name}:${hint}`} disabled>
            {hint}: {workflow.title}
          </MenuItem>
        ))}
      </Menu>
    </>
  );
}

function ObjectNodeView({ id, data }: NodeProps<ObjectNode>) {
  return (
    <Box sx={{ position: "relative" }}>
      <Handle type="source" position={Position.Right} style={hidden} isConnectable={false} />
      <ObjectTile
        object={data.object}
        draggable={false}
        highlight={data.highlight}
        actions={<TileActions id={id} object={data.object} onAsk={data.onAsk} />}
      />
      <IconButton
        className="nodrag"
        size="small"
        aria-label={`Remove ${data.object.title} from the canvas`}
        onClick={() => data.onRemove(id)}
        sx={{
          position: "absolute",
          top: -10,
          right: -10,
          p: 0.25,
          bgcolor: "#1b232d",
          border: "1px solid #ffffff26",
          "&:hover": { bgcolor: "#232c36" },
        }}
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
      140 + run.steps.length * 64 + (run.summary ? 160 : 0) + (run.objects?.length ?? 0) * 72 + GAP;
    return {
      id: run.id,
      type: "run",
      position: { x: column * (CARD_WIDTH + GAP), y },
      data: { run, onAdd: () => undefined, placed: new Set<string>() },
      draggable: true,
      dragHandle: ".run-drag",
    };
  });
}

/** Edges from the two objects a drop run was started with, when both are on the canvas. */
export function dropEdges(runs: WorkflowRun[], items: CanvasItem[]): Edge[] {
  const placed = new Set(items.filter((i) => i.kind === "object").map((i) => i.id));
  return runs.flatMap((run) =>
    [run.drop?.subject?.key, run.drop?.target?.key]
      .filter((key): key is string => Boolean(key) && placed.has(key as string))
      .map((key) => ({ id: `${key}->${run.id}`, source: key, target: run.id, animated: run.status === "running" })),
  );
}

interface PendingDrop {
  subject: CanvasObject;
  target: CanvasObject;
  at: { x: number; y: number };
  workflows: WorkflowSummary[];
}

function Canvas({ runs, fit, onAsk }: { runs: WorkflowRun[]; fit: FitViewOptions; onAsk: (o: CanvasObject) => void }) {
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
    const onCanvas = new Set(canvasItems.filter((i) => i.kind === "object").map((i) => i.id));
    const runNodes = layoutRuns(runs).map((node) => {
      const item = placed.get(node.id);
      const position = item ? { x: item.x, y: item.y } : node.position;
      return { ...node, position, data: { ...node.data, onAdd: addToCanvas, placed: onCanvas } };
    });
    const objectNodes: ObjectNode[] = canvasItems
      .filter((i): i is CanvasItem & { object: CanvasObject } => i.kind === "object" && Boolean(i.object))
      .map((i) => ({
        id: i.id,
        type: "object",
        position: { x: i.x, y: i.y },
        data: { object: i.object, highlight: hover === i.id, onRemove: remove, onAsk },
      }));
    return [...objectNodes, ...runNodes];
  }, [runs, canvasItems, hover, addToCanvas, remove, onAsk]);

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
    const grew = count > seen.current;
    seen.current = count;
    if (!grew) return;
    const timer = setTimeout(() => void fitView({ ...fit, duration: 300 }), 50);
    return () => clearTimeout(timer);
  }, [count, fit, fitView]);

  useEffect(() => {
    void fitView({ ...fit, duration: 300 });
  }, [fit, fitView]);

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
        fitViewOptions={fit}
        minZoom={0.2}
        maxZoom={1.5}
        proOptions={{ hideAttribution: true }}
        nodesConnectable={false}
        colorMode="dark"
      >
        <Background variant={BackgroundVariant.Dots} gap={22} size={1.2} />
      </ReactFlow>
      <ZoomControls />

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

type View = "chat" | "canvas" | "actions";

const VIEWS: { id: View; label: string; icon: typeof AutoAwesomeIcon }[] = [
  { id: "chat", label: "Chat", icon: AutoAwesomeIcon },
  { id: "canvas", label: "Canvas", icon: DashboardOutlinedIcon },
  { id: "actions", label: "Actions", icon: FormatListBulletedIcon },
];

function HomeNav({ view, setView, waiting }: { view: View; setView: (v: View) => void; waiting: boolean }) {
  return (
    <Stack
      direction="row"
      role="tablist"
      sx={{ ...glass, position: "absolute", top: INSET, left: INSET, zIndex: 6, gap: 1, p: 1, borderRadius: "12px" }}
    >
      {VIEWS.map(({ id, label, icon: Icon }) => {
        const active = view === id;
        return (
          <Box
            key={id}
            component="button"
            role="tab"
            aria-selected={active}
            onClick={() => setView(id)}
            sx={{
              display: "flex",
              alignItems: "center",
              gap: 0.5,
              height: 34,
              px: 2,
              border: 0,
              borderRadius: "8px",
              cursor: "pointer",
              bgcolor: active ? "#1c2738" : "transparent",
              color: active ? "#d3d8df" : "#a6adb6",
              font: "inherit",
              fontSize: 14,
              fontWeight: 600,
              lineHeight: "20px",
            }}
          >
            <Icon sx={{ fontSize: 14 }} />
            {label}
            {id === "actions" && waiting && (
              <Box sx={{ width: 6, height: 6, borderRadius: "50%", bgcolor: "error.main", alignSelf: "flex-start", mt: 0.5 }} />
            )}
          </Box>
        );
      })}
    </Stack>
  );
}

function CanvasHeader({
  title,
  scope,
  setScope,
  onNew,
}: {
  title: string;
  scope: "thread" | "all";
  setScope: (s: "thread" | "all") => void;
  onNew: () => void;
}) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const choose = (fn: () => void) => () => {
    fn();
    setAnchor(null);
  };
  return (
    <Stack
      direction="row"
      sx={{ ...glass, position: "absolute", top: INSET, right: INSET, zIndex: 6, gap: 2, p: 1, borderRadius: "8px", alignItems: "center" }}
    >
      <Typography
        noWrap
        sx={{ maxWidth: 400, px: 0.75, fontSize: 14, lineHeight: "20px", fontWeight: 700, color: "#d3d8df" }}
      >
        {title}
      </Typography>
      <IconButton size="small" aria-label="Canvas options" onClick={(e) => setAnchor(e.currentTarget)}>
        <MoreHorizIcon sx={{ fontSize: 20 }} />
      </IconButton>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
        <MenuItem selected={scope === "thread"} onClick={choose(() => setScope("thread"))}>
          Show this conversation&apos;s runs
        </MenuItem>
        <MenuItem selected={scope === "all"} onClick={choose(() => setScope("all"))}>
          Show all runs
        </MenuItem>
        <MenuItem onClick={choose(onNew)}>New conversation</MenuItem>
      </Menu>
    </Stack>
  );
}

export default function AssistantCanvas() {
  const { setOpen, sessionRuns, canvasItems, messages, clear, setDraft } = useAssistant();
  const { data: allRuns = [] } = useRuns();
  const [scope, setScope] = useState<"thread" | "all">("thread");
  const [view, setView] = useState<View>("chat");

  // The conversation is docked here; the side panel would show it twice.
  useEffect(() => setOpen(false), [setOpen]);

  const runs = scope === "thread" ? sessionRuns : allRuns;
  const empty = runs.length === 0 && !canvasItems.some((i) => i.kind === "object");
  const waiting = allRuns.some((r) => r.status === "awaiting_approval");
  const title = messages.find((m) => m.role === "user")?.content ?? "New conversation";
  const ask = useCallback(
    (object: CanvasObject) => {
      setDraft(`About the ${object.type} ${object.title} (${object.key}): `);
      setView("chat");
    },
    [setDraft],
  );
  // Fit the canvas into what the floating panels leave visible.
  const fit = useMemo<FitViewOptions>(
    () => ({
      maxZoom: 1,
      padding: {
        top: `${INSET * 2 + NAV_HEIGHT}px`,
        left: `${view === "canvas" ? INSET * 2 : WINDOW_WIDTH + INSET * 3}px`,
        right: `${INSET * 2}px`,
        bottom: `${INSET * 5}px`,
      },
    }),
    [view],
  );

  return (
    <Box sx={{ position: "relative", height: "100%", minHeight: 0, overflow: "hidden" }}>
      <ReactFlowProvider>
        <Canvas runs={runs} fit={fit} onAsk={ask} />
      </ReactFlowProvider>

      <HomeNav view={view} setView={setView} waiting={waiting} />
      <CanvasHeader title={title} scope={scope} setScope={setScope} onNew={clear} />

      {view !== "canvas" && (
        <Stack
          sx={{
            ...glass,
            position: "absolute",
            top: INSET * 2 + NAV_HEIGHT,
            left: INSET,
            bottom: INSET,
            width: WINDOW_WIDTH,
            zIndex: 6,
            borderRadius: "12px",
            overflow: "hidden",
          }}
        >
          <Stack direction="row" sx={{ alignItems: "center", gap: 1, height: 52, px: 1.5, flexShrink: 0 }}>
            <Typography sx={{ flex: 1, fontSize: 14, fontWeight: 700, color: "#d3d8df", pl: 0.5 }}>
              {view === "chat" ? "AI Assistant" : "Actions"}
            </Typography>
            <IconButton size="small" aria-label="Collapse" onClick={() => setView("canvas")}>
              <Icons.KeyboardArrowLeft fontSize="small" />
            </IconButton>
          </Stack>
          {view === "chat" ? (
            <>
              <Box sx={{ flex: 1, overflow: "auto", minHeight: 0 }}>
                <ChatThread showRuns={false} />
              </Box>
              <PromptBox />
            </>
          ) : (
            <Box sx={{ flex: 1, overflow: "auto", minHeight: 0 }}>
              <ActionsTab />
            </Box>
          )}
        </Stack>
      )}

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
            pl: view === "canvas" ? 4 : `${WINDOW_WIDTH + INSET * 2}px`,
            pointerEvents: "none",
          }}
        >
          <Typography variant="h6">Compose work here</Typography>
          <Typography variant="body2" sx={{ color: "text.secondary", maxWidth: 480 }}>
            Ask the assistant for contacts, companies, events or Gong flows, such as /bio, /events Thursday Night
            Football in Minnesota or /flows free trial. Their tiles land here. Drop a contact on an event or a flow and
            an agent gets it done, asking for your approval first.
          </Typography>
        </Stack>
      )}
    </Box>
  );
}
